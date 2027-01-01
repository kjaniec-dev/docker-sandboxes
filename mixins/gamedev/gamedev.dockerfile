# syntax=docker/dockerfile:1
ARG TARGETARCH
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS base
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
COPY collect.sh /tmp/collect.sh
WORKDIR /opt/sbx-gamedev

# The upstream Linux release is x64 only. Keep its bundled Python and libraries.
FROM base AS blender-amd64
RUN apt-get update && apt-get install -y --no-install-recommends xz-utils libgl1 libx11-6 \
    libxrender1 libxfixes3 libxi6 libxkbcommon0 libsm6 libxext6 \
 && archive=release/Blender5.3/blender-5.3.1-linux-x64.tar.xz \
 && (curl -fsSL --retry 3 "https://download.blender.org/$archive" -o /tmp/blender.tar.xz \
     || curl -fsSL --retry 3 "https://mirror.dotsrc.org/blender/$archive" -o /tmp/blender.tar.xz) \
 && echo '32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe  /tmp/blender.tar.xz' | sha256sum -c - \
 && mkdir blender && tar -xJf /tmp/blender.tar.xz --strip-components=1 -C blender \
 && sh /tmp/collect.sh blender/deps blender/blender \
 && rm -f blender/deps/libc.so.* blender/deps/libm.so.* blender/deps/libpthread.so.* \
    blender/deps/libdl.so.* blender/deps/librt.so.* blender/deps/libutil.so.* \
 && rm /tmp/blender.tar.xz

# Native ARM64 only: signed snapshot in a disposable build stage. Never install
# Sid packages or replace the agent's loader, Python or system libraries in-place.
# Preserve Debian's lib/python3/dist-packages layout: Python only includes
# lib/python3.14/site-packages automatically for a virtual environment.
FROM base AS blender-arm64
RUN set -eu; \
    snapshot=https://snapshot.debian.org/archive/debian/20261229T000000Z; \
    echo "deb [check-valid-until=no] $snapshot sid main" > /tmp/arm.list; \
    apt_arm() { apt-get -o Dir::Etc::sourcelist=/tmp/arm.list -o Dir::Etc::sourceparts=- -o Acquire::Retries=3 "$@"; }; \
    apt_arm update; \
    cd /tmp; apt_arm download blender=5.3.1+dfsg-1 blender-data=5.3.1+dfsg-1; \
    echo "3782b9ea9d77ffb7101e1e517a10c0bbd226bb0ab5511c3dd94c2bb2331edb45  $(echo blender_*arm64.deb)" | sha256sum -c -; \
    echo "9bf66f1d11b0779aac7248602fe34600e92364cd2026e978bd09421babf15781  $(echo blender-data_*all.deb)" | sha256sum -c -; \
    DEBIAN_FRONTEND=noninteractive apt_arm install -y --no-install-recommends ./blender_*arm64.deb ./blender-data_*all.deb; \
    cd /opt/sbx-gamedev; \
    mkdir -p blender/python/lib/python3; cp /usr/bin/blender blender/; \
    cp -a /usr/share/blender blender/resources; \
    cp -a /usr/lib/aarch64-linux-gnu/blender/. blender/resources/; \
    cp -a /usr/lib/python3.14 blender/python/lib/; \
    cp -a /usr/lib/python3/dist-packages blender/python/lib/python3/; \
    sh /tmp/collect.sh blender/deps /usr/bin/blender /usr/lib/python3.14/lib-dynload/*.so \
        /usr/lib/python3/dist-packages/numpy/_core/*.so; \
    cp -L /lib/ld-linux-aarch64.so.1 blender/loader

FROM blender-${TARGETARCH} AS blender
FROM base AS tools
RUN apt-get update && apt-get install -y --no-install-recommends imagemagick ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p bin media validator \
 && cp -L /usr/bin/ffmpeg /usr/bin/ffprobe /usr/bin/magick media/ \
 && cp -a /usr/lib/*/ImageMagick-*/modules-Q16/coders media/coders \
 && cp -a /etc/ImageMagick-7 media/config \
 && cp /usr/share/ImageMagick-7/*.xml media/config/ \
 && cp -L /usr/lib/*-linux-gnu/ld-linux-*.so.* media/loader \
 && sh /tmp/collect.sh media/lib media/ffmpeg media/ffprobe media/magick media/coders/*.so \
 && curl -fsSL --retry 3 https://registry.npmjs.org/gltf-validator/-/gltf-validator-2.0.0-dev.3.10.tgz -o /tmp/validator.tgz \
 && echo 'a1d278934b519065e20c69fbf320c183e7c16c022f0675f187747002d6b47a64b11adc9a80513c078c442c1d6861edd2e510fc0a2dee640b1969ab1c1f62c011  /tmp/validator.tgz' | sha512sum -c - \
 && tar -xzf /tmp/validator.tgz --strip-components=1 -C validator
COPY --from=blender /opt/sbx-gamedev/blender ./blender
COPY run.sh asset-check bin/
COPY inspect-model.py validate.cjs smoke.sh ./
RUN chmod 755 bin/* && for tool in blender magick ffmpeg ffprobe; do ln -s run.sh "bin/$tool"; done \
 && bin/blender -b --factory-startup --version | grep -F 'Blender 5.3.1' \
 && bin/magick -version && bin/ffprobe -version && bin/ffmpeg -version

FROM scratch
ENV PATH=/opt/sbx-gamedev/bin
COPY --from=tools /opt/sbx-gamedev /opt/sbx-gamedev
