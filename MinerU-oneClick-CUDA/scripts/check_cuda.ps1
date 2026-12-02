param([ValidateSet('auto','cuda','cpu')][string]$Device = 'auto')
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'runtime\python\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & (Join-Path $PSScriptRoot 'bootstrap_python.ps1')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $python -I -s -B -c "import os,runpy,sys; p=sys.argv.pop(1); sys.path.insert(0,os.path.dirname(p)); runpy.run_path(p,run_name='__main__')" (Join-Path $root 'app\launcher.py') --device $Device --check
exit $LASTEXITCODE
