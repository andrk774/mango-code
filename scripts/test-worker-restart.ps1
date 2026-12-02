$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$env:PGHOSTADDR='127.0.0.1';$env:PGCONNECT_TIMEOUT='5'
$health=& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'operations.py') health | ConvertFrom-Json
if(@($health.task_counts | Where-Object {$_.state -in @('queued','running') -and $_.count -gt 0}).Count){throw 'Worker restart test requires an idle queue'}
$pidFile=Join-Path $root '.runtime\worker-service\pid'
$previous=[int](Get-Content -LiteralPath $pidFile)
$process=Get-CimInstance Win32_Process -Filter ('ProcessId='+$previous)
$entry=Join-Path $PSScriptRoot 'worker_service.py'
if(-not $process -or -not $process.CommandLine.Contains($entry)){throw 'Worker process identity mismatch; no process stopped'}
$started=[DateTime]::UtcNow
Stop-Process -Id $previous -Force
$restarted=$null
for($i=0;$i -lt 24;$i++){
    Start-Sleep -Seconds 5
    $current=[int](Get-Content -LiteralPath $pidFile)
    if($current -ne $previous){
        $candidate=Get-CimInstance Win32_Process -Filter ('ProcessId='+$current)
        if($candidate -and $candidate.CommandLine.Contains($entry)){$restarted=$current;break}
    }
}
if(-not $restarted){throw 'Scheduled worker did not restart within two minutes'}
$output=Join-Path $root '.runtime\worker-restart.json'
@{status='PASS';oldPid=$previous;newPid=$restarted;elapsedSeconds=([DateTime]::UtcNow-$started).TotalSeconds;scope='Actual idle worker termination and automatic Scheduled Task recovery; no manual Start command after termination'} | ConvertTo-Json | Set-Content -LiteralPath $output -Encoding UTF8
Write-Output 'PASS: worker restarted automatically after process termination'
