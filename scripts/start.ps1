param(
  [int]$Port = 8000,
  [string]$HostAddr = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Get-ListeningPidOnPort([int]$port) {
  $lines = netstat -ano | Select-String -Pattern (":$port\s+.*LISTENING\s+\d+$")
  foreach ($m in $lines) {
    $parts = ($m.Line -split "\s+") | Where-Object { $_ -ne "" }
    if ($parts.Count -ge 5) {
      $listenerPid = [int]$parts[-1]
      return $listenerPid
    }
  }
  return $null
}

$listenerPid = Get-ListeningPidOnPort $Port
if ($null -ne $listenerPid) {
  Write-Host "Port $Port is in use by PID $listenerPid. Killing it..."
  # Kill the whole process tree to handle uvicorn reloader parent/child.
  cmd /c "taskkill /PID $listenerPid /F /T >nul 2>nul"
  # Fallback: Stop-Process (sometimes taskkill says not found)
  try { Stop-Process -Id $listenerPid -Force -ErrorAction SilentlyContinue } catch {}

  # Port release can be slightly delayed on Windows; retry a bit.
  $maxTries = 15
  for ($i = 1; $i -le $maxTries; $i++) {
    Start-Sleep -Milliseconds 300
    $listenerPid2 = Get-ListeningPidOnPort $Port
    if ($null -eq $listenerPid2) {
      break
    }
    # Keep trying to terminate whoever holds the port now.
    cmd /c "taskkill /PID $listenerPid2 /F /T >nul 2>nul"
    try { Stop-Process -Id $listenerPid2 -Force -ErrorAction SilentlyContinue } catch {}
    if ($i -eq $maxTries) {
      throw "Port $Port still in use by PID $listenerPid2 after taskkill."
    }
  }
}

Write-Host "Starting uvicorn on http://$HostAddr`:$Port ..."
python -m uvicorn backend.main:app --reload --host $HostAddr --port $Port

