param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root 'runtime'
$work = Join-Path $runtime 'bootstrap'
$logs = Join-Path $root 'data\logs'
$temp = Join-Path $root 'data\temp'
New-Item -ItemType Directory -Force -Path $work,$logs,$temp | Out-Null
$log = Join-Path $logs 'python-bootstrap.log'
$env:TEMP = $temp
$env:TMP = $temp
'PYTHONHOME','PYTHONPATH','PYTHONSTARTUP' | ForEach-Object { Remove-Item "Env:$_" -ErrorAction SilentlyContinue }
$env:PYTHONNOUSERSITE = '1'
$matrix = Get-Content -LiteralPath (Join-Path $root 'cuda-matrix.json') -Raw | ConvertFrom-Json
$dest = Join-Path $runtime 'python'
$exe = Join-Path $dest 'python.exe'
$archive = Join-Path $work 'cpython-windows-amd64.tar.gz.part'
$curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
function Note($message) {
    Add-Content -LiteralPath $log -Encoding UTF8 -Value ("{0:o} {1}" -f (Get-Date),$message)
    Write-Host $message
}
function Test-Python($path) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
    $actual = & $path -B -I -c "import platform, struct, ssl, ensurepip; print(platform.python_version(), struct.calcsize('P') * 8)"
    return ($LASTEXITCODE -eq 0 -and $actual -eq "$($matrix.python) 64")
}
function Test-Archive {
    if (-not (Test-Path -LiteralPath $archive -PathType Leaf) -or
        (Get-Item -LiteralPath $archive).Length -lt 40000000) { return $false }

    $stream = [IO.File]::OpenRead($archive)
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $digest = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
            return ($digest -eq $matrix.python_sha256)
        } finally { $sha.Dispose() }
    } finally { $stream.Dispose() }
}
$lock = $null
$stage = $null
try {
    for ($i = 0; $i -lt 600 -and $null -eq $lock; $i++) {
        try { $lock = [IO.File]::Open((Join-Path $work 'python.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
        catch [IO.IOException] { Start-Sleep -Milliseconds 500 }
    }
    if ($null -eq $lock) { throw 'Timed out waiting for another Python installation.' }
    if (Test-Python $exe) { Note "Portable Python $($matrix.python) already ready."; exit 0 }
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
    $tag = $matrix.python_release
    $file = "cpython-$($matrix.python)%2B$tag-x86_64-pc-windows-msvc-install_only.tar.gz"
    $sources = @(
        "https://mirror.nju.edu.cn/github-release/astral-sh/python-build-standalone/$tag/$file",
        "https://mirrors.ustc.edu.cn/github-release/astral-sh/python-build-standalone/$tag/$file",
        "https://github.com/astral-sh/python-build-standalone/releases/download/$tag/$file"
    )
    foreach ($url in $sources) {
        if (Test-Archive) { break }
        $offset = if (Test-Path -LiteralPath $archive) { (Get-Item -LiteralPath $archive).Length } else { 0 }
        Note "Downloading $url (resume offset: $offset bytes)"
        & $curl -q --location --fail --show-error --silent --connect-timeout 8 --speed-time 25 --speed-limit 1024 --continue-at - --output $archive $url 2>> $log
        $code = $LASTEXITCODE
        if (Test-Archive) { break }
        if ($code -in 0,33) {
            Note "Archive size, hash or HTTP range invalid. Retrying this source from byte zero."
            if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force }
            & $curl -q --location --fail --show-error --silent --connect-timeout 8 --speed-time 25 --speed-limit 1024 --output $archive $url 2>> $log
            if ($LASTEXITCODE -eq 0 -and -not (Test-Archive)) { Remove-Item -LiteralPath $archive -Force }
        }
    }
    if (-not (Test-Archive)) { throw "No source produced the expected archive. Check the network or place the official archive at $archive." }
    $stage = Join-Path $work ("stage-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage | Out-Null
    & $tar -xzf $archive -C $stage 2>> $log
    if ($LASTEXITCODE -ne 0) { throw 'CPython extraction failed.' }
    $extracted = Join-Path $stage 'python'
    if (-not (Test-Python (Join-Path $extracted 'python.exe'))) { throw 'Extracted CPython failed verification.' }
    if (Test-Path -LiteralPath $dest) {
        $backup = Join-Path $runtime ("python-backup-" + [guid]::NewGuid().ToString('N'))
        [IO.Directory]::Move($dest, $backup)
        try { [IO.Directory]::Move($extracted, $dest) }
        catch { [IO.Directory]::Move($backup, $dest); throw }
    } else { [IO.Directory]::Move($extracted, $dest) }
    Remove-Item -LiteralPath $archive -Force
    Note "Portable Python $($matrix.python) ready at $dest"
    exit 0
} catch {
    Note "ERROR: $($_.Exception.Message)"
    exit 1
} finally {
    if ($stage -and (Test-Path -LiteralPath $stage)) {
        $resolved = (Resolve-Path -LiteralPath $stage).Path
        if ([IO.Path]::GetDirectoryName($resolved) -eq $work -and $resolved -match '[\\/]stage-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Continue
        }
    }
    if ($null -ne $lock) { $lock.Dispose() }
}
