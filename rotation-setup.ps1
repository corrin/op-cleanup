param([string]$ExtensionId, [string]$Account, [switch]$Remove)
$ErrorActionPreference = "Stop"
$dir = Join-Path $env:LOCALAPPDATA 'RotationAssistant'
$key = 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.opcleanup.rotation'
$manifest = Join-Path $dir 'host.json'
if ($Remove) {
    if (Test-Path -LiteralPath $key) { Remove-Item -LiteralPath $key }
    foreach ($name in 'host.json','account.txt') {
        $file = Join-Path $dir $name
        if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
    }
    return
}
if ($ExtensionId -cnotmatch '^[a-p]{32}$' -or [string]::IsNullOrWhiteSpace($Account)) { throw 'Supply -ExtensionId and -Account' }
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { py -3.12 -m venv (Join-Path $PSScriptRoot '.venv') }
& $python -m pip install onepassword-sdk==0.5.0 publicsuffix2==2.20191221
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$utf8 = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText((Join-Path $dir 'account.txt'), $Account.Trim(), $utf8)
$json = @{
    name='com.opcleanup.rotation'
    description='Rotation Assistant'
    path=(Join-Path $PSScriptRoot 'rotation-host.cmd')
    type='stdio'
    allowed_origins=@("chrome-extension://$ExtensionId/")
} | ConvertTo-Json
[System.IO.File]::WriteAllText($manifest, $json, $utf8)
New-Item -Path $key -Force | Out-Null
Set-Item -LiteralPath $key -Value $manifest
