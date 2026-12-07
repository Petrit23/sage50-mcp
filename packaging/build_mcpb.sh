#!/usr/bin/env bash
# Builds dist/sage50-mcp-<version>-windows-x64.mcpb: the server plus a portable 64-bit Windows Python
# with every dependency, so nothing needs installing on the PC. Runs on Linux or macOS (CI uses Ubuntu).
# 64-bit only: the MCP SDK's dependencies no longer ship 32-bit Windows builds, and Sage installs a
# 64-bit ODBC data source alongside the 32-bit one.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYVER="${PYVER:-3.13.17}"
PYTAG="cp313"
WORK="${WORK:-$(mktemp -d)}"
mkdir -p "$WORK"
PY="${PYTHON:-python3}"
VERSION="$(python3 -c "import tomllib;print(tomllib.load(open('$ROOT/pyproject.toml','rb'))['project']['version'])")"

zip="$WORK/python-$PYVER-embed-amd64.zip"
[ -f "$zip" ] || curl -sfL -o "$zip" "https://www.python.org/ftp/python/$PYVER/python-$PYVER-embed-amd64.zip"

b="$WORK/bundle"
rm -rf "$b" && mkdir -p "$b/python"
unzip -q "$zip" -d "$b/python"
# Turn on site-packages (and .pth files, which pywin32 needs) in the embedded Python.
printf 'python313.zip\n.\nLib\\site-packages\nimport site\n' > "$b/python/python313._pth"

rm -rf "$WORK/dist" "$WORK/wheels"
"$PY" -m pip wheel --quiet --no-deps -w "$WORK/dist" "$ROOT"
"$PY" -m pip download --quiet --only-binary=:all: --platform win_amd64 --python-version 3.13 \
  --implementation cp --abi "$PYTAG" -d "$WORK/wheels" "$WORK"/dist/sage50_mcp-*.whl "pyodbc>=5.1" "pywin32>=311"
# pip evaluates environment markers for this machine, not --platform, so Windows-only requirements
# are listed explicitly above; check none are still missing.
"$PY" "$ROOT/packaging/check_wheels.py" "$WORK/wheels"
sp="$b/python/Lib/site-packages"
mkdir -p "$sp"
for w in "$WORK"/wheels/*.whl "$WORK"/dist/*.whl; do unzip -q -o "$w" -d "$sp"; done
# A wheel's <name>.data/platlib and purelib belong in site-packages itself (pyodbc ships its
# delvewheel-bundled msvcp140-<hash>.dll there); the rest (scripts, headers) isn't needed.
for d in "$sp"/*.data; do
  [ -d "$d" ] || continue
  for sub in platlib purelib; do
    [ -d "$d/$sub" ] && cp -r "$d/$sub/." "$sp/"
  done
  rm -rf "$d"
done
ls "$sp"/msvcp140-*.dll >/dev/null  # fail the build if pyodbc's bundled C++ runtime went missing

python3 - "$ROOT/packaging/manifest.json" "$b/manifest.json" "$VERSION" <<'PY'
import json, sys
m = json.load(open(sys.argv[1])); m["version"] = sys.argv[3]
json.dump(m, open(sys.argv[2], "w"), indent=2)
PY
cp "$ROOT/LICENSE.md" "$b/LICENSE.md"
mkdir -p "$ROOT/dist"
out="$ROOT/dist/sage50-mcp-$VERSION-windows-x64.mcpb"
npx -y @anthropic-ai/mcpb@2.1.2 pack "$b" "$out"
echo "built $out"
