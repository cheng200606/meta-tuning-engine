# Pinned MobileJudgeBench v1.0.0 metadata only. Does not run the mobile benchmark.
param([string]$Proxy = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$revision = '2170e51c79ba52d8c8d1e0e224c8f7f42b004324'
$uri = "https://huggingface.co/datasets/WesleyWzq/MobileJudgeBench/raw/$revision"
$directory = Join-Path $PSScriptRoot 'out/mobile-judge-bench'
New-Item -ItemType Directory -Path $directory -Force | Out-Null
$opts = @{MaximumRetryCount = 3; TimeoutSec = 45}
if ($Proxy) { $opts.Proxy = $Proxy }
$sha = @{
    'CHECKSUMS_files.sha256' = 'a77b81d922449ee24e7fb33de187db95433839910c992efe9c74f2873602c356'
    'annotations.csv' = 'bfa396037ec7509de285c8e9cf93f49833d61298b0e606a06ecc01b94f8c7886'
    'tasks.csv' = 'bc4c5c0f6fffe66f9cfc5d4c86acdaa0c42c0b8dabd4e57e90867d8555d3d9b5'
}
foreach ($file in $sha.Keys) {
    $path = Join-Path $directory $file
    if (!(Test-Path -LiteralPath $path)) {
        $part = "$path.partial"
        # Network EOFs can precede any HTTP response. Retry those without accepting a partial file.
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try {
                Invoke-WebRequest @opts -Uri "$uri/$file" -OutFile $part
                break
            } catch {
                if ($attempt -eq 3 -or $_.Exception.Response) { throw }
            }
        }
        if ((Get-FileHash -LiteralPath $part).Hash -ne $sha[$file]) { throw "Wrong download hash for $file" }
        Move-Item -LiteralPath $part -Destination $path
    }
    if ((Get-FileHash -LiteralPath $path).Hash -ne $sha[$file]) { throw "Wrong local hash for $file" }
    Write-Output "Verified $file"
}
