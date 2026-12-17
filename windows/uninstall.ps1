# Stigot uninstaller for Windows. Artwork and themes already installed stay in Steam.
$dest = Join-Path $env:LOCALAPPDATA 'stigot'

Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like '*stigot*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Remove-Item (Join-Path ([Environment]::GetFolderPath('Startup')) 'Stigot.lnk') -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath('Programs')) 'Stigot.lnk') -Force -ErrorAction SilentlyContinue
Remove-Item $dest -Recurse -Force -ErrorAction SilentlyContinue

Write-Host 'Stigot has been removed. Artwork and themes already installed stay in Steam.' -ForegroundColor Green
