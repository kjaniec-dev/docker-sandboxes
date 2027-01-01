#!/bin/sh
# Exercise the packaged tools without a display, network or host Blender.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
export HOME="$tmp" XDG_RUNTIME_DIR="$tmp" XDG_CACHE_HOME="$tmp/cache" XDG_CONFIG_HOME="$tmp/config"
cat >cube.py <<'PY'
import bpy
assert bpy.app.version == (5, 3, 1)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2)
bpy.ops.export_scene.gltf(filepath="cube.glb", export_format="GLB")
bpy.ops.export_scene.fbx(filepath="cube.fbx")
PY
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P cube.py
for file in cube.glb cube.fbx; do
    test -s "$file"
    asset-check "$file" --max-triangles 12 --max-size 2.01 >report
    grep -F 'triangles=12' report
    if asset-check "$file" --max-triangles 11 >report 2>&1; then exit 1; fi
    grep -qF 'triangle budget exceeded' report
done
if asset-check cube.glb --max-size 1 >report 2>&1; then exit 1; fi
grep -qF 'size budget exceeded' report
printf 'broken' >broken.glb
if asset-check broken.glb >report 2>&1; then exit 1; fi
magick -size 4x4 xc:red test.png
test "$(magick identify -format '%wx%h' test.png)" = 4x4
ffmpeg -v error -f lavfi -i anullsrc=r=48000:cl=mono -t 0.1 test.wav
test "$(ffprobe -v error -select_streams a:0 -show_entries stream=sample_rate -of csv=p=0 test.wav)" = 48000
