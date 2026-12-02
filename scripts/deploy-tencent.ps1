[CmdletBinding()]
param(
    [ValidatePattern('^[a-zA-Z0-9.-]+$')][string]$ServerAddress = '106.52.18.229',
    [ValidatePattern('^[a-z_][a-z0-9_-]*$')][string]$SshUser = 'ubuntu',
    [ValidateRange(1, 65535)][int]$SshPort = 22,
    [ValidateRange(1, 65535)][int]$WebPort = 80,
    [ValidatePattern('^[a-z][a-z0-9-]{0,39}$')][string]$ProjectName = 'tencent-erp',
    # https 启用 HTTPS（之后的部署沿用），http 关闭；不传时沿用服务器上次的设置
    [ValidateSet('', 'https', 'http')][string]$Protocol = '',
    [switch]$PackageOnly
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$release = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8)
$packageDir = Join-Path $repoRoot '.deploy\uploads'
$archiveName = "erp-$release.tar.gz"
$archive = Join-Path $packageDir $archiveName
$manifest = Join-Path $packageDir "erp-$release.files"
New-Item -ItemType Directory -Force -Path $packageDir | Out-Null

foreach ($program in @('git', 'tar', 'ssh', 'scp')) {
    Get-Command $program -ErrorAction Stop | Out-Null
}
$paths = & git -C $repoRoot -c core.quotepath=false ls-files --cached --others --exclude-standard
if ($LASTEXITCODE -ne 0) { throw 'Cannot list ERP source files.' }
$paths = @($paths | Where-Object {
    ($_ -match '^(backend/|web/|scripts/|deploy/|compose\.yaml$|compose\.server\.yaml$|compose\.https\.yaml$|\.env\.example$|README\.md$|LICENSE$)') -and
    ($_ -notmatch '(^|/)(\.env|\.deploy|\.venv|node_modules|__pycache__|dist|logs)(/|$)') -and
    ($_ -notmatch '\.(pyc|log|pem|key)$') -and
    (Test-Path -LiteralPath (Join-Path $repoRoot $_) -PathType Leaf)
} | Sort-Object -Unique)
foreach ($required in @('compose.yaml', 'compose.server.yaml', 'compose.https.yaml', 'deploy/Caddyfile', 'scripts/deploy-server.sh', 'scripts/verify-deployment.py', 'backend/Dockerfile', 'web/Dockerfile')) {
    if ($paths -notcontains $required) { throw "Missing deployment source: $required" }
}
[IO.File]::WriteAllLines($manifest, [string[]]$paths, [Text.UTF8Encoding]::new($false))
& tar -czf $archive -C $repoRoot -T $manifest
if ($LASTEXITCODE -ne 0) { throw 'Source packaging failed.' }
Write-Host "Source package: $archive"
Write-Host "Files: $($paths.Count)"
if ($PackageOnly) { return }

$destination = "$SshUser@$ServerAddress"
Write-Host 'Upload: enter the server SSH password if prompted. No password is saved locally.'
& scp -P $SshPort -o ConnectTimeout=15 $archive "${destination}:$archiveName"
if ($LASTEXITCODE -ne 0) { throw 'SSH upload failed; deployment was not started.' }

# All interpolated remote arguments are either validated above or generated locally.
$remoteRelease = "erp-releases/$release"
$remoteCommand = "umask 077 && mkdir -p '$remoteRelease' && tar -xzf '$archiveName' -C '$remoteRelease' && rm -- '$archiveName' && bash '$remoteRelease/scripts/deploy-server.sh' '$ProjectName' '$WebPort' '$ServerAddress' '$Protocol'"
Write-Host 'Deploy: SSH may request the password again; sudo may also request it.'
& ssh -tt -p $SshPort -o ConnectTimeout=15 -o ServerAliveInterval=30 -o ServerAliveCountMax=20 $destination $remoteCommand
if ($LASTEXITCODE -ne 0) { throw 'Remote deployment did not finish. Keep the error output for diagnosis.' }

function Test-ErpApi([string]$Base) {
    try {
        $result = Invoke-RestMethod -Uri "$Base/api/system/auth/config" -TimeoutSec 15 -MaximumRedirection 0
        return ($result.code -eq 200 -and $result.data.captcha_enabled -is [bool])
    } catch {
        return $false
    }
}
if (Test-ErpApi "http://${ServerAddress}:$WebPort") {
    Write-Host "Public API reachable. ERP: http://${ServerAddress}:$WebPort"
} else {
    Write-Warning "Server-side checks passed, but http://${ServerAddress}:$WebPort could not be verified. Allow inbound TCP $WebPort in the Tencent Cloud security group, then retry. For a domain without ICP filing, Tencent Cloud redirects http:// to a block page; https:// is not affected."
}
if ($Protocol -ne 'http') {
    if (Test-ErpApi "https://$ServerAddress") {
        Write-Host "HTTPS reachable. ERP: https://$ServerAddress"
    } elseif ($Protocol -eq 'https') {
        Write-Warning "https://$ServerAddress is not reachable from this computer. Allow inbound TCP 443 in the Tencent Cloud security group. A local proxy can also block this check; confirm on a phone using mobile data."
    }
}
