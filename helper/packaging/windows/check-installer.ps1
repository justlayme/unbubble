# Installs the finished setup file without questions, uses the app that it put there, and removes it again.
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$setup = Start-Process dist\Unbubble-Setup.exe -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TASKS=" -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "The installer ended with $($setup.ExitCode)" }
$folder = "$env:LOCALAPPDATA\Programs\Unbubble"
if ((Get-ItemProperty HKCU:\Software\Classes\unbubble\shell\open\command)."(default)" -notlike "*Unbubble.exe*") { throw "unbubble:// links aren't registered" }
python packaging\check_build.py "$folder\Unbubble.exe"
$gone = Start-Process "$folder\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
if ($gone.ExitCode -ne 0) { throw "The uninstaller ended with $($gone.ExitCode)" }
if (Test-Path "$folder\Unbubble.exe") { throw "The uninstaller left the app behind" }
