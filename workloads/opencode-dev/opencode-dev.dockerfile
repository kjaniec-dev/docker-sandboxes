# syntax=docker/dockerfile:1
FROM docker/sandbox-templates:shell-docker@sha256:b178ca62ec2e79af2a044e3ec321bdb72188690e1c15d573ea5524b397554d3d
# Verify behavior, not a particular coreutils implementation's version banner.
# Print diagnostics first so a failed assertion identifies the missing feature.
RUN set -eu; \
    echo 'OpenCode base diagnostics:'; \
    cat /etc/os-release || true; \
    for tool in cat mkdir mktemp rm chmod cp mv ln head tail sort tr readlink env jq flock getconf; do \
        printf '%s: ' "$tool"; command -v "$tool" || true; \
    done; \
    cat --version 2>&1 || true; \
    jq --version 2>&1 || true; \
    flock --version 2>&1 || true; \
    getconf GNU_LIBC_VERSION 2>&1 || true; \
    if command -v dpkg-query >/dev/null 2>&1; then \
        dpkg-query -W coreutils coreutils-from-uutils uutils-coreutils jq util-linux libc6 2>&1 || true; \
    fi; \
    echo 'Checking coreutils behavior'; \
    for tool in cat mkdir mktemp rm chmod cp mv ln head tail sort tr readlink env; do \
        command -v "$tool" >/dev/null || { echo "Missing required coreutils command: $tool" >&2; exit 1; }; \
    done; \
    tmp="$(mktemp -d)"; \
    trap 'rm -rf "$tmp"' EXIT; \
    printf '%s\n' 'sbx-coreutils-check' > "$tmp/input"; \
    cp "$tmp/input" "$tmp/copy"; \
    test "$(cat "$tmp/copy")" = 'sbx-coreutils-check'; \
    echo 'Checking jq behavior'; \
    printf '%s\n' '{"ok":true}' | jq -e '.ok == true' >/dev/null; \
    echo 'Checking flock behavior'; \
    flock -n "$tmp/lock" true; \
    echo 'Checking glibc ABI'; \
    abi="$(getconf GNU_LIBC_VERSION)"; \
    case "$abi" in glibc\ *) ;; *) echo "Unsupported libc: $abi" >&2; exit 1 ;; esac; \
    ver="${abi#glibc }"; \
    major="${ver%%.*}"; rest="${ver#*.}"; minor="${rest%%.*}"; \
    if ! { [ "$major" -gt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -ge 17 ]; }; }; then \
        echo "glibc ABI below 2.17: $abi" >&2; exit 1; \
    fi; \
    echo "OpenCode base provider checks passed ($abi)"
USER agent
WORKDIR /home/agent/workspace
# The official mixin's wrapper targets a missing extensionless file in 1.18.33.
# Prefer the working npm-generated command installed by that same mixin.
ENV PATH=/opt/opencode/bin:$PATH
COPY --chown=agent:agent opencode.json /home/agent/.config/opencode/opencode.json
COPY --chmod=755 run.sh /usr/local/bin/opencode-dev
ENTRYPOINT ["/usr/local/bin/opencode-dev"]
CMD []
