param([switch]$Start)
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$python=Join-Path $root '.venv\Scripts\pythonw.exe'
$entry=Join-Path $PSScriptRoot 'worker_service.py'
if(-not(Test-Path -LiteralPath $python)){throw 'Create the project virtual environment first'}
$identity=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$name='Mango Code Worker'
$existing=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if($existing -and ($existing.Actions.Execute -ne $python -or $existing.Actions.Arguments -ne ('"'+$entry+'"'))){throw 'A different scheduled task has this name; it was not changed'}
$action=New-ScheduledTaskAction -Execute $python -Argument ('"'+$entry+'"') -WorkingDirectory $root
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $identity
$watchdog=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$principal=New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($trigger,$watchdog) -Principal $principal -Settings $settings -Force | Out-Null
if($Start){Start-ScheduledTask -TaskName $name}
Write-Output 'Installed Mango Code Worker for the current Windows user; logon start, failure restart and one-minute watchdog enabled.'
