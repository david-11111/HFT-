$ErrorActionPreference = "Stop"

Set-Location (Split-Path $MyInvocation.MyCommand.Path -Parent | Split-Path -Parent)

$dataFile = ".coverage.ci.$PID"
python -m coverage run --data-file $dataFile --source=metacog -m unittest discover -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m coverage report --data-file $dataFile --fail-under=90
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
