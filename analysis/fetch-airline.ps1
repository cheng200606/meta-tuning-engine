# Original CC BY 4.0 replication package, Im (2026), DOI 10.5281/zenodo.23683806.
# The only upstream release is a combined ZIP. It is not extracted or executed.
param([string]$Proxy = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$folder = Join-Path $PSScriptRoot 'out/airline-public'
$path = Join-Path $folder 'artifact_v9.zip'
$expected = 'c325103044152e336b9171f0b0b7225ed6a0ec896cc9b436270ce89cdfa69c17'
$uri = 'https://zenodo.org/records/23683806/files/artifact_v9.zip?download=1'
$opts = @{MaximumRetryCount = 3; TimeoutSec = 120}
if ($Proxy) { $opts.Proxy = $Proxy }
function Test-AirlineRelease([string]$File) {
    ((Get-Item -LiteralPath $File).Length -eq 6832165) -and
        ((Get-FileHash -Algorithm SHA256 -LiteralPath $File).Hash -eq $expected)
}
if (!(Test-Path -LiteralPath $path)) {
    [void](New-Item -ItemType Directory -Path $folder -Force)
    $part = "$path.partial"
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Invoke-WebRequest @opts -Uri $uri -OutFile $part
            break
        } catch {
            if ($attempt -eq 3 -or $_.Exception.Response) { throw }
        }
    }
    if (!(Test-AirlineRelease $part)) { throw 'Unexpected Zenodo download' }
    Move-Item -LiteralPath $part -Destination $path
}
if (!(Test-AirlineRelease $path)) { throw 'Unexpected local Zenodo artifact release' }
Write-Output 'Verified Zenodo v9. The analysis uses Airline only.'
