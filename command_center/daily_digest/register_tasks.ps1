param(
    [string]$PythonExe = "python",
    [string]$Recipient = "keshavamurthy.hg@consultant.volvo.com"
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$runner = Join-Path $PSScriptRoot "run_digest.py"
$workingDays = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "06:20"
$afternoon = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At "14:50"
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)

$morningAction = New-ScheduledTaskAction -Execute $PythonExe -Argument ('"{0}" --period morning --send --recipient "{1}"' -f $runner, $Recipient) -WorkingDirectory $projectRoot
$afternoonAction = New-ScheduledTaskAction -Execute $PythonExe -Argument ('"{0}" --period afternoon --send --recipient "{1}"' -f $runner, $Recipient) -WorkingDirectory $projectRoot

Register-ScheduledTask -TaskName "VCE Ops Command Center Digest - Morning" -Action $morningAction -Trigger $workingDays -Principal $principal -Settings $settings -Description "Weekday 06:20 IST operations digest using yesterday's support actions and current operational data." -Force
Register-ScheduledTask -TaskName "VCE Ops Command Center Digest - Afternoon" -Action $afternoonAction -Trigger $afternoon -Principal $principal -Settings $settings -Description "Weekday 14:50 IST operations digest using today's support actions and current operational data." -Force

Write-Host "Registered weekday digest tasks at 06:20 and 14:50 (machine local time must be IST)."
