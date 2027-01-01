#!/bin/sh
# Build-time only, on distribution binaries and checksum-verified releases.
set -eu
dest=$1
shift
mkdir -p "$dest"
ldd "$@" > /tmp/gamedev-ldd
if grep 'not found' /tmp/gamedev-ldd; then exit 1; fi
# Keep upstream's relative libraries in place. Copy resolved system libraries
# under their SONAME, including alternatives (e.g. BLAS) and symlink targets.
awk '$2 == "=>" && $3 ~ /^\/(usr\/)?lib/ {print $1, $3}' /tmp/gamedev-ldd | sort -u > /tmp/gamedev-libs
while read -r name path; do
    cp -L "$path" "$dest/$name"
done < /tmp/gamedev-libs
