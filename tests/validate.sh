#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
offline=false
case "${1:-}" in
  '') ;;
  --offline) offline=true; shift ;;
  *) echo "usage: $0 [--offline]" >&2; exit 2 ;;
esac
[[ $# == 0 ]] || exit 2
for script in "$ROOT/bin/sbx-dev" "$ROOT/tests/validate.sh" "$ROOT/tests/smoke.sh" \
  "$ROOT/workloads/opencode-dev/run.sh"; do
  bash -n "$script"
done
sh -n "$ROOT/tests/exported-cli.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s "$ROOT/tests" -p 'test_*.py' -v
if [[ "$offline" == true ]]; then
  echo "validate: PASS offline behavior (V3 source kit builds and runtime not checked)"
  exit 0
fi
command -v sbx >/dev/null || { echo "validate: SBX 0.57.0+ is required" >&2; exit 1; }
export SBX_KIT_BUILDER="${SBX_KIT_BUILDER-sandbox}"
sbx version --json | python3 "$ROOT/bin/check-sbx-version.py"
for kit in workloads/claude-dev workloads/opencode-dev workloads/junie-dev mixins/dev mixins/vertex mixins/auto-ports mixins/persistent-cache mixins/dotnet mixins/gamedev mixins/godot mixins/java mixins/junie-trust; do
  echo "validate: build/inspect $kit"
  sbx kit inspect "$ROOT/$kit" --json >/dev/null
done
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -C "$tmp" init -q
printf '.worktrees/\n' > "$tmp/.gitignore"
plan() {
  local profile="$1" agent="$2"
  shift 2
  echo "validate: plan $profile/$agent"
  sbx env plan "$ROOT/env/$profile/$agent.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
    --name "validate-$profile-$agent" --env-arg "workspace=$tmp" "$@" >/dev/null
}
plan personal codex
plan personal antigravity
plan personal junie
plan personal claude
plan personal opencode
plan client copilot
plan client claude --env-arg vertexProject=validation-project --env-arg vertexRegion=us-east5
echo "validate: plan personal/codex + opt-in ephemeral ports"
sbx env plan "$ROOT/env/personal/codex.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$ROOT/env/features/auto-ports.sbxenv.yaml" --name "validate-personal-codex-ports" \
  --env-arg "workspace=$tmp" >/dev/null
echo "validate: plan personal/codex + opt-in persistent cache and ports"
sbx env plan "$ROOT/env/personal/codex.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$ROOT/env/features/auto-ports.sbxenv.yaml" "$ROOT/env/features/persistent-cache.sbxenv.yaml" \
  --name "validate-personal-codex-ports-cache" --env-arg "workspace=$tmp" >/dev/null
echo "validate: plan personal/codex + opt-in dotnet and cache"
sbx env plan "$ROOT/env/personal/codex.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$ROOT/env/features/dotnet.sbxenv.yaml" "$ROOT/env/features/persistent-cache.sbxenv.yaml" \
  --name "validate-personal-codex-dotnet-cache" --env-arg "workspace=$tmp" >/dev/null
echo "validate: plan personal/codex + opt-in Java, .NET, cache and ports"
sbx env plan "$ROOT/env/personal/codex.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$ROOT/env/features/auto-ports.sbxenv.yaml" "$ROOT/env/features/persistent-cache.sbxenv.yaml" \
  "$ROOT/env/features/dotnet.sbxenv.yaml" "$ROOT/env/features/java.sbxenv.yaml" \
  --name "validate-personal-codex-all" --env-arg "workspace=$tmp" >/dev/null
plan personal codex "$ROOT/env/features/dotnet.sbxenv.yaml" \
  "$ROOT/env/features/gamedev.sbxenv.yaml" "$ROOT/env/features/godot.sbxenv.yaml"
echo "validate: plan personal/junie + optional Java"
sbx env plan "$ROOT/env/personal/junie.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$ROOT/env/features/java.sbxenv.yaml" --name "validate-personal-junie-java" \
  --env-arg "workspace=$tmp" >/dev/null
echo "validate: plan personal/codex + native project resources, clone and read-only documents"
project_tmp="$(mktemp -d)"
trap 'rm -rf "$tmp" "$project_tmp"' EXIT
mkdir "$project_tmp/docs"
git -C "$tmp" add .gitignore
git -C "$tmp" -c core.hooksPath=/dev/null -c commit.gpgsign=false -c user.name=Validation -c user.email=validation@example.invalid commit -qm fixture
overlay="$(PYTHONPATH="$ROOT/bin" python3 - "$project_tmp" <<'PYPROFILE'
from pathlib import Path
import sys
from project_profiles import ProjectProfile, write_overlay

base = Path(sys.argv[1]).resolve()
profile = ProjectProfile(clone=True, options={"cpus": 2, "memory": "2g"},
                         workspaces=[{"path": str(base / "docs"), "readOnly": True}])
print(write_overlay(base / "config", profile))
PYPROFILE
)"
sbx env plan "$ROOT/env/personal/codex.sbxenv.yaml" "$ROOT/env/common.sbxenv.yaml" \
  "$overlay" --name "validate-personal-codex-project" --env-arg "workspace=$tmp" >/dev/null
echo "validate: PASS native kits, seven standard environment plans and opt-in feature plans"
