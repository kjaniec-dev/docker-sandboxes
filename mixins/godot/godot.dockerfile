# syntax=docker/dockerfile:1
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS editor
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/sbx-godot
COPY godot.sh bin/godot
COPY smoke.sh .
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) arch=x86_64; sha=f470bda737ca82c46049b8a94886f56242652b3d65e3dae40606a34a53d60324 ;; \
      arm64) arch=arm64; sha=6946f7e3d97385fac411b004b49c677f6b4ac3b8de569cb3f4cd597753dd277e ;; \
      *) exit 1 ;; \
    esac; \
    archive=Godot_v4.8-stable_mono_linux_$arch; \
    curl -fsSL --retry 3 "https://github.com/godotengine/godot/releases/download/4.8-stable/$archive.zip" -o /tmp/editor.zip; \
    echo "$sha  /tmp/editor.zip" | sha256sum -c -; \
    unzip -q /tmp/editor.zip; mv "$archive" editor; rm /tmp/editor.zip; \
    mv "editor/Godot_v4.8-stable_mono_linux.$arch" editor/godot; \
    chmod 755 bin/godot editor/godot; \
    test -f editor/GodotSharp/Tools/nupkgs/Godot.NET.Sdk.4.8.0.nupkg; \
    test "$(editor/godot --headless --version)" = 4.8.stable.mono.official.6b1d9928d
FROM scratch
ENV PATH=/opt/sbx-godot/bin
COPY --from=editor /opt/sbx-godot /opt/sbx-godot
