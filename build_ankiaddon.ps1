param(
    [string]$OutputName = "anki_llm_checker.ankiaddon"
)

$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$output = Join-Path $source $OutputName
$staging = Join-Path $source ".ankiaddon-build"
$excludeNames = @(
    ".ankiaddon-build",
    ".git",
    ".github",
    ".gitignore",
    ".DS_Store",
    "__pycache__",
    "install_to_anki.sh",
    "install_to_anki.ps1",
    "build_ankiaddon.sh",
    "build_ankiaddon.ps1"
)

if (Test-Path $staging) {
    Remove-Item -Path $staging -Recurse -Force
}

if (Test-Path $output) {
    Remove-Item -Path $output -Force
}

New-Item -ItemType Directory -Path $staging | Out-Null

Get-ChildItem -Path $source -Force | Where-Object {
    $excludeNames -notcontains $_.Name -and
    $_.Name -notlike "*.ankiaddon" -and
    $_.Name -notlike "*.zip"
} | ForEach-Object {
    $destination = Join-Path $staging $_.Name
    if ($_.PSIsContainer) {
        Copy-Item -Path $_.FullName -Destination $destination -Recurse -Force
    } else {
        Copy-Item -Path $_.FullName -Destination $destination -Force
    }
}

$zipPath = [System.IO.Path]::ChangeExtension($output, ".zip")
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath -Force
Move-Item -Path $zipPath -Destination $output -Force
Remove-Item -Path $staging -Recurse -Force

Write-Host "Built package: $output"
Write-Host "Upload this .ankiaddon file at https://ankiweb.net/shared/addons/"
