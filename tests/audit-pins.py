#!/usr/bin/env python3
"""Read-only public registry and package audit; never edits pins or runs images."""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.oci.artifact.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


def fetch(url, headers=None):
    request = Request(url, headers={"User-Agent": "sbx-pins-audit", **(headers or {})})
    # Authenticate only GitHub API metadata requests. Never forward the CI token on redirects.
    parsed = urlsplit(url)
    token = os.environ.get("GH_TOKEN")
    if token and parsed.scheme == "https" and parsed.netloc == "api.github.com":
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=60) as response:
        return response.read(), response.headers


def get_json(url):
    data, _ = fetch(url, {"Accept": "application/json"})
    return json.loads(data)


def manifest(repo, reference, *, descriptor=False):
    query = urlencode({"service": "registry.docker.io", "scope": f"repository:{repo}:pull"})
    token = get_json(f"https://auth.docker.io/token?{query}")["token"]
    data, headers = fetch(
        f"https://registry-1.docker.io/v2/{repo}/manifests/{reference}",
        {"Authorization": f"Bearer {token}", "Accept": ACCEPT},
    )
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    declared = headers.get("Docker-Content-Digest")
    if declared and declared != digest:
        raise RuntimeError(f"registry digest mismatch: {repo}:{reference}")
    if reference.startswith("sha256:") and reference != digest:
        raise RuntimeError(f"pinned manifest mismatch: {repo}:{reference}")
    if descriptor:
        raw = json.loads(data).get("annotations", {}).get("vnd.docker.sandbox.kit.descriptor")
        if not raw:
            raise RuntimeError(f"missing kit descriptor: {repo}:{reference}")
        return digest, json.loads(raw)
    return digest


def declaration(value):
    return {key: item for key, item in value.items()
            if key not in {"version", "description", "displayName", "name", "icon"}}


def version_key(value):
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+(?:\.\d+)?)", value)
    return tuple(map(int, match.group(1).split("."))) if match else ()


def audit_kits():
    pins = {}
    for path in sorted((ROOT / "env").glob("*/*.sbxenv.yaml")):
        for image, digest in re.findall(
            r"(?:docker\.io/)?(sbx/[\w-]+)@(sha256:[0-9a-f]{64})", path.read_text()
        ):
            pins.setdefault(image, set()).add(digest)
    if set(pins) != {
        "sbx/claude-mixin", "sbx/codex", "sbx/opencode-mixin",
        "sbx/antigravity", "sbx/junie", "sbx/copilot",
    }:
        raise RuntimeError("expected six audited kit repositories")
    for repo, digests in sorted(pins.items()):
        old = [manifest(repo, digest, descriptor=True)[1] for digest in sorted(digests)]
        page = get_json(f"https://hub.docker.com/v2/repositories/{repo}/tags?page_size=100")
        tags = [row["name"] for row in page["results"] if version_key(row["name"])]
        if not tags:
            raise RuntimeError(f"no versioned stable candidate in first tag page: {repo}")
        candidate = max(tags, key=version_key)
        current, desc = manifest(repo, candidate, descriptor=True)
        same = all(declaration(value) == declaration(desc) for value in old)
        if not same:
            for previous in old:
                before, after = declaration(previous), declaration(desc)
                changed = sorted(key for key in before.keys() | after.keys()
                                 if before.get(key) != after.get(key))
                print(json.dumps({"kind": "declaration-diff", "repository": repo,
                                  "changed_keys": changed,
                                  "before": {key: before.get(key) for key in changed},
                                  "after": {key: after.get(key) for key in changed}}), flush=True)
        print(json.dumps({
            "kind": "kit", "repository": repo, "verified_pins": sorted(digests),
            "candidate_tag": candidate, "candidate_digest": current,
            "candidate_in_pins": current in digests,
            "scope": "highest numeric stable candidate on first Docker Hub tag page",
            "more_tag_pages": bool(page.get("next")),
            "capability_review": "IDENTICAL_DECLARATION" if same else "CHANGED_REVIEW_REQUIRED",
        }), flush=True)


