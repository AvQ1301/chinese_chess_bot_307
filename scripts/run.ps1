<#
.SYNOPSIS
    CCR3 - Chinese Chess Robot Windows PowerShell launcher.
.EXAMPLE
    .\scripts\run.ps1 -Mode play
    .\scripts\run.ps1 -Mode accuracy
    .\scripts\run.ps1 -Mode measure --difficulty hard
    .\scripts\run.ps1 -Mode test
#>
param(
    [ValidateSet("play", "measure", "accuracy", "suction", "test")]
    [string]$Mode = "play",

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Push-Location $RepoRoot
try {
    if ($Mode -eq "test") {
        & $PythonExe -X utf8 -m unittest discover -s tests -v
    }
    else {
        & $PythonExe -m software.game_manager.main --mode $Mode @ExtraArgs
    }
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
