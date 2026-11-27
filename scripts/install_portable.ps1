<## MinerU 4.0.10 portable installer. Copies files without registry changes. #>
param(
    [string]$Destination = "",
    [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if ([string]::IsNullOrWhiteSpace($Destination)) {
    Write-Host ""
    Write-Host "MinerU 4.0.10 portable setup"
    Write-Host "Source: $Root"
    $Destination = Read-Host "Install folder (Enter = source folder)"
    if ([string]::IsNullOrWhiteSpace($Destination)) { $Destination = $Root }
}

$Destination = [IO.Path]::GetFullPath($Destination)
$sourceFull = [IO.Path]::GetFullPath($Root).TrimEnd('\')
if ($Destination.TrimEnd('\') -ieq $sourceFull) {
    Write-Host "Already running from the selected folder."
} elseif ($Destination.StartsWith($sourceFull + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "The install folder cannot be inside the source folder."
} else {
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    & robocopy $Root $Destination /E /R:2 /W:2 /COPY:DAT /DCOPY:DAT /XD .git runtime data output _cache _tmp /XF *.pyc *.pyo *.log | Out-Host
    if ($LASTEXITCODE -gt 7) { throw "Copy failed with robocopy exit code $LASTEXITCODE" }
}

foreach ($dir in @('runtime', 'data', 'output')) {
    New-Item -ItemType Directory -Path (Join-Path $Destination $dir) -Force | Out-Null
}
$meta = Join-Path $Destination 'data\install.json'
@{ version = '4.0.10'; installed_at = (Get-Date).ToUniversalTime().ToString('o'); source = $Root } | ConvertTo-Json | Set-Content -LiteralPath $meta -Encoding UTF8
Write-Host "MinerU installed at $Destination"
Write-Host "The first launch will detect CUDA or CPU and download matching components."
if (-not $NoLaunch) {
    $launcher = Join-Path $Destination '启动MinerU.bat'
    if (-not (Test-Path $launcher)) { $launcher = Join-Path $Destination 'Start-MinerU.bat' }
    Start-Process -FilePath $launcher -WorkingDirectory $Destination
}
