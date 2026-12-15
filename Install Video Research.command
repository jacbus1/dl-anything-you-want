#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
base="${FRAMEPOCKET_HOME:-$HOME/Applications/Framepocket}"
output="${FRAMEPOCKET_OUTPUT:-$HOME/Movies/Video Research}"
notes="${FRAMEPOCKET_NOTES:-}"
for tool in uv node ffmpeg ffprobe swiftc codesign; do
  if ! command -v "$tool" >/dev/null; then
    echo "Missing $tool. See docs/en/video-research.md for setup."
    exit 1
  fi
done
node -e 'if(+process.versions.node.split(".")[0]<22) process.exit(1)'
mkdir -p "$base" "$output"
if [[ -n "$notes" ]]; then mkdir -p "$notes"; fi
base="$(cd "$base" && pwd -P)"
app="$base/Video Research.app"
if [[ -e "$app" ]] && [[ "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist" 2>/dev/null || true)" != "io.github.jacbus1.framepocket" ]]; then
  echo "An unrelated app is already installed at $app"; exit 1
fi
envdir="$base/.framepocket-runtime"
if [[ ! -x "$envdir/bin/python" ]]; then uv venv --python 3.12 "$envdir"; fi
py="$envdir/bin/python"
uv pip install --python "$py" --link-mode copy -r macos/requirements.txt
stage=$(mktemp -d "$base/.fp-build.XXXXXX")
trap 'rm -rf "$stage"' EXIT
bundle="$stage/Video Research.app/Contents"
res="$bundle/Resources"
mkdir -p "$bundle/MacOS" "$res/scripts" "$res/lib"
swiftc -parse-as-library -target "$(uname -m)-apple-macos14.0" macos/Research.swift -o "$bundle/MacOS/Framepocket"
cp scripts/research.py scripts/research-source.mjs "$res/scripts/"
cp lib/core.mjs lib/network.mjs lib/providers.mjs "$res/lib/"
cp LICENSE "$res/"
"$py" -I - "$bundle" "$py" "$output" "$notes" "$(dirname "$(command -v node)")" "$(dirname "$(command -v ffmpeg)")" "$(dirname "$(command -v ffprobe)")" <<'PY'
import json, sys, plistlib
from pathlib import Path
bundle,python,out,notes,*tools=sys.argv[1:]
settings={"python":python,"output":str(Path(out).resolve()),"notes":str(Path(notes).resolve()) if notes else None,
          "path":":".join(dict.fromkeys(tools+['/usr/bin','/bin','/usr/sbin','/sbin']))}
(Path(bundle)/'Resources/settings.json').write_text(json.dumps(settings))
(Path(bundle)/'Info.plist').write_bytes(plistlib.dumps(dict(CFBundleExecutable='Framepocket',
    CFBundleName='Video Research', CFBundleDisplayName='Video Research',
    CFBundleIdentifier='io.github.jacbus1.framepocket',CFBundlePackageType='APPL',
    CFBundleShortVersionString='1.0',CFBundleVersion='1',LSMinimumSystemVersion='14.0',
    NSHighResolutionCapable=True,NSPrincipalClass='NSApplication')))
PY
codesign --force --sign - "$stage/Video Research.app"
codesign --verify --strict "$stage/Video Research.app"
if [[ -e "$app" ]]; then mv "$app" "$stage/previous.app"; fi
if ! mv "$stage/Video Research.app" "$app"; then
  if [[ -e "$stage/previous.app" ]]; then mv "$stage/previous.app" "$app"; fi
  exit 1
fi
echo "Installed $app"
if [[ "${1:-}" != "--no-open" ]]; then open "$app"; fi
