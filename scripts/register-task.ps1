# Optional: start at Windows logon via Task Scheduler. Run once in PowerShell as the same user.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Error "Create the venv first by running scripts\start.ps1 once."
}
$Action = New-ScheduledTaskAction -Execute $Python -Argument "-m ara_clone serve" -WorkingDirectory $RepoRoot
$Trigger = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "ARA-clone" -Action $Action -Trigger $Trigger -Description "Local ARA-clone GNSS dashboard" | Out-Null
Write-Host "Registered Task Scheduler task 'ARA-clone' (at logon). Unregister with: Unregister-ScheduledTask -TaskName ARA-clone -Confirm:`$false"
