# Render a local working draft with the official unmodified 2026 preprint style.
param([string]$Proxy = '', [switch]$Offline, [switch]$Reproduce)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$draft = Join-Path $PSScriptRoot 'out/neurips-draft'
$source = Join-Path $PSScriptRoot '../docs/paper/en'
$style = 'https://media.neurips.cc/Conferences/NeurIPS2026/Formatting_Instructions_For_NeurIPS_2026.zip'
$hash = '82473931E3EF710FCD3F4A8CD4119B9DE32E56825F90F9E5A6D55F2D01B817D9'
New-Item -ItemType Directory -Path $draft -Force | Out-Null
$originalProxy = $env:HTTPS_PROXY
$originalEpoch = $env:SOURCE_DATE_EPOCH
Push-Location $draft
try {
    $options = @{}
    if ($Proxy) {
        $env:HTTPS_PROXY = $Proxy
        $options.Proxy = $Proxy
    }
    if (!(Test-Path -LiteralPath 'style.zip')) {
        if ($Offline) { throw 'Formatting archive not cached' }
        Invoke-WebRequest @options -Uri $style -TimeoutSec 50 -OutFile 'style.zip'
    }
    if ((Get-FileHash 'style.zip').Hash -ne $hash) { throw 'Unexpected formatting archive version' }
    $zip = [IO.Compression.ZipFile]::OpenRead((Join-Path $draft 'style.zip'))
    try {
        [IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry('neurips_2026.sty'),
            (Join-Path $draft 'neurips_2026.sty'),$true)
    } finally { $zip.Dispose() }
    foreach ($file in @('main.tex','references.tex','comparison.png','telecom.png','budget.png','coverage.png','airline.png','advice.png')) {
        Copy-Item -LiteralPath (Join-Path $source $file) -Destination $draft
    }
    $flags = @('--untrusted','--keep-logs')
    if ($Offline) { $flags += '--only-cached' }
    # Preserve the first typesetting time of the archived draft only when reproducing it.
    if ($Reproduce) { $env:SOURCE_DATE_EPOCH = '1797687970' } # 2026-12-19 13:46:10 UTC
    & tectonic @flags main.tex
    if ($LASTEXITCODE) { throw 'English manuscript did not compile' }
    if (Select-String -Path 'main.log' -Pattern 'Missing character|Overfull|undefined references|undefined citations|Undefined control' -Quiet) {
        throw 'Manuscript has a font, layout or cross-reference error. Inspect main.log.'
    }
    Copy-Item -LiteralPath 'main.pdf' -Destination $source
} finally {
    $env:HTTPS_PROXY = $originalProxy
    $env:SOURCE_DATE_EPOCH = $originalEpoch
    Pop-Location
}
