# Anki Plugins Monorepo

This repository now supports multiple Anki add-ons in separate plugin folders.

## Current plugins

- `anki-llm-checker`
- `image-crop`

## Build a plugin package

macOS/Linux:

```sh
./build.sh image-crop
# or
./build_ankiaddon.sh image-crop
```

Windows PowerShell:

```powershell
.\build_ankiaddon.ps1 -PluginName image-crop
```

Optional second arg/param lets you override output filename.

## Install plugin to local Anki

macOS/Linux:

```sh
./install.sh image-crop
# or
./install_to_anki.sh image-crop
```

Windows PowerShell:

```powershell
.\install_to_anki.ps1 -PluginName image-crop
```

Optional second arg/param lets you override target add-on folder name in `addons21`.
