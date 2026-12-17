# Stigot installer for Windows.
# - copies the app to %LOCALAPPDATA%\stigot\app
# - starts the artwork watcher at every login (Startup folder shortcut, no admin rights needed)
# - adds "Stigot" to the Start menu (opens the control panel in your browser)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here
$dest = Join-Path $env:LOCALAPPDATA 'stigot'
$app = Join-Path $dest 'app'

# Find Python (python.org installer, Microsoft Store, or py launcher)
$python = $null
foreach ($cmd in @('py', 'python')) {
    try {
        $exe = & $cmd -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) { $python = $exe.Trim(); break }
    } catch {}
}
if (-not $python) {
    Write-Host 'Python is not installed.' -ForegroundColor Red
    Write-Host 'Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run install.bat again.'
    exit 1
}
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = $python }

# Stop a running watcher or control panel from an older install
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like '*stigot*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# Copy the app
New-Item -ItemType Directory -Force -Path (Join-Path $app 'web') | Out-Null
foreach ($f in 'stigot.py', 'stigot_themes.py', 'stigot_games.py', 'stigot_deck.py', 'stigot_setup.py', 'stigot_ui.py') {
    Copy-Item (Join-Path $repo $f) $app -Force
}
Copy-Item (Join-Path $repo 'web\*') (Join-Path $app 'web') -Force
$script = Join-Path $app 'stigot.py'
$ui = Join-Path $app 'stigot_ui.py'
Remove-Item (Join-Path $dest 'stigot.py') -ErrorAction SilentlyContinue   # layout of older versions

$ws = New-Object -ComObject WScript.Shell
function New-Lnk($path, $target, $arguments, $description) {
    $s = $ws.CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $app
    $s.WindowStyle = 7
    $s.Description = $description
    $s.Save()
}

# Watcher at login
$startup = [Environment]::GetFolderPath('Startup')
New-Lnk (Join-Path $startup 'Stigot.lnk') $pythonw "-I `"$script`" --watch" 'Downloads artwork for non-Steam games added to Steam'

# Start menu entry for the control panel
$programs = [Environment]::GetFolderPath('Programs')
New-Lnk (Join-Path $programs 'Stigot.lnk') $pythonw "-I `"$ui`"" 'Stigot control panel'

# Start the watcher now (it refuses to run twice, so re-installing is safe)
Start-Process -FilePath $pythonw -ArgumentList "-I `"$script`" --watch" -WorkingDirectory $app -WindowStyle Hidden

Write-Host ''
Write-Host 'Stigot is installed and running.' -ForegroundColor Green
Write-Host 'Open "Stigot" from the Start menu for the control panel (library artwork, themes, settings).'
Write-Host "Log file: $dest\log.txt"
