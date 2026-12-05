# Tide House M0 deploy (ASCII only on purpose: Windows PowerShell 5.1 reads .ps1 as ANSI)
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\deploy-m0.ps1 -Host 39.106.37.44 -User root -Key "E:\deepseek work\dafeiyubot.pem"
# What it does:
#   1) packs astrbot_plugin_tide_house -> tidehouse.tar.gz
#   2) uploads to /opt/qqbot/astrbot-data/tmp/
#   3) runs tools/migrate-m0.sh (copy old plugin_data/config to new names, idempotent)
#   4) unpacks into plugins/astrbot_plugin_tide_house and restarts the astrbot container
#   5) prints the plugin log lines for verification
param(
    [string]$ServerHost = "39.106.37.44",
    [string]$User = "root",
    [string]$Key = "",
    [int]$Port = 22,
    [switch]$SkipMigrate
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$pluginDir = Join-Path $root 'astrbot_plugin_tide_house'
$pkg = Join-Path $env:TEMP 'tidehouse.tar.gz'
$remoteTmp = '/opt/qqbot/astrbot-data/tmp'

if (-not (Test-Path $pluginDir)) { throw "plugin dir not found: $pluginDir" }

$sshArgs = @('-o', 'StrictHostKeyChecking=accept-new', '-o', 'ConnectTimeout=15', '-p', "$Port")
if ($Key) { $sshArgs = @('-i', $Key) + $sshArgs }
$target = "$User@$ServerHost"

Write-Host "[1/5] packing..."
Push-Location $root
try {
    & tar.exe -czf $pkg --exclude=__pycache__ --exclude='*.pyc' --exclude='views/house/api' astrbot_plugin_tide_house
    if ($LASTEXITCODE -ne 0) { throw "tar failed" }
} finally { Pop-Location }
Write-Host ("      {0:N0} bytes" -f (Get-Item $pkg).Length)

Write-Host "[2/5] uploading..."
& scp.exe @sshArgs $pkg "${target}:${remoteTmp}/tidehouse.tar.gz"
if ($LASTEXITCODE -ne 0) { throw "scp failed" }

Write-Host "[3/5] migrating data dirs..."
if ($SkipMigrate) {
    Write-Host "      skipped"
} else {
    $migrate = Join-Path $root 'tools\migrate.py'
    & scp.exe @sshArgs $migrate "${target}:/tmp/tide-migrate.py"
    & ssh.exe @sshArgs $target "python3 /tmp/tide-migrate.py --data-root /opt/qqbot/astrbot-data"
    if ($LASTEXITCODE -ne 0) { throw "migrate failed" }
}

Write-Host "[4/5] unpacking plugin + restart..."
$remote = @"
set -e
D=/opt/qqbot/astrbot-data/plugins/astrbot_plugin_tide_house
rm -rf "`$D.tmp" && mkdir -p "`$D.tmp"
tar -xzf $remoteTmp/tidehouse.tar.gz -C "`$D.tmp"
rm -rf "`$D" && mv "`$D.tmp" "`$D"
find "`$D" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
chown -R root:root "`$D"
docker restart astrbot >/dev/null
echo UNPACK_DONE
"@
& ssh.exe @sshArgs $target $remote
if ($LASTEXITCODE -ne 0) { throw "remote unpack failed" }

Write-Host "[5/5] waiting for container + checking log..."
Start-Sleep -Seconds 12
& ssh.exe @sshArgs $target "docker logs astrbot --tail 400 2>&1 | grep -E 'tide_house|潮汐小屋|astrbot_plugin_tide_house' | tail -12"
Write-Host ""
Write-Host "Next: open the panel -> Plugins -> 潮汐小屋, page path:"
Write-Host "      /api/v1/plugins/astrbot_plugin_tide_house/views/house"
