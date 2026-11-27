# Grab setup: installs everything into this folder. Run again to repair or update.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Rt = Join-Path $Root 'runtime'
New-Item -ItemType Directory -Force $Rt | Out-Null
Write-Host "Grab setup" -ForegroundColor Green

# 1. uv (a small, fast Python installer), kept inside this folder
$Uv = Join-Path $Rt 'uv\uv.exe'
if (-not (Test-Path $Uv)) {
  Write-Host "Getting uv..."
  $zip = Join-Path $Rt 'uv.zip'
  Invoke-WebRequest 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' -OutFile $zip
  Expand-Archive $zip (Join-Path $Rt 'uv') -Force
  Remove-Item $zip
}
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Rt 'python'
$env:UV_CACHE_DIR = Join-Path $Rt 'uv-cache'

# 2. Python + the download tools
$Venv = Join-Path $Rt 'venv'
if (-not (Test-Path "$Venv\Scripts\python.exe")) {
  Write-Host "Setting up Python..."
  & $Uv venv --python 3.12 $Venv
}
Write-Host "Installing yt-dlp and gallery-dl..."
& $Uv pip install --python "$Venv\Scripts\python.exe" -U pip "yt-dlp[default]" gallery-dl pystray pillow
if ($LASTEXITCODE) { throw "Installing the tools failed." }

# 3. ffmpeg (joins video and sound, makes MP3)
$Ff = Join-Path $Rt 'ffmpeg'
if (-not (Test-Path "$Ff\ffmpeg.exe")) {
  Write-Host "Getting ffmpeg..."
  $zip = Join-Path $Rt 'ffmpeg.zip'
  Invoke-WebRequest 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' -OutFile $zip
  $tmp = Join-Path $Rt 'ffmpeg-tmp'
  Expand-Archive $zip $tmp -Force
  New-Item -ItemType Directory -Force $Ff | Out-Null
  Get-ChildItem $tmp -Recurse -Include ffmpeg.exe, ffprobe.exe | Copy-Item -Destination $Ff
  Remove-Item $zip; Remove-Item $tmp -Recurse -Force
}

# 4. Default save folder, asked once
$SetFile = Join-Path $Root 'settings.json'
$set = if (Test-Path $SetFile) { Get-Content $SetFile -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
if (-not $set.main_folder) {
  Add-Type -AssemblyName System.Windows.Forms
  $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
  $dlg.Description = 'Choose where Grab saves your downloads (you can change it later in Settings)'
  $dlg.SelectedPath = Join-Path $HOME 'Downloads'
  $dlg.ShowNewFolderButton = $true
  # An invisible always-on-top owner keeps the folder window in front of everything else.
  $owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true; ShowInTaskbar = $false; Opacity = 0 }
  $owner.Show(); $owner.Activate()
  Write-Host "Choose your downloads folder in the window that just opened..."
  $folder = if ($dlg.ShowDialog($owner) -eq 'OK') { $dlg.SelectedPath } else { Join-Path $HOME 'Downloads\Grab' }
  $owner.Close()
  $set | Add-Member -Force main_folder $folder
  $set | ConvertTo-Json -Depth 5 | Set-Content $SetFile -Encoding UTF8
  Write-Host "Downloads go to: $folder"
}

# 5. Let the Brave button start Grab by itself
& (Join-Path $PSScriptRoot 'register-host.ps1')

# 6. Desktop shortcut
$sh = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Grab.lnk'))
$sh.TargetPath = "$Venv\Scripts\pythonw.exe"
$sh.Arguments = "`"$Root\server\grab.py`""
$sh.WorkingDirectory = $Root
$sh.IconLocation = "$Venv\Scripts\pythonw.exe,0"
$sh.Save()

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host "Brave button: open brave://extensions, switch on Developer mode, click 'Load unpacked' and pick:"
Write-Host "  $Root\extension"
Write-Host "Start Grab with the desktop shortcut or 'Start Grab.bat'."
