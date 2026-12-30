# syntax=docker/dockerfile:1
# Build dependencies only; each workload retains its own Node and Go runtimes.
FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS node
FROM golang:1.27.5-trixie@sha256:9e90ede802d84ae4c908cea5ebd9751386bd5c925d94e51c45b38844341e4e50 AS go
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS tools
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl xz-utils unzip git python3 build-essential libatomic1 perl \
    libcurl4-openssl-dev libssl-dev libexpat1-dev zlib1g-dev libpcre2-dev \
    postgresql-client sqlite3 redis-tools tree wget openssh-client zip \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 \
    libasound2t64 libpango-1.0-0 libcairo2 fonts-liberation \
 && dpkg-query -W ca-certificates curl libcurl4t64 openssh-client openssl libssl3t64 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
COPY --from=go /usr/local/go /usr/local/go
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && test "$(node --version)" = v26.15.1 \
 && npm --version \
 && test "$(/usr/local/go/bin/go version | cut -d ' ' -f 3)" = go1.27.5
ENV PATH=/usr/local/go/bin:$PATH \
    NPM_CONFIG_PREFIX=/opt/sbx-dev/npm \
    PLAYWRIGHT_BROWSERS_PATH=/opt/sbx-dev/browsers \
    UV_PYTHON_INSTALL_DIR=/opt/sbx-dev/python
RUN mkdir -p /opt/sbx-dev/bin /opt/sbx-dev/python315 \
 && case "$TARGETARCH" in \
      arm64) uv_arch=aarch64; \
        python315_sha=786cb313810cb278545221609c69a71f199291d39e3ffa34101d6d739fb9ac31; \
        yq_sha=69d0349df0e6b6bcedc7261d4672c09169505fbbbce277e4a20dcec8ee7580e9; \
        uv_sha=8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef ;; \
      amd64) uv_arch=x86_64; \
        python315_sha=26f40486b03841eb86fe056e5e8d264b6f54d9ce7f6159dd50f81e37b5a7684d; \
        yq_sha=6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9; \
        uv_sha=5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9 ;; \
      *) exit 1 ;; \
    esac \
 && curl -fsSL "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.15.3%2B20261211-$uv_arch-unknown-linux-gnu-install_only.tar.gz" -o /tmp/python315.tar.gz \
 && printf "%s  %s\n" "$python315_sha" /tmp/python315.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/python315.tar.gz -C /opt/sbx-dev/python315 --strip-components=1 \
 && rm /tmp/python315.tar.gz \
 && test "$(/opt/sbx-dev/python315/bin/python3.15 --version)" = "Python 3.15.3" \
 && curl -fsSL "https://github.com/mikefarah/yq/releases/download/v4.55.1/yq_linux_$TARGETARCH" -o /opt/sbx-dev/bin/yq \
 && printf "%s  %s\n" "$yq_sha" /opt/sbx-dev/bin/yq | sha256sum -c - \
 && chmod +x /opt/sbx-dev/bin/yq \
 && curl -fsSL "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-$uv_arch-unknown-linux-gnu.tar.gz" -o /tmp/uv.tar.gz \
 && printf "%s  %s\n" "$uv_sha" /tmp/uv.tar.gz | sha256sum -c - \
 && tar -xzf /tmp/uv.tar.gz -C /tmp \
 && rm /tmp/uv.tar.gz \
 && cp "/tmp/uv-$uv_arch-unknown-linux-gnu/uv" /opt/sbx-dev/bin/uv \
 && /opt/sbx-dev/bin/uv python install 3.14.11 \
 && /opt/sbx-dev/bin/uv venv --python 3.14.11 /opt/sbx-dev/serena \
 && /opt/sbx-dev/bin/uv pip install --python /opt/sbx-dev/serena/bin/python serena-agent==2.1.0 \
 && test "$(/opt/sbx-dev/serena/bin/python --version)" = "Python 3.14.11" \
 && /opt/sbx-dev/serena/bin/serena --help >/dev/null
