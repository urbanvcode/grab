# Lets the Grab button in Brave (and Chrome, Edge) start the Grab app. Only for this Windows user.
$Root = Split-Path -Parent $PSScriptRoot
$Rt = Join-Path $Root 'runtime'
$Id = (Get-Content (Join-Path $PSScriptRoot 'extension-id.txt') -Raw).Trim()
$Dir = Join-Path $Rt 'native-host'
New-Item -ItemType Directory -Force $Dir | Out-Null

$Bat = Join-Path $Dir 'grab-host.bat'
Set-Content $Bat -Encoding ASCII -Value "@echo off`r`n`"$Rt\venv\Scripts\python.exe`" `"$Root\server\native_host.py`" %*"

$Json = Join-Path $Dir 'com.grab.host.json'
@{ name = 'com.grab.host'; description = 'Starts the Grab app'; path = $Bat; type = 'stdio';
   allowed_origins = @("chrome-extension://$Id/") } | ConvertTo-Json | Set-Content $Json -Encoding UTF8

foreach ($k in 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.grab.host',
               'HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\com.grab.host',
               'HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\com.grab.host') {
  New-Item -Path $k -Force | Out-Null
  Set-Item -Path $k -Value $Json
}
Write-Host "Brave can now start Grab by itself."
