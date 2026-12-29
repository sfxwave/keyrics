# Makes dist/keyrics.exe: Python, keyrics and the setup page in one file. Run it on Windows, in this repository.
$ErrorActionPreference = "Stop"
python -m pip install --quiet . pyinstaller pillow
$options = "--noconfirm", "--onefile", "--collect-data", "keyrics", "--collect-data", "soundcard", "--collect-all", "winrt",
           "--icon", "$PWD/assets/logo.png", "--specpath", "build", "tools/windows_app.py"
python -m PyInstaller @options --windowed --name keyrics
if ($LASTEXITCODE) { exit 1 }
# the app itself can't print, so try the same thing with a terminal
python -m PyInstaller @options --console --name keyrics-check --distpath build
if ($LASTEXITCODE) { exit 1 }
build/keyrics-check.exe --version
if ($LASTEXITCODE) { exit 1 }
$said = (build/keyrics-check.exe song 2>&1 | Out-String)
if ($said -notmatch "Nothing is playing") { Write-Output $said; exit 1 }
exit 0  # "Nothing is playing" ended with 1
