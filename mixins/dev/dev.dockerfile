# syntax=docker/dockerfile:1
# Build dependencies only; each workload retains its own Node and Go runtimes.
FROM node:26.15.0-trixie-slim@sha256:d1bc497dd8ceb2b022365a924f667bca16d1cfe64079911ede70f426a8346818 AS node
FROM golang:1.27.5-trixie@sha256:0927a69e8e51ee2a7c8a9eebd81faf0dc9b363f3192a7e84f8c9b41635565f3c AS go
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS tools
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl xz-utils unzip git python3 build-essential libatomic1 \
    fd-find fzf just shellcheck shfmt postgresql-client sqlite3 redis-tools tree \
    wget openssh-client git-lfs zip gh jq \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 \
    libasound2t64 libpango-1.0-0 libcairo2 fonts-liberation \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
COPY --from=go /usr/local/go /usr/local/go
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && test "$(node --version)" = v26.15.0 \
 && npm --version \
 && test "$(/usr/local/go/bin/go version | cut -d ' ' -f 3)" = go1.27.5
ENV PATH=/usr/local/go/bin:$PATH \
    JAVA_HOME=/opt/sbx-dev/java \
    JAVA25_HOME=/opt/sbx-dev/java \
    JAVA27_HOME=/opt/sbx-dev/java27 \
    NPM_CONFIG_PREFIX=/opt/sbx-dev/npm \
    PLAYWRIGHT_BROWSERS_PATH=/opt/sbx-dev/browsers \
    UV_PYTHON_INSTALL_DIR=/opt/sbx-dev/python
RUN mkdir -p /opt/sbx-dev/bin /opt/sbx-dev/java /opt/sbx-dev/java27 /opt/sbx-dev/python315 /opt/sbx-dev/maven \
 && case "$TARGETARCH" in \
      arm64) java_arch=aarch64; uv_arch=aarch64; \
        java_sha=c37879e0d08eeb1baa69fcbb7758cd455b7b1c0ceab1e2a136ccb1713c530984; \
        java27_sha=fc6986815165fc9506eb6a01ace00942f5c91c993102355ab01cea3e2de9736d; \
        python315_sha=786cb313810cb278545221609c69a71f199291d39e3ffa34101d6d739fb9ac31; \
        yq_sha=89f69310b61b68d1245065a1241d1fc843f7a36cd6103ffd77ad987613bd1b67; \
        uv_sha=9c7ffc5ef480251577f6388ef1c09b5d717a61df5b23bdbd03ebf63ee9102767 ;; \
      amd64) java_arch=x64; uv_arch=x86_64; \
        java_sha=760f91b22c3efc9bd1b64ff950598231be82928cc807e30691a0e7a2995a62c0; \
        java27_sha=005e57ee860978acfeeff1be2b30f770664fe2b941e9b803c61c76992086d107; \
        python315_sha=26f40486b03841eb86fe056e5e8d264b6f54d9ce7f6159dd50f81e37b5a7684d; \
        yq_sha=129534601871538efe0ba4c5e62a34fb1d5f469bcb975c4fddeb467d82974973; \
        uv_sha=0bfe1e1319fcf977189b2cae1e39de6525f9412714a580b5c6d209d03e7dceab ;; \
      *) exit 1 ;; \
    esac \
 && curl -fsSL "https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%2B2/OpenJDK25U-jdk_${java_arch}_linux_hotspot_25.0.5.1_2.tar.gz" -o /tmp/jdk.tar.gz \
 && printf "%s  %s\n" "$java_sha" /tmp/jdk.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/jdk.tar.gz -C /opt/sbx-dev/java --strip-components=1 \
 && rm /tmp/jdk.tar.gz \
 && curl -fsSL "https://github.com/adoptium/temurin27-binaries/releases/download/jdk-27.0.1.1%2B4/OpenJDK27U-jdk_${java_arch}_linux_hotspot_27.0.1.1_4.tar.gz" -o /tmp/jdk27.tar.gz \
 && printf "%s  %s\n" "$java27_sha" /tmp/jdk27.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/jdk27.tar.gz -C /opt/sbx-dev/java27 --strip-components=1 \
 && rm /tmp/jdk27.tar.gz \
 && curl -fsSL "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.15.3%2B20261211-$uv_arch-unknown-linux-gnu-install_only.tar.gz" -o /tmp/python315.tar.gz \
 && printf "%s  %s\n" "$python315_sha" /tmp/python315.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/python315.tar.gz -C /opt/sbx-dev/python315 --strip-components=1 \
 && rm /tmp/python315.tar.gz \
 && test "$(/opt/sbx-dev/java27/bin/javac --version)" = "javac 27.0.1.1" \
 && test "$(/opt/sbx-dev/python315/bin/python3.15 --version)" = "Python 3.15.3" \
 && curl -fsSL https://archive.apache.org/dist/maven/maven-3/3.10.3/binaries/apache-maven-3.10.3-bin.tar.gz -o /tmp/maven.tar.gz \
 && printf "%s  %s\n" b1700e1b386c37af31b844749c33b478b7074646af6bd7f399eede47538176a1 /tmp/maven.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/maven.tar.gz -C /opt/sbx-dev/maven --strip-components=1 \
 && rm /tmp/maven.tar.gz \
 && curl -fsSL https://services.gradle.org/distributions/gradle-9.9.4-bin.zip -o /tmp/gradle.zip \
 && printf "%s  %s\n" b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b /tmp/gradle.zip | sha256sum -c - \
 && unzip -q /tmp/gradle.zip -d /opt/sbx-dev \
 && rm /tmp/gradle.zip \
 && curl -fsSL "https://github.com/mikefarah/yq/releases/download/v4.54.3/yq_linux_$TARGETARCH" -o /opt/sbx-dev/bin/yq \
 && printf "%s  %s\n" "$yq_sha" /opt/sbx-dev/bin/yq | sha256sum -c - \
 && chmod +x /opt/sbx-dev/bin/yq \
 && curl -fsSL "https://github.com/astral-sh/uv/releases/download/0.13.15/uv-$uv_arch-unknown-linux-gnu.tar.gz" -o /tmp/uv.tar.gz \
 && printf "%s  %s\n" "$uv_sha" /tmp/uv.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/uv.tar.gz -C /tmp \
 && rm /tmp/uv.tar.gz \
 && cp "/tmp/uv-$uv_arch-unknown-linux-gnu/uv" /opt/sbx-dev/bin/uv \
 && /opt/sbx-dev/bin/uv python install 3.13.18 \
 && /opt/sbx-dev/bin/uv venv --python 3.13.18 /opt/sbx-dev/serena \
 && /opt/sbx-dev/bin/uv pip install --python /opt/sbx-dev/serena/bin/python serena-agent==1.7.0 \
 && ln -s ../maven/bin/mvn /opt/sbx-dev/bin/mvn \
 && ln -s ../gradle-9.9.4/bin/gradle /opt/sbx-dev/bin/gradle
