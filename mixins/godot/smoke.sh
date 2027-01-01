#!/bin/sh
# No network, project files or edits to the user's NuGet configuration.
set -eu
root=$(CDPATH='' cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
export HOME="$tmp" DOTNET_CLI_HOME="$tmp" NUGET_PACKAGES="$tmp/packages"
export XDG_RUNTIME_DIR="$tmp" XDG_DATA_HOME="$tmp/data" XDG_CACHE_HOME="$tmp/cache" XDG_CONFIG_HOME="$tmp/config"
test "$(dotnet --version)" = 10.0.405
test "$(godot --version)" = 4.8.stable.mono.official.6b1d9928d
cat >NuGet.Config <<EOF_CONFIG
<configuration><packageSources><clear/>
<add key="Godot" value="$root/editor/GodotSharp/Tools/nupkgs"/>
</packageSources></configuration>
EOF_CONFIG
cat >Probe.csproj <<'EOF_CSPROJ'
<Project Sdk="Godot.NET.Sdk/4.8.0">
  <PropertyGroup><TargetFramework>net10.0</TargetFramework></PropertyGroup>
</Project>
EOF_CSPROJ
cat >project.godot <<'EOF_PROJECT'
config_version=5
[application]
config/name="Probe"
run/main_scene="res://Probe.tscn"
[dotnet]
project/assembly_name="Probe"
EOF_PROJECT
cat >Probe.tscn <<'EOF_SCENE'
[gd_scene load_steps=2 format=3]
[ext_resource type="Script" path="res://Probe.cs" id="1"]
[node name="Probe" type="Node"]
script = ExtResource("1")
EOF_SCENE
cat >Probe.cs <<'EOF_CS'
using Godot;
public partial class Probe : Node {
    public override void _Ready() {
        GD.Print("SBX_CSHARP_OK");
        GetTree().Quit();
    }
}
EOF_CS
dotnet build --disable-build-servers -p:NuGetAudit=false
godot --path . --import
godot --path . --quit-after 10 >log
cat log
grep -qx 'SBX_CSHARP_OK' log
