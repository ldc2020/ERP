"""Read-only deployment smoke check; no acceptance-test business data is created."""
import json
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def verify(base_url, state_dir):
    def request(path, data=None, token=None):
        headers = {}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        if data is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
            data = urlencode(data).encode()
        with urlopen(Request(base_url + path, data=data, headers=headers), timeout=15) as response:
            payload = json.load(response)
        if payload.get('code') != 200:
            raise RuntimeError(f'API check failed: {path}')
        return payload['data']

    with urlopen(base_url + '/', timeout=15) as response:
        html = response.read().decode()
        if 'id="app"' not in html or '/assets/' not in html:
            raise RuntimeError('Frontend does not contain the built ERP application')
    config = request('/api/system/auth/config')
    if not isinstance(config.get('captcha_enabled'), bool):
        raise RuntimeError('Invalid login configuration response')
    if not (state_dir / 'initialized').exists():
        if config['captcha_enabled']:
            raise RuntimeError('Initial login verification requires CAPTCHA_ENABLE=false')
        password = (state_dir / 'admin-password').read_text().strip()
        tokens = request('/api/system/auth/login', {'username': 'admin', 'password': password})
        profile = request('/api/system/user/current/info', token=tokens['access_token'])
        if profile.get('username') != 'admin':
            raise RuntimeError('Unexpected administrator identity')
        print('Administrator login and database read passed.')
    print('Frontend and proxied API checks passed.')


if __name__ == '__main__':
    try:
        verify(sys.argv[1].rstrip('/'), Path(sys.argv[2]))
    except Exception as error:
        # Do not dump HTTP responses containing tokens or configuration.
        print(f'Deployment verification failed: {type(error).__name__}: {error}', file=sys.stderr)
        sys.exit(1)
