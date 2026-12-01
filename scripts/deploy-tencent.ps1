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

$bases = @("http://${ServerAddress}:$WebPort")
if ($Protocol -ne 'http') { $bases = @("https://$ServerAddress") + $bases }
$reached = $false
foreach ($base in $bases) {
    try {
        $result = Invoke-RestMethod -Uri "$base/api/system/auth/config" -TimeoutSec 15
        if ($result.code -ne 200 -or $result.data.captcha_enabled -isnot [bool]) { throw 'Unexpected API response.' }
        Write-Host "Public API reachable. ERP: $base"
        $reached = $true
        break
    } catch {
        continue
    }
}
if (-not $reached) {
    Write-Warning "Server-side checks passed, but external access could not be verified. Allow inbound TCP $WebPort (and 443 for HTTPS) in the Tencent Cloud firewall/security group, then retry the URL."
}
