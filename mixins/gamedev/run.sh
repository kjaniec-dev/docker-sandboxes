#!/bin/sh
set -eu
root=$(CDPATH='' cd "$(dirname "$0")/.." && pwd)
tool=${0##*/}
case "$tool" in
    blender)
        b="$root/blender"
        if [ -f "$b/loader" ]; then
            export BLENDER_SYSTEM_RESOURCES="$b/resources" BLENDER_SYSTEM_PYTHON="$b/python"
            exec "$b/loader" --library-path "$b/deps" "$b/blender" "$@"
        fi
        export LD_LIBRARY_PATH="$b/lib:$b/deps"
        exec "$b/blender" "$@" ;;
    magick)
        export MAGICK_CODER_MODULE_PATH="$root/media/coders" MAGICK_CONFIGURE_PATH="$root/media/config" ;;
    ffmpeg|ffprobe) ;;
    *) exit 2 ;;
esac
exec "$root/media/loader" --library-path "$root/media/lib" "$root/media/$tool" "$@"
