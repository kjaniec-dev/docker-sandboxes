#!/bin/sh
set -eu
root=$(CDPATH='' cd "$(dirname "$0")/.." && pwd)
export DOTNET_ROOT=/opt/sbx-dotnet/sdk
export LD_LIBRARY_PATH=/opt/sbx-dotnet/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
exec "$root/editor/godot" --headless "$@"
