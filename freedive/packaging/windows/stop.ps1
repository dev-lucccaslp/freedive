# Closes a FreeDive running from -Dest (its window, brain and client), so the
# installer can replace its files. Used by FreeDive-Setup.exe before it copies.
param([Parameter(Mandatory = $true)] [string] $Dest)
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe' OR Name = 'freedive-windows.exe'" |
  Where-Object { $_.CommandLine -and $_.CommandLine -like "*$Dest*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
