param(
    [string]$PluginName = "anki-llm-checker",
    [string]$AddonFolderName
)

$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$pluginDir = Join-Path $source $PluginName
if (-not (Test-Path $pluginDir -PathType Container)) {
    Write-Error "Plugin directory not found: $pluginDir"
    Write-Host "Usage: .\install_to_anki.ps1 [-PluginName <plugin-dir>] [-AddonFolderName <anki-addon-folder-name>]"
    exit 1
}

if (-not $AddonFolderName) {
    $manifestPath = Join-Path $pluginDir "manifest.json"
    if (Test-Path $manifestPath) {
        $manifest = Get-Content -Path $manifestPath -Raw | ConvertFrom-Json
        if ($manifest.package) {
            $AddonFolderName = [string]$manifest.package
        }
    }
    if (-not $AddonFolderName) {
        $AddonFolderName = $PluginName
    }
}

$ankiAddonsRoot = Join-Path $env:APPDATA "Anki2\addons21"
$target = Join-Path $ankiAddonsRoot $AddonFolderName

if (-not (Test-Path $ankiAddonsRoot)) {
    Write-Error "Could not find Anki add-ons folder at $ankiAddonsRoot. Open Anki once and verify it is installed."
    exit 1
}

if (-not (Test-Path $target)) {
    New-Item -ItemType Directory -Path $target | Out-Null
}

Get-ChildItem -Path $pluginDir -Force | Where-Object {
    $_.Name -notin @(
        ".DS_Store",
        "__pycache__"
    ) -and
    $_.Name -notlike "*.ankiaddon" -and
    $_.Name -notlike "*.zip"
} | ForEach-Object {
    $destination = Join-Path $target $_.Name
    if (Test-Path $destination) {
        Remove-Item -Path $destination -Recurse -Force
    }
    if ($_.PSIsContainer) {
        Copy-Item -Path $_.FullName -Destination $destination -Recurse -Force
    } else {
        Copy-Item -Path $_.FullName -Destination $destination -Force
    }
}

$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCommand) {
    $pythonExe = $pythonCommand.Source
    $pythonArgs = @()
} else {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $pyLauncher) {
        Write-Error "Python is required to bootstrap meta.json."
        exit 1
    }
    $pythonExe = $pyLauncher.Source
    $pythonArgs = @("-3")
}

$metaBootstrap = @'
import json
import sys
import time
from pathlib import Path

target = Path(sys.argv[1])
meta_path = target / "meta.json"
if not meta_path.exists():
    manifest = {}
    config = {}
    try:
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    except Exception:
        manifest = {}
    try:
        config = json.loads((target / "config.json").read_text(encoding="utf-8"))
    except Exception:
        config = {}

    payload = {
        "name": str(manifest.get("name") or target.name),
        "mod": int(time.time()),
        "branch_index": int(manifest.get("branch_index", 1) or 1),
        "disabled": bool(manifest.get("disabled", False)),
    }
    conflicts = manifest.get("conflicts")
    if isinstance(conflicts, list):
        payload["conflicts"] = conflicts
    if isinstance(config, dict) and config:
        payload["config"] = config

    meta_path.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")
'@

$metaBootstrap | & $pythonExe @pythonArgs - $target

if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to create meta.json in the installed add-on folder."
    exit 1
}

Write-Host "Installed plugin '$PluginName' to: $target"
Write-Host "Restart Anki to load the add-on."
