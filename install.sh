#!/bin/sh

set -eu

SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PLUGIN_NAME="${1}"
ACTION="${2:-copy}"

PLUGIN_DIR="$SOURCE_DIR/$PLUGIN_NAME"

if [ ! -d "$PLUGIN_DIR" ]; then
  echo "Plugin directory not found: $PLUGIN_DIR" >&2
  echo "Usage: $0 [plugin-dir] [copy|link]" >&2
  exit 1
fi

ANKI_ADDONS_ROOT="$HOME/Library/Application Support/Anki2/addons21"
TARGET_DIR="$ANKI_ADDONS_ROOT/$PLUGIN_NAME"

if [ ! -d "$ANKI_ADDONS_ROOT" ]; then
  echo "Could not find Anki add-ons folder at $ANKI_ADDONS_ROOT. Open Anki once and verify it is installed." >&2
  exit 1
fi

case "$ACTION" in
  copy)
    mkdir -p "$TARGET_DIR"
    for item in "$PLUGIN_DIR"/* "$PLUGIN_DIR"/.[!.]* "$PLUGIN_DIR"/..?*; do
       [ -e "$item" ] || continue
      name="$(basename "$item")"
       [ "$name" = "." ] && continue
       [ "$name" = ".." ] && continue
      case "$name" in
         .DS_Store|__pycache__|*.ankiaddon|*.zip)
          continue
           ;;
      esac
      rm -rf "$TARGET_DIR/$name"
      cp -R "$item" "$TARGET_DIR/$name"
    done
    echo "Installed plugin '$PLUGIN_NAME' to: $TARGET_DIR"
      ;;
  link)
    rm -rf "$TARGET_DIR"
    ln -s "$PLUGIN_DIR" "$TARGET_DIR"
    echo "Linked plugin '$PLUGIN_NAME' to: $TARGET_DIR -> $PLUGIN_DIR"
      ;;
  *)
    echo "Unknown action: $ACTION. Use 'copy' or 'link'." >&2
    exit 1
      ;;
esac

echo "Restart Anki to load the add-on."
