#!/bin/sh
set -eu
export DOTNET_ROOT=/opt/sbx-dotnet/sdk
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export LD_LIBRARY_PATH=/opt/sbx-dotnet/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
exec "$DOTNET_ROOT/dotnet" "$@"
