# Optional: start at Windows logon via Task Scheduler. Run once in PowerShell as the same user.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Error "Create the venv first by running scripts\start.ps1 once."
}
$Action = New-ScheduledTaskAction -Execute $Python -Argument "-m storningsverket serve" -WorkingDirectory $RepoRoot
$Trigger = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "Storningsverket" -Action $Action -Trigger $Trigger -Description "Local Störningsverket (Pejl m/26) GNSS dashboard" | Out-Null
Write-Host "Registered Task Scheduler task 'Storningsverket' (at logon). Unregister with: Unregister-ScheduledTask -TaskName Storningsverket -Confirm:`$false"
