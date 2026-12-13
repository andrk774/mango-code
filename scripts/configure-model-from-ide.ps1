param([Parameter(Mandatory=$true)][string]$ConfigurationDirectory)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$config=Get-Content -LiteralPath (Join-Path $ConfigurationDirectory 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if($config.localModel -or ($config.providerKind -and $config.providerKind -ne 'openai') -or ($config.endpoint -and $config.endpoint.TrimEnd('/') -ne 'https://api.openai.com/v1')){throw 'This legacy import supports the official OpenAI endpoint only. Use configure_model.py --provider for another protocol or endpoint; no key has been copied.'}
$key=Join-Path $ConfigurationDirectory 'key.dpapi'
if(-not(Test-Path -LiteralPath $key) -or -not $config.model -or $config.inputUsdPerMillion -le 0 -or $config.outputUsdPerMillion -le 0){throw 'Existing protected OpenAI configuration is incomplete'}
$private=Join-Path $root '.runtime\private'
New-Item -ItemType Directory -Path $private -Force | Out-Null
$target=Join-Path $private 'model-key.dpapi'
Copy-Item -LiteralPath $key -Destination $target
$updates=@{MODEL_PROVIDER='openai';MODEL_STRUCTURED_OUTPUTS='false';MODEL_EXPLAIN_NAME='';MODEL_FIX_NAME='';MODEL_PLAN_NAME='';MODEL_ENDPOINT='https://api.openai.com/v1';MODEL_NAME=$config.model;MODEL_INPUT_USD_PER_MILLION=[string]$config.inputUsdPerMillion;MODEL_OUTPUT_USD_PER_MILLION=[string]$config.outputUsdPerMillion;MODEL_CONFIGURED='true';MODEL_API_KEY_DPAPI=$target}
$envFile=Join-Path $root '.env'
$lines=@(Get-Content -LiteralPath $envFile -Encoding UTF8 | Where-Object {$name=($_ -split '=',2)[0]; $name -ne 'MODEL_API_KEY' -and -not $updates.ContainsKey($name)})
foreach($entry in $updates.GetEnumerator()){$lines+=($entry.Key+'='+$entry.Value)}
[IO.File]::WriteAllText($envFile,($lines -join "`n")+"`n",[Text.UTF8Encoding]::new($false))
Write-Output 'Existing model and verified price ceilings copied. Key remains Windows DPAPI encrypted. No API request sent.'
