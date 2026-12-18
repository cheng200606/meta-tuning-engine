# Run from repository root with PowerShell 7. Fetch only public development judgments.
param([string]$Proxy)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$rev = 'b6d17e646009d6cb63d5dd7be78807b680693f61'
$dir = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'out/arb'))
$repo = Join-Path $dir 'source'
$origin = 'https://huggingface.co/datasets/McGill-NLP/agent-reward-bench'
$gitOptions = @()
$httpOptions = @{}
if ($Proxy) {
  $gitOptions += @('-c', "http.proxy=$Proxy")
  $httpOptions.Proxy = $Proxy
}
if (!(Test-Path "$repo/.git")) {
  git @gitOptions clone --depth 1 --filter=blob:none --no-checkout $origin $repo
  if ($LASTEXITCODE) { throw 'Cannot fetch public metadata' }
}
if (!(git -C $repo rev-parse -q --verify "$rev^{commit}")) {
  git @gitOptions -C $repo fetch --filter=blob:none --depth=1 origin $rev
  if ($LASTEXITCODE) { throw 'Cannot fetch pinned revision' }
}
if ((git -C $repo rev-parse "$rev^{tree}") -ne '9c7a681205a9ad8bb4b5016b7517f0c9cb0cb89e') {
  throw 'Unexpected public archive tree'
}
# Retain the source card and its terms next to the pinned inputs, including on a cached replay.
$card = Join-Path $dir 'README.md'
$cardId = 'd98445588c00263120e2be23c237d4258889a5e3'
if ((git -C $repo rev-parse "$rev^{}:README.md") -ne $cardId) { throw 'Unexpected dataset card in source tree' }
if (!(Test-Path -LiteralPath $card)) {
  Invoke-WebRequest @httpOptions "$origin/raw/$rev/README.md" -OutFile "$card.partial" -TimeoutSec 60 -MaximumRetryCount 3
  if ((git hash-object --no-filters "$card.partial") -ne $cardId) { throw 'Dataset card mismatch' }
  Move-Item -LiteralPath "$card.partial" -Destination $card
}
if ((git hash-object --no-filters $card) -ne $cardId) { throw 'Dataset card mismatch' }
Write-Output "AgentRewardBench terms of use are in $card"
git -C $repo ls-tree -r $rev judgments data | Select-String '/(functional|gpt-4o-mini|(gpt-4o(-mini)?|qwen-2.5-vl|claude-3.7-sonnet|llama-3.3-70b)-(noaxtree|noscreen))/|data/(annotations|splits).csv' |
  ForEach-Object { $_.Line } | Set-Content "$dir/tree.txt"
if ($LASTEXITCODE -ne 0) { throw 'Missing archive tree' }
foreach ($key in 'annotations','splits') {
  if (!(Test-Path "$dir/$key.csv")) {
    Invoke-WebRequest @httpOptions "$origin/resolve/$rev/data/$key.csv" -OutFile "$dir/$key.csv.partial" -TimeoutSec 60 -MaximumRetryCount 3
    Move-Item -LiteralPath "$dir/$key.csv.partial" -Destination "$dir/$key.csv"
  }
  $oid = git hash-object --no-filters "$dir/$key.csv"
  if ($LASTEXITCODE -or $oid -ne (git -C $repo rev-parse "$rev^{}:data/$key.csv")) { throw "CSV mismatch for $key" }
}
$dev = @{}
Import-Csv "$dir/splits.csv" | Where-Object split -eq 'dev' | ForEach-Object {
  $dev[$_.task_id.Replace('assistantbench.validation.', 'assistantbench.improved.validation.')] = $true
}
$files = Get-Content "$dir/tree.txt" | ForEach-Object {
  $name = $_.Split("`t")[1]
  if ($name -cmatch '/GenericAgent-(anthropic_claude-3\.7-sonnet|gpt-4o-2024-11-20|Qwen_Qwen2\.5-VL-72B-Instruct)/' -and
      $dev.ContainsKey([IO.Path]::GetFileNameWithoutExtension($name).Replace('.resized',''))) { $name }
}
if ($files.Count -ne 1683) { throw 'Unexpected development coordinates' }
$files | ForEach-Object -ThrottleLimit 4 -Parallel {
  $path = Join-Path $using:dir $_
  if (!(Test-Path -LiteralPath $path)) {
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
    $uri = "$using:origin/resolve/$using:rev/$_"
    $options = @{}
    if ($using:Proxy) { $options['Proxy'] = $using:Proxy }
    for ($attempt=1; $attempt -le 5; $attempt++) {
      try {
        Invoke-WebRequest @options $uri -OutFile "$path.partial" -TimeoutSec 90 -MaximumRetryCount 2 -RetryIntervalSec 5 -ErrorAction Stop
        break
      } catch {
        if ($attempt -eq 5) { throw }
        Start-Sleep -Seconds (3*$attempt)
      }
    }
    Rename-Item -LiteralPath "$path.partial" -NewName ([IO.Path]::GetFileName($path))
  }
}
$missing = $files | Where-Object { !(Test-Path -LiteralPath (Join-Path $dir $_)) }
if ($missing) { throw 'Some records are missing. Re-run to complete the archive.' }
Write-Output "Located $($files.Count) published development judge records."
