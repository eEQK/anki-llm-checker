# Anki Plugins Monorepo

This repository now supports multiple Anki add-ons in separate plugin folders.

## Current plugins

- `anki-llm-checker` - verify your free-text answers
- `image-crop` - crop images directly within Anki (in IO editor)
  - 🚧 🚧 🚧 **WIP**: not working at the moment!

## Build and/or install

```sh
./build.sh <plugin name>
./install.sh <plugin name>
```

e.g.

```sh
./build.sh image-crop
```