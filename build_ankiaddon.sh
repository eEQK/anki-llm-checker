#!/bin/sh

set -eu

OUTPUT_NAME="${1:-anki_llm_checker.ankiaddon}"
SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
STAGING_DIR="$SOURCE_DIR/.ankiaddon-build"
OUTPUT_PATH="$SOURCE_DIR/$OUTPUT_NAME"
ZIP_PATH="${OUTPUT_PATH%.ankiaddon}.zip"

rm -rf "$STAGING_DIR"
rm -f "$OUTPUT_PATH" "$ZIP_PATH"
mkdir -p "$STAGING_DIR"

for item in "$SOURCE_DIR"/* "$SOURCE_DIR"/.[!.]* "$SOURCE_DIR"/..?*; do
  [ -e "$item" ] || continue
  name="$(basename "$item")"
  [ "$name" = "." ] && continue
  [ "$name" = ".." ] && continue
  case "$name" in
    .ankiaddon-build|.git|.github|.gitignore|.DS_Store|__pycache__|install_to_anki.sh|install_to_anki.ps1|build_ankiaddon.sh|build_ankiaddon.ps1|*.ankiaddon|*.zip)
      continue
      ;;
  esac
  cp -R "$item" "$STAGING_DIR/$name"
done

(cd "$STAGING_DIR" && zip -qr "$ZIP_PATH" .)
mv "$ZIP_PATH" "$OUTPUT_PATH"
rm -rf "$STAGING_DIR"

echo "Built package: $OUTPUT_PATH"
echo "Upload this .ankiaddon file at https://ankiweb.net/shared/addons/"
