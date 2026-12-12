# syntax=docker/dockerfile:1
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS sdk
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl libgcc-s1 libgssapi-krb5-2 libicu76 libssl3t64 libstdc++6 zlib1g \
 && rm -rf /var/lib/apt/lists/*
RUN set -eu; \
    case "$TARGETARCH" in \
      arm64) arch=arm64; triplet=aarch64-linux-gnu; sha=3b0d8c79e3d1344218bc998a5e6bef2024a6d033826d246911a23d810097af69 ;; \
      amd64) arch=x64; triplet=x86_64-linux-gnu; sha=503f51433c556f1e9c7dacfd2f30d0c77fa4a4d0d9fb0d80859255a15f7fd56f ;; \
      *) exit 1 ;; \
    esac; \
    mkdir -p /opt/sbx-dotnet/sdk /opt/sbx-dotnet/lib /opt/sbx-dotnet/bin; \
    curl -fsSL "https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.405/dotnet-sdk-10.0.405-linux-$arch.tar.gz" -o /tmp/sdk.tar.gz; \
    printf "%s  %s\n" "$sha" /tmp/sdk.tar.gz | sha256sum -c -; \
    tar -xzf /tmp/sdk.tar.gz -C /opt/sbx-dotnet/sdk; \
    rm /tmp/sdk.tar.gz; \
    for pkg in libgcc-s1 libgssapi-krb5-2 libkrb5-3 libkrb5support0 libk5crypto3 libcom-err2 libkeyutils1 libicu76 libssl3t64 libstdc++6 zlib1g; do \
      dpkg -L "$pkg" | while IFS= read -r path; do \
        case "$path" in */"$triplet"/lib*.so*) if [ -f "$path" ]; then cp -L "$path" /opt/sbx-dotnet/lib/; fi ;; esac; \
      done; \
    done
COPY dotnet.sh /opt/sbx-dotnet/bin/dotnet
RUN chmod 0755 /opt/sbx-dotnet/bin/dotnet \
 && test "$(/opt/sbx-dotnet/bin/dotnet --version)" = 10.0.405 \
 && /opt/sbx-dotnet/bin/dotnet new console --framework net10.0 --no-restore -o /tmp/dotnet-build-check \
 && /opt/sbx-dotnet/bin/dotnet build /tmp/dotnet-build-check --nologo \
 && rm -rf /tmp/dotnet-build-check \
 && chmod -R a+rX /opt/sbx-dotnet
FROM scratch
ENV PATH=/opt/sbx-dotnet/bin \
    DOTNET_ROOT=/opt/sbx-dotnet/sdk \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1
COPY --from=sdk /opt/sbx-dotnet /opt/sbx-dotnet
