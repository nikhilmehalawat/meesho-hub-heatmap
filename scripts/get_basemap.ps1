# Downloads the offline OpenStreetMap vector basemap (Protomaps) for this app.
# Run from the repo root in PowerShell:
#     powershell -ExecutionPolicy Bypass -File scripts\get_basemap.ps1
#
# Downloads ONLY these cut-outs of the daily Protomaps planet build (not the whole world):
#   1. world_ctx.pmtiles : South Asia context, zoom 0-6
#   2. india.pmtiles     : India (+ margin), zoom 7-8      -> scripts\regions\india_cover_z6.geojson
#   3. detail.pmtiles    : data states + neighbours, z 9-13 -> scripts\regions\detail_cover_z8.geojson
# Output goes to build\raw\ (git-ignored). Claude then processes it into static\basemap\.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root    = Split-Path -Parent $PSScriptRoot
$regions = Join-Path $PSScriptRoot "regions"
$tools   = Join-Path $root "build\tools"
$out     = Join-Path $root "build\raw"
New-Item -ItemType Directory -Force $tools, $out | Out-Null

# ---- 1. pmtiles CLI (official release from GitHub) --------------------------------
$exe = Join-Path $tools "pmtiles.exe"
if (-not (Test-Path $exe)) {
    Write-Host "Downloading pmtiles CLI from GitHub..."
    $rel   = Invoke-RestMethod "https://api.github.com/repos/protomaps/go-pmtiles/releases/latest"
    $arch  = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x86_64" }
    $asset = $rel.assets | Where-Object { $_.name -like "*Windows_$arch.zip" } | Select-Object -First 1
    if (-not $asset) { throw "No Windows $arch build found in pmtiles release $($rel.tag_name)" }
    $zip = Join-Path $tools $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip
    Expand-Archive $zip -DestinationPath $tools -Force
    $found = Get-ChildItem $tools -Recurse -Filter pmtiles.exe | Select-Object -First 1
    if ($found.FullName -ne $exe) { Move-Item $found.FullName $exe -Force }
}
& $exe version

# ---- 2. find the latest daily planet build ----------------------------------------
$build = $null
for ($i = 0; $i -lt 21 -and -not $build; $i++) {
    $d = (Get-Date).AddDays(-$i).ToString("yyyyMMdd")
    $u = "https://build.protomaps.com/$d.pmtiles"
    & $exe show $u *> $null
    if ($LASTEXITCODE -eq 0) { $build = $u }
}
if (-not $build) { throw "Could not find a Protomaps build from the last 3 weeks." }
Write-Host "Using build: $build"

$jobs = @(
    @{ name = "world_ctx"; args = @("--bbox=55,0,105,42", "--maxzoom=6") },
    @{ name = "india";     args = @("--region=$regions\india_cover_z6.geojson", "--minzoom=7", "--maxzoom=8") },
    @{ name = "detail";    args = @("--region=$regions\detail_cover_z8.geojson", "--minzoom=9", "--maxzoom=13") }
)

# ---- 3. dry run: show sizes before downloading ------------------------------------
Write-Host "`n=== Estimated download sizes (dry run) ==="
foreach ($j in $jobs) {
    Write-Host "--- $($j.name)"
    & $exe extract $build (Join-Path $out "$($j.name).pmtiles") @($j.args) --dry-run
}
$ok = Read-Host "`nProceed with the download? (y/n)"
if ($ok -ne "y") { Write-Host "Cancelled."; exit 1 }

# ---- 4. extract ----------------------------------------------------------------------
foreach ($j in $jobs) {
    Write-Host "`n=== Extracting $($j.name) ==="
    & $exe extract $build (Join-Path $out "$($j.name).pmtiles") @($j.args) --download-threads=4
    if ($LASTEXITCODE -ne 0) { throw "extract $($j.name) failed" }
}
Set-Content (Join-Path $out "SOURCE.txt") "$build`nextracted $(Get-Date -Format s)"
Write-Host "`nDone. Files in $out :"
Get-ChildItem $out | Format-Table Name, @{n="MB"; e={[math]::Round($_.Length / 1MB, 1)}}
Write-Host "Tell Claude the download finished."
