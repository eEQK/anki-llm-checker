#!/bin/sh

set -eu

SOURCE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PLUGIN_NAME="${1:-anki-llm-checker}"
PLUGIN_DIR="$SOURCE_DIR/$PLUGIN_NAME"

if [ ! -d "$PLUGIN_DIR" ]; then
  echo "Plugin directory not found: $PLUGIN_DIR" >&2
  echo "Usage: $0 [plugin-dir] [anki-addon-folder-name]" >&2
  exit 1
fi

ANKI_ADDONS_ROOT="$HOME/Library/Application Support/Anki2/addons21"
if [ "${2:-}" != "" ]; then
  ADDON_FOLDER_NAME="$2"
else
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
  elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN="python"
  else
    echo "Python is required to resolve package metadata." >&2
    exit 1
  fi

  ADDON_FOLDER_NAME="$("$PYTHON_BIN" - "$PLUGIN_DIR" <<'PY'
import json
import sys
from pathlib import Path

plugin_dir = Path(sys.argv[1])
addon_name = plugin_dir.name
manifest_path = plugin_dir / "manifest.json"
if manifest_path.exists():
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    package = manifest.get("package")
    if isinstance(package, str) and package.strip():
        addon_name = package.strip()
print(addon_name)
PY
)"
fi

TARGET_DIR="$ANKI_ADDONS_ROOT/$ADDON_FOLDER_NAME"

if [ ! -d "$ANKI_ADDONS_ROOT" ]; then
  echo "Could not find Anki add-ons folder at $ANKI_ADDONS_ROOT. Open Anki once and verify it is installed." >&2
  exit 1
fi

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

echo "Installed plugin '$PLUGIN_NAME' to: $TARGET_DIR"
echo "Restart Anki to load the add-on."
