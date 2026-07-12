#!/bin/sh

set -eu

SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PLUGIN_NAME="${1:-anki-llm-checker}"
PLUGIN_DIR="$SOURCE_DIR/$PLUGIN_NAME"

if [ ! -d "$PLUGIN_DIR" ]; then
  echo "Plugin directory not found: $PLUGIN_DIR" >&2
  echo "Usage: $0 [plugin-dir] [output-name.ankiaddon]" >&2
  exit 1
fi

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "Python is required to resolve output package metadata." >&2
  exit 1
fi

if [ "${2:-}" != "" ]; then
  OUTPUT_NAME="$2"
else
  OUTPUT_NAME="$("$PYTHON_BIN" - "$PLUGIN_DIR" <<'PY'
import json
import sys
from pathlib import Path

plugin_dir = Path(sys.argv[1])
output_stem = plugin_dir.name
manifest_path = plugin_dir / "manifest.json"
if manifest_path.exists():
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    package = manifest.get("package")
    if isinstance(package, str) and package.strip():
        output_stem = package.strip()
print(f"{output_stem}.ankiaddon")
PY
)"
fi

case "$OUTPUT_NAME" in
  *.ankiaddon) ;;
  *) OUTPUT_NAME="${OUTPUT_NAME}.ankiaddon" ;;
esac

STAGING_ROOT="$SOURCE_DIR/.ankiaddon-build"
STAGING_DIR="$STAGING_ROOT/$PLUGIN_NAME"
OUTPUT_PATH="$SOURCE_DIR/$OUTPUT_NAME"
ZIP_PATH="${OUTPUT_PATH%.ankiaddon}.zip"

rm -rf "$STAGING_ROOT"
rm -f "$OUTPUT_PATH" "$ZIP_PATH"
mkdir -p "$STAGING_DIR"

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
  cp -R "$item" "$STAGING_DIR/$name"
done

(cd "$STAGING_DIR" && zip -qr "$ZIP_PATH" .)
mv "$ZIP_PATH" "$OUTPUT_PATH"
rm -rf "$STAGING_ROOT"

echo "Built package for '$PLUGIN_NAME': $OUTPUT_PATH"
echo "Upload this .ankiaddon file at https://ankiweb.net/shared/addons/"
