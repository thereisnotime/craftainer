# Craftainer - Windows shortcut creator (WSL2 + WSLg)
#
# Craftainer runs inside a WSL2 distro, so run this from the clone in that distro:
#   powershell.exe -ExecutionPolicy Bypass -File create-shortcut.ps1 [-StartMenu]
#
# The distro name and folder are read from the script's own \\wsl.localhost\... path.

param(
    [switch]$StartMenu = $false,
    # Folder of the clone as Windows sees it; only CI needs to set this.
    [string]$ClonePath = $PSScriptRoot
)

$ErrorActionPreference = "Stop"

$ScriptDir = $ClonePath -replace '^Microsoft\.PowerShell\.Core\\FileSystem::', ''
if ($ScriptDir -notmatch '^\\\\wsl(?:\.localhost|\$)\\([^\\]+)(\\.+)$') {
    Write-Host "Run this from a clone inside WSL (e.g. ~/Games/Minecraft), not from $ScriptDir" -ForegroundColor Red
    exit 1
}
$Distro = $matches[1]
$LinuxDir = $matches[2] -replace '\\', '/'

# wslg.exe starts GUI apps without a console window.
$Wslg = Join-Path $env:ProgramFiles "WSL\wslg.exe"
if (-not (Test-Path $Wslg)) {
    $Wslg = Join-Path $env:SystemRoot "System32\wslg.exe"
}
if (-not (Test-Path $Wslg)) {
    Write-Host "wslg.exe not found. Run 'wsl --update' and try again." -ForegroundColor Red
    exit 1
}

# Shortcuts need an .ico on a Windows drive: wrap icon.png in an ICO header.
$DataDir = Join-Path $env:LOCALAPPDATA "Craftainer"
$IconPath = Join-Path $DataDir "craftainer.ico"
New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
Add-Type -AssemblyName System.Drawing
$Source = [System.Drawing.Image]::FromFile((Join-Path $PSScriptRoot "icon.png"))
$Bitmap = New-Object System.Drawing.Bitmap $Source, 256, 256
$Png = New-Object System.IO.MemoryStream
$Bitmap.Save($Png, [System.Drawing.Imaging.ImageFormat]::Png)
$Bitmap.Dispose()
$Source.Dispose()
$Header = [byte[]](0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 32, 0) +
    [BitConverter]::GetBytes([uint32]$Png.Length) + [BitConverter]::GetBytes([uint32]22)
[System.IO.File]::WriteAllBytes($IconPath, [byte[]]($Header + $Png.ToArray()))

$Folders = @([Environment]::GetFolderPath("Desktop"))
if ($StartMenu) {
    $Folders += [Environment]::GetFolderPath("Programs")
}

$Shell = New-Object -ComObject WScript.Shell
foreach ($Folder in $Folders) {
    $Path = Join-Path $Folder "Craftainer.lnk"
    $Shortcut = $Shell.CreateShortcut($Path)
    $Shortcut.TargetPath = $Wslg
    # No quotes around the distro name: wslg.exe takes them as part of the name
    # and fails with WSL_E_DISTRO_NOT_FOUND.
    $Shortcut.Arguments = "-d $Distro --cd `"$LinuxDir`" -- ./minecraft.py"
    $Shortcut.WorkingDirectory = $DataDir
    $Shortcut.IconLocation = "$IconPath,0"
    $Shortcut.Description = "Run Minecraft launchers (TLauncher) in a container"
    $Shortcut.Save()
    Write-Host "Created $Path" -ForegroundColor Green
}

Write-Host "To uninstall, delete the shortcut(s) and $DataDir"
