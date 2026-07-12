# Image Crop

Anki add-on that adds a right-click context-menu action for images in editor webviews and lets you crop the selected image inside Anki.

## Features

- Adds `Crop image...` when right-clicking an image in Anki editor surfaces.
- Opens a simple rectangle crop dialog.
- Offers two save modes after selecting crop area:
  - `Save as New File` (recommended)
  - `Overwrite Original`

## Install (monorepo root)

macOS/Linux:

```sh
./install.sh image-crop
```

Windows PowerShell:

```powershell
.\install_to_anki.ps1 -PluginName image-crop
```

## Build

macOS/Linux:

```sh
./build.sh image-crop
```

Windows PowerShell:

```powershell
.\build_ankiaddon.ps1 -PluginName image-crop
```
