$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvPy = Join-Path $RepoRoot ".venv-win\Scripts\python.exe"
$Py = if (Test-Path $VenvPy) { $VenvPy } else { "python" }

$env:PYTHONPATH = "$RepoRoot\shared;$RepoRoot\magi-brain;$RepoRoot\magi-win"
& $Py -m pytest "$RepoRoot\tests" -v
