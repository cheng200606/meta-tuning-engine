# Only the eight public Telecom result files. No runner, model endpoint or Retail task access.
param([string]$Proxy = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$revision = '989d3285ae669e49503324bdb9981bf14fccedeb'
$record = Get-Content -LiteralPath (Join-Path $PSScriptRoot '../docs/paper/telecom.json') -Raw |
    ConvertFrom-Json -AsHashtable
if ($record.revision -ne $revision -or $record.files.Count -ne 8) { throw 'Unexpected Telecom revision or file count' }
$uri = "https://raw.githubusercontent.com/sierra-research/tau2-bench/$revision/data/tau2/results/final"
$directory = Join-Path $PSScriptRoot 'out/telecom-public'
$checkout = Join-Path $PSScriptRoot 'out/tau2-bench-v2.0.0/data/tau2/results/final'
$opts = @{ MaximumRetryCount = 3; TimeoutSec = 180 }
if ($Proxy) { $opts.Proxy = $Proxy }
function Test-TelecomFileHash([string]$Path, [string]$Expected) {
    if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Expected) { return $true }
    # Account for git autocrlf in a local Windows checkout.
    $lf = [IO.File]::ReadAllText($Path, [Text.UTF8Encoding]::new($false,$true)).Replace([Environment]::NewLine, [string][char]10)
    $hash = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($lf))
    return [Convert]::ToHexString($hash) -eq $Expected
}
foreach ($file in $record.files.Keys) {
    if ($file -cnotmatch '^(gpt-4\.1-2025-04-14|o4-mini-2025-04-16)_telecom(-workflow)?_(op|default)_gpt-4\.1-2025-04-14_4trials\.json$') {
        throw "Unexpected public result name $file"
    }
    $sha = $record.files[$file].sha256
    $path = Join-Path $checkout $file
    if (!(Test-Path -LiteralPath $path)) { $path = Join-Path $directory $file }
    if (!(Test-Path -LiteralPath $path)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
        $part = "$path.partial"
        Invoke-WebRequest @opts -Uri "$uri/$file" -OutFile $part
        if (!(Test-TelecomFileHash $part $sha)) { throw "Wrong download hash for $file" }
        Move-Item -LiteralPath $part -Destination $path
    }
    if (!(Test-TelecomFileHash $path $sha)) { throw "Wrong local hash for $file" }
    Write-Output "Verified $file"
}
