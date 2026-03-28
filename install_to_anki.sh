#!/bin/sh

set -eu

ADDON_FOLDER_NAME="${1:-anki_llm_checker}"
SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ANKI_ADDONS_ROOT="$HOME/Library/Application Support/Anki2/addons21"
TARGET_DIR="$ANKI_ADDONS_ROOT/$ADDON_FOLDER_NAME"

if [ ! -d "$ANKI_ADDONS_ROOT" ]; then
  echo "Could not find Anki add-ons folder at $ANKI_ADDONS_ROOT. Open Anki once and verify it is installed." >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"

for item in "$SOURCE_DIR"/* "$SOURCE_DIR"/.[!.]* "$SOURCE_DIR"/..?*; do
  [ -e "$item" ] || continue
  name="$(basename "$item")"
  [ "$name" = "." ] && continue
  [ "$name" = ".." ] && continue
  case "$name" in
    .git|.github|.gitignore|.DS_Store|__pycache__|install_to_anki.sh|install_to_anki.ps1|build_ankiaddon.sh|build_ankiaddon.ps1|*.ankiaddon|*.zip)
      continue
      ;;
  esac

  destination="$TARGET_DIR/$name"
  rm -rf "$destination"
  cp -R "$item" "$destination"
done

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="python"
else
  echo "Python is required to bootstrap meta.json." >&2
  exit 1
fi

"$PYTHON_BIN" - "$TARGET_DIR" <<'PY'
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
PY

echo "Installed add-on to: $TARGET_DIR"
echo "Restart Anki to load the add-on."
