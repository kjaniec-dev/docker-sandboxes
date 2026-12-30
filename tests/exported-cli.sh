#!/bin/sh
# Run in a clean guest with ONLY the actual V3 kit overlay mounted in.
set -eu
root="${1:-/opt/sbx-dev}"
export PATH="$root/bin:/usr/bin:/bin"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/config"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$tmp/gitconfig"
unset GIT_EXEC_PATH GIT_TEMPLATE_DIR
mkdir -p "$HOME" "$XDG_CONFIG_HOME"
pins="$root/cli-pins.json"

# Test the interpreter used by the native lifecycle hooks, not an apt Python.
test "$("$root/serena/bin/python" --version)" = "Python 3.14.11"
"$root/bin/serena" --help >/dev/null
SBX_AGENT_KIND=claude "$root/serena/bin/python" "$root/configure-agent.py"
test -f "$HOME/.claude.json"
CODEX_HOME="$tmp/codex" "$root/serena/bin/python" "$root/codex-statusline.py"
grep -q 'status_line' "$tmp/codex/config.toml"

version() { jq -er --arg name "$1" '.tools[$name].version' "$pins"; }
test "$(command -v git)" = "$root/bin/git"
test "$(git --version)" = "git version $(jq -er '.git.version' "$pins")"
test "$(git --exec-path)" = "$root/git/libexec/git-core"
test -x "$(git --exec-path)/git-remote-http"
test -x "$(git --exec-path)/git-remote-https"
test -x "$(git --exec-path)/git-upload-pack"
test -f "$root/git/share/git-core/templates/hooks/pre-commit.sample"
# Start the actual built HTTP(S) helper and negotiate its capabilities, offline.
printf 'capabilities\n\n' | git remote-https origin https://example.invalid | grep -q '^fetch$'

test "$(git-lfs version | cut -d ' ' -f1)" = "git-lfs/$(version git-lfs)"
test "$(gh --version | head -n1 | cut -d ' ' -f3)" = "$(version gh)"
test "$(jq --version)" = "jq-$(version jq)"
test "$(fd --version)" = "fd $(version fd)"
test "$(fdfind --version)" = "fd $(version fd)"
test "$(fzf --version | cut -d ' ' -f1)" = "$(version fzf)"
shellcheck --version | grep -Fx "version: $(version shellcheck)"
test "$(shfmt --version)" = "v$(version shfmt)"
test "$(just --version)" = "just $(version just)"
printf '%s\n' '{"ok":true}' | jq -e '.ok' >/dev/null

# jq still protects the agent config even after replacing the underlying binary.
mkdir -p "$HOME/.config/opencode"
protected="$HOME/.config/opencode/opencode.json"
printf '%s\n' '{"mcp":[]}' > "$protected"
if jq '.' "$protected" > "$tmp/jq-output" 2> "$tmp/jq-error"; then
  echo "Expected jq to reject the malformed protected config" >&2
  exit 1
fi
grep -q 'sbx-dev: expected mcp to be an object' "$tmp/jq-error"
printf '%s\n' '{"mcp":{}}' > "$protected"
jq -e '.mcp == {}' "$protected" >/dev/null

# Normal Git operations from a temporary repository; no external auth or network.
git init -q -b main "$tmp/repo"
cd "$tmp/repo"
git config user.name "CLI smoke"
git config user.email "cli-smoke@example.invalid"
git config commit.gpgsign false
printf 'ignored/\n' > .gitignore
printf 'host-ignored/\n' > .git/info/exclude
git check-ignore -q ignored/file
git check-ignore -q host-ignored/file
printf 'hello\n' > README
git add .gitignore README
git commit -qm initial
test "$(git ls-files README)" = README
git worktree add -q -b test-lane "$tmp/lane"
test "$(git -C "$tmp/lane" branch --show-current)" = test-lane
git clone -q "file://$tmp/repo" "$tmp/clone"
test "$(git -C "$tmp/clone" rev-parse HEAD)" = "$(git rev-parse HEAD)"
test "$(cat "$tmp/clone/README")" = hello

# Exercise real LFS clean and smudge with a synthetic asset stored locally.
git lfs install --local
git lfs track '*.bin'
printf 'local asset contents\n' > asset.bin
git add .gitattributes asset.bin
git commit -qm lfs
git show HEAD:asset.bin | grep -q '^version https://git-lfs.github.com/spec/v1$'
git show HEAD:asset.bin | grep -q '^oid sha256:'
git lfs ls-files | grep -q 'asset.bin$'
rm asset.bin
git checkout -- asset.bin
test "$(cat asset.bin)" = 'local asset contents'
echo "Exported CLI payload: Git helpers, worktree/clone, LFS, jq guard and tool pins PASS"