def audit_bases():
    seen = set()
    for path in sorted(ROOT.glob("**/*.dockerfile")):
        for image, tag, digest in re.findall(
            r"^FROM ([\w./-]+):([\w.-]+)@(sha256:[0-9a-f]{64})(?:\s|$)",
            path.read_text(), flags=re.MULTILINE,
        ):
            repo = image.removeprefix("docker.io/")
            repo = repo if "/" in repo else f"library/{repo}"
            key = (repo, tag, digest)
            if key in seen:
                continue
            seen.add(key)
            manifest(repo, digest)
            current = manifest(repo, tag)
            print(json.dumps({
                "kind": "base", "repository": repo, "tag": tag, "verified_pin": digest,
                "current_tag_digest": current, "changed": current != digest,
                "provenance_review": "PENDING",
            }), flush=True)
    if not seen:
        raise RuntimeError("no pinned base images found")


def hash_asset(url):
    digest = hashlib.sha256()
    size = 0
    with urlopen(Request(url, headers={"User-Agent": "sbx-pins-audit"}), timeout=60) as response:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > 256 * 1024 * 1024:
                raise RuntimeError("unexpected oversized release asset")
            digest.update(chunk)
    if not size:
        raise RuntimeError("empty release asset")
    return digest.hexdigest()


def audit_assets():
    dockerfile = (ROOT / "mixins/dev/dev.dockerfile").read_text()
    yq_tag = re.search(r"mikefarah/yq/releases/download/(v[\d.]+)/", dockerfile).group(1)
    uv_tag = re.search(r"astral-sh/uv/releases/download/([\d.]+)/", dockerfile).group(1)
    for arch, uv_arch in (("arm64", "aarch64"), ("amd64", "x86_64")):
        match = re.search(
            rf"{arch}\).*?yq_sha=([0-9a-f]{{64}});.*?uv_sha=([0-9a-f]{{64}})",
            dockerfile, flags=re.DOTALL,
        )
        if not match:
            raise RuntimeError(f"missing release hashes: {arch}")
        for repo, tag, asset, expected in (
            ("mikefarah/yq", yq_tag, f"yq_linux_{arch}", match.group(1)),
            ("astral-sh/uv", uv_tag, f"uv-{uv_arch}-unknown-linux-gnu.tar.gz", match.group(2)),
        ):
            actual = hash_asset(f"https://github.com/{repo}/releases/download/{tag}/{asset}")
            if actual != expected:
                raise RuntimeError(f"package hash mismatch: {repo}:{tag}/{asset}")
            latest = get_json(f"https://api.github.com/repos/{repo}/releases/latest")
            candidate_tag = latest["tag_name"]
            candidate_sha = actual
            if candidate_tag != tag:
                candidate_sha = hash_asset(f"https://github.com/{repo}/releases/download/{candidate_tag}/{asset}")
            entry = next((item for item in latest["assets"] if item["name"] == asset), None)
            if entry is None:
                raise RuntimeError(f"latest release missing asset: {repo}:{asset}")
            published = entry.get("digest")
            if published and published != "sha256:" + candidate_sha:
                raise RuntimeError(f"candidate asset digest mismatch: {repo}:{asset}")
            print(json.dumps({
                "kind": "package", "repository": repo, "tag": tag, "asset": asset,
                "sha256": actual, "latest_stable_release_tag": candidate_tag,
                "candidate_sha256": candidate_sha, "published_digest": published,
            }), flush=True)


if __name__ == "__main__":
    audit_kits()
    audit_bases()
    audit_assets()
    print("Manifest existence, declaration comparison and yq/uv asset bytes verified. Provenance,")
    print("other package versions and hashes, and runtime acceptance are NOT established.")
