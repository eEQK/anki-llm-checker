#!/bin/sh
set -eu

SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PLUGIN_NAME="${1}"
PLUGIN_DIR="$SOURCE_DIR/$PLUGIN_NAME"

if [ ! -d "$PLUGIN_DIR" ]; then
  echo "Plugin directory not found: $PLUGIN_DIR" >&2
  echo "Usage: $0 [plugin-dir]" >&2
  exit 1
fi

BUILD_DIR="build/$PLUGIN_NAME"
OUTPUT_PATH="./${PLUGIN_NAME}.ankiaddon"

rm -rf "$BUILD_DIR" 
mkdir -p "$BUILD_DIR"
rm -f "$OUTPUT_PATH"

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
  cp -R "$item" "$BUILD_DIR/$name"
done

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
(cd "$BUILD_DIR" && zip -r "$ROOT_DIR/$OUTPUT_PATH" .)

echo "Built package for '$PLUGIN_NAME': $OUTPUT_PATH"
echo "Upload this .ankiaddon file at https://ankiweb.net/shared/addons/"