# Keep native pnpm separate from Corepack's generated shims.
RUN npm install -g corepack@0.37.0 @playwright/cli@0.1.27 bun@1.5.0 \
 && /opt/sbx-dev/npm/bin/corepack disable --install-directory /opt/sbx-dev/npm/bin pnpm \
 && npm install -g pnpm@12.31.0 \
 && pnpm_bin="$(readlink -f /opt/sbx-dev/npm/bin/pnpm)" \
 && printf 'pnpm executable: %s\n' "$pnpm_bin" \
 && printf '%s\n' "$pnpm_bin" | grep -q '^/opt/sbx-dev/npm/lib/node_modules/pnpm/' \
 && test "$(/opt/sbx-dev/npm/bin/pnpm --version)" = 12.31.0 \
 && test "$(/opt/sbx-dev/npm/bin/corepack --version)" = 0.37.0 \
 && node /opt/sbx-dev/npm/lib/node_modules/@playwright/cli/node_modules/playwright/cli.js install chromium \
 && /opt/sbx-dev/npm/bin/playwright-cli --help >/dev/null \
 && npm cache clean --force
# Pin Go tools to known versions and use the selected base toolchain without auto-downloading another.
RUN export GOBIN=/opt/sbx-dev/bin CGO_ENABLED=0 GOTOOLCHAIN=local \
 && go install golang.org/x/tools/gopls@v0.25.0 \
 && go clean -cache \
 && go install golang.org/x/tools/cmd/goimports@v0.54.0 \
 && go install honnef.co/go/tools/cmd/staticcheck@v0.8.2 \
 && go clean -cache \
 && go install golang.org/x/vuln/cmd/govulncheck@v1.11.0 \
 && go install github.com/go-delve/delve/cmd/dlv@v1.28.0 \
 && go clean -cache \
 && go install github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.16.0 \
 && go clean -cache -modcache
RUN mkdir -p /opt/sbx-dev/node/bin /opt/sbx-dev/node/lib/node_modules \
 && cp /usr/local/bin/node /opt/sbx-dev/node/bin/node \
 && cp -a /usr/local/lib/node_modules/npm /opt/sbx-dev/node/lib/node_modules/npm \
 && cp -a /usr/local/go /opt/sbx-dev/go
COPY cli-pins.json install-cli.py /tmp/sbx-cli/
RUN python3 /tmp/sbx-cli/install-cli.py --arch "$TARGETARCH"
COPY export-tools.py /tmp/export-tools.py
RUN python3 /tmp/export-tools.py \
 && test "$(/opt/sbx-dev/bin/bun --version)" = 1.5.0 \
 && test "$(/opt/sbx-dev/bin/node26 --version)" = v26.15.1 \
 && /opt/sbx-dev/bin/npm26 --version \
 && test "$(/opt/sbx-dev/bin/go127 version | cut -d ' ' -f 3)" = go1.27.5 \
 && test "$(/opt/sbx-dev/bin/python3.15 --version)" = "Python 3.15.3" \
 && chmod -R a+rX /opt/sbx-dev
FROM scratch AS payload
# uv 0.14 removed UV_NATIVE_TLS; keep it only for older vendor-provided uv.
ENV PATH=/opt/sbx-dev/bin \
    PLAYWRIGHT_BROWSERS_PATH=/opt/sbx-dev/browsers \
    UV_SYSTEM_CERTS=true \
    UV_NATIVE_TLS=true
COPY --from=tools /opt/sbx-dev /opt/sbx-dev
COPY configure-agent.py /opt/sbx-dev/configure-agent.py
COPY claude-statusline.py /opt/sbx-dev/claude-statusline.py
COPY codex-statusline.py /opt/sbx-dev/codex-statusline.py
COPY jq-guard.py /opt/sbx-dev/jq-guard.py
COPY cli-pins.json /opt/sbx-dev/cli-pins.json

# Exercise the delivered scratch payload, not the build stage's apt-installed Git.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS cli-runtime-check
COPY --from=payload /opt/sbx-dev /opt/sbx-dev

# SBX still receives only the mixin payload and no Debian guest OS.
FROM payload AS kit