RUN npm install -g pnpm@10.34.9 corepack@0.36.0 @playwright/cli@0.1.25 \
 && node /opt/sbx-dev/npm/lib/node_modules/@playwright/cli/node_modules/playwright/cli.js install chromium \
 && npm cache clean --force
# Pin Go tools to known versions and use the selected base toolchain without auto-downloading another.
RUN export GOBIN=/opt/sbx-dev/bin CGO_ENABLED=0 GOTOOLCHAIN=local \
 && go install golang.org/x/tools/gopls@v0.25.0 \
 && go clean -cache \
 && go install golang.org/x/tools/cmd/goimports@v0.54.0 \
 && go install honnef.co/go/tools/cmd/staticcheck@v0.8.2 \
 && go clean -cache \
 && go install golang.org/x/vuln/cmd/govulncheck@v1.11.0 \
 && go install github.com/go-delve/delve/cmd/dlv@v1.27.2 \
 && go clean -cache \
 && go install github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.16.0 \
 && go clean -cache -modcache
RUN mkdir -p /opt/sbx-dev/node/bin /opt/sbx-dev/node/lib/node_modules \
 && cp /usr/local/bin/node /opt/sbx-dev/node/bin/node \
 && cp -a /usr/local/lib/node_modules/npm /opt/sbx-dev/node/lib/node_modules/npm \
 && cp -a /usr/local/go /opt/sbx-dev/go
COPY export-tools.py /tmp/export-tools.py
RUN python3 /tmp/export-tools.py \
 && test "$(/opt/sbx-dev/bin/node26 --version)" = v26.15.0 \
 && /opt/sbx-dev/bin/npm26 --version \
 && test "$(/opt/sbx-dev/bin/go127 version | cut -d ' ' -f 3)" = go1.27.5 \
 && test "$(/opt/sbx-dev/bin/javac27 --version)" = "javac 27.0.1.1" \
 && test "$(/opt/sbx-dev/bin/python3.15 --version)" = "Python 3.15.3" \
 && mkdir -p /out/usr/local/bin \
 && for tool in java javac jar; do ln -s "/opt/sbx-dev/java/bin/$tool" "/out/usr/local/bin/$tool"; done \
 && chmod -R a+rX /opt/sbx-dev
FROM scratch
ENV PATH=/opt/sbx-dev/bin \
    JAVA_HOME=/opt/sbx-dev/java \
    JAVA25_HOME=/opt/sbx-dev/java \
    JAVA27_HOME=/opt/sbx-dev/java27 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/sbx-dev/browsers \
    UV_NATIVE_TLS=true
COPY --from=tools /opt/sbx-dev /opt/sbx-dev
COPY --from=tools /out/ /
COPY configure-agent.py /opt/sbx-dev/configure-agent.py
COPY claude-statusline.py /opt/sbx-dev/claude-statusline.py
COPY codex-statusline.py /opt/sbx-dev/codex-statusline.py
COPY jq-guard.py /opt/sbx-dev/jq-guard.py
