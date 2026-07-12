param(
    [string]$PluginName = "anki-llm-checker",
    [string]$OutputName
)

$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$pluginDir = Join-Path $source $PluginName
if (-not (Test-Path $pluginDir -PathType Container)) {
    Write-Error "Plugin directory not found: $pluginDir"
    Write-Host "Usage: .\build_ankiaddon.ps1 [-PluginName <plugin-dir>] [-OutputName <output-name.ankiaddon>]"
    exit 1
}

if (-not $OutputName) {
    $manifestPath = Join-Path $pluginDir "manifest.json"
    if (Test-Path $manifestPath) {
        $manifest = Get-Content -Path $manifestPath -Raw | ConvertFrom-Json
        if ($manifest.package) {
            $OutputName = "$($manifest.package).ankiaddon"
        }
    }
    if (-not $OutputName) {
        $OutputName = "$PluginName.ankiaddon"
    }
}

if (-not $OutputName.EndsWith(".ankiaddon")) {
    $OutputName = "$OutputName.ankiaddon"
}

$output = Join-Path $source $OutputName
$stagingRoot = Join-Path $source ".ankiaddon-build"
$staging = Join-Path $stagingRoot $PluginName
$excludeNames = @(
    ".DS_Store",
    "__pycache__"
)

if (Test-Path $stagingRoot) {
    Remove-Item -Path $stagingRoot -Recurse -Force
}

if (Test-Path $output) {
    Remove-Item -Path $output -Force
}

New-Item -ItemType Directory -Path $staging | Out-Null

Get-ChildItem -Path $pluginDir -Force | Where-Object {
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
Remove-Item -Path $stagingRoot -Recurse -Force

Write-Host "Built package for '$PluginName': $output"
Write-Host "Upload this .ankiaddon file at https://ankiweb.net/shared/addons/"
