#!/usr/bin/env python3
"""Read-only public registry and package audit; never edits pins or runs images."""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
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
        if repo == "sbx/antigravity":
            for value in old:
                profiles = [entry.get("config", {}) for entry in value.get("capabilities", [])
                            if entry.get("type") == "com.docker.sandbox/agent-context@1"]
                if len(profiles) != 1 or (profiles[0].get("directory"), profiles[0].get("filename")) != ("/home/agent", "AGENTS.md"):
                    raise RuntimeError("Antigravity native context profile changed; review smoke destination")
            print(json.dumps({"kind": "antigravity-context-contract",
                              "profile": "/home/agent/AGENTS.md", "capability": "agent-context@1"}), flush=True)
        if repo == "sbx/opencode-mixin":
            # Validate the exact pinned requirement set against our local workload
            # contract. A changed requirement needs review, not a fabricated provider.
            expected = {"coreutils", "jq", "flock", "glibc >= 2.17"}
            local = (ROOT / "workloads/opencode-dev/opencode-dev.yaml").read_text()
            if 'provides: [coreutils, jq, flock, "glibc@2.17"]' not in local:
                raise RuntimeError("OpenCode workload provider declaration is missing")
            for value in old:
                required = {item.removeprefix("com.docker.kit/") for item in value.get("requires", [])}
                if required != expected:
                    raise RuntimeError(f"OpenCode dependency contract changed: {sorted(required)}")
            print(json.dumps({"kind": "opencode-contract", "requires": sorted(expected),
                              "declared_providers": ["coreutils", "jq", "flock", "glibc@2.17"],
                              "runtime_verification": "workload Dockerfile build and native smoke"}), flush=True)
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
            "pinned_requires": [item.get("requires", []) for item in old],
            "candidate_requires": desc.get("requires", []),
            "scope": "highest numeric stable candidate on first Docker Hub tag page",
            "more_tag_pages": bool(page.get("next")),
            "capability_review": "IDENTICAL_DECLARATION" if same else "CHANGED_REVIEW_REQUIRED",
        }), flush=True)


def audit_toolchain_candidates():
    # Resolve exact release tags (not floating latest) and verify both target platforms.
    for repo, tag in (("library/node", "26.15.1-trixie-slim"),
                      ("library/golang", "1.27.5-trixie")):
        digest = manifest(repo, tag)
        query = urlencode({"service": "registry.docker.io", "scope": f"repository:{repo}:pull"})
        token = get_json(f"https://auth.docker.io/token?{query}")["token"]
        data, _ = fetch(f"https://registry-1.docker.io/v2/{repo}/manifests/{digest}",
                        {"Authorization": f"Bearer {token}", "Accept": ACCEPT})
        if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError(f"toolchain candidate mismatch: {repo}:{tag}")
        platforms = {(item.get("platform", {}).get("os"),
                      item.get("platform", {}).get("architecture"))
                     for item in json.loads(data).get("manifests", [])}
        if not {("linux", "arm64"), ("linux", "amd64")} <= platforms:
            raise RuntimeError(f"toolchain candidate missing architecture: {repo}:{tag}")
        print(json.dumps({"kind": "toolchain-candidate", "repository": repo,
                          "tag": tag, "digest": digest,
                          "linux_arm64_amd64": True}), flush=True)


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


def hash_asset(url, algorithm="sha256"):
    digest = hashlib.new(algorithm)
    size = 0
    with urlopen(Request(url, headers={"User-Agent": "sbx-pins-audit"}), timeout=60) as response:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > 512 * 1024 * 1024:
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



def audit_cli_pins():
    pins = json.loads((ROOT / "mixins/dev/cli-pins.json").read_text())
    git = pins["git"]
    # The canonical Git release mirror publishes a signed checksum list.
    checksums, _ = fetch("https://www.kernel.org/pub/software/scm/git/sha256sums.asc")
    name = git["url"].rsplit("/", 1)[1]
    expected = re.search(
        rf"^([a-f0-9]{{64}})\s+\*?{re.escape(name)}\s*$",
        checksums.decode(), re.MULTILINE,
    )
    if expected is None or expected.group(1) != git["sha256"] or hash_asset(git["url"]) != git["sha256"]:
        raise RuntimeError("Git source release checksum mismatch")
    print(json.dumps({"kind": "cli-source", "name": "git", "version": git["version"],
                      "sha256": git["sha256"]}), flush=True)
    for name, tool in pins["tools"].items():
        if set(tool["platforms"]) != {"amd64", "arm64"}:
            raise RuntimeError(f"missing CLI target architecture: {name}")
        for arch, artifact in tool["platforms"].items():
            parsed = urlsplit(artifact["url"])
            match = re.fullmatch(r"/([^/]+/[^/]+)/releases/download/([^/]+)/([^/]+)", parsed.path)
            if parsed.scheme != "https" or parsed.netloc != "github.com" or not match:
                raise RuntimeError(f"unexpected CLI release URL: {name}")
            repo, tag, asset = match.groups()
            release = get_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
            if release.get("draft") or release.get("prerelease"):
                raise RuntimeError(f"CLI release is not stable: {name}/{tag}")
            published = next((item.get("digest") for item in release["assets"] if item["name"] == asset), None)
            if published != "sha256:" + artifact["sha256"] or hash_asset(artifact["url"]) != artifact["sha256"]:
                raise RuntimeError(f"CLI release asset checksum mismatch: {name}/{arch}")
            print(json.dumps({"kind": "cli-package", "name": name, "version": tool["version"],
                              "arch": arch, "sha256": artifact["sha256"]}), flush=True)


def published_checksum(url, length):
    data, _ = fetch(url)
    value = data.decode().split()[0].lower()
    if not re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
        raise RuntimeError(f"invalid published checksum: {url}")
    return value


def audit_python_distribution():
    dockerfile = (ROOT / "mixins/dev/dev.dockerfile").read_text()
    # uv's managed interpreter is a python-build-standalone distribution.
    # Check the precise release assets, including both Linux architectures.
    data = get_json("https://api.github.com/repos/astral-sh/python-build-standalone/releases/tags/20261211")
    for arch in ("aarch64", "x86_64"):
        matches = [item for item in data["assets"]
                   if re.fullmatch(rf"cpython-3\.15\.3\+\d+-{arch}-unknown-linux-gnu-install_only\.tar\.gz", item["name"])]
        if len(matches) != 1:
            raise RuntimeError(f"Expected one Python 3.15.3 candidate for {arch}")
        item = matches[0]
        digest = item.get("digest")
        if not digest or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise RuntimeError(f"Python release digest missing: {arch}")
        if "sha256:" + hash_asset(item["browser_download_url"]) != digest:
            raise RuntimeError(f"Python release checksum mismatch: {arch}")
        match = re.search(rf"uv_arch={arch};.*?python315_sha=([0-9a-f]{{64}})", dockerfile, re.DOTALL)
        if not match or "sha256:" + match.group(1) != digest:
            raise RuntimeError(f"Python 3.15 pin mismatch: {arch}")
        print(json.dumps({"kind": "python315-candidate", "arch": arch,
                          "asset": item["name"], "url": item["browser_download_url"],
                          "sha256": digest.removeprefix("sha256:")}), flush=True)


def audit_distributions():
    dockerfile = (ROOT / "mixins/java/java.dockerfile").read_text()
    junie_trust = (ROOT / "mixins/junie-trust/junie-trust.dockerfile").read_text()
    release = "jdk-25.0.5.1+2"
    tag = quote(release, safe="")
    latest = get_json("https://api.github.com/repos/adoptium/temurin25-binaries/releases/latest")
    for arch in ("aarch64", "x64"):
        asset = f"OpenJDK25U-jdk_{arch}_linux_hotspot_25.0.5.1_2.tar.gz"
        url = f"https://github.com/adoptium/temurin25-binaries/releases/download/{tag}/{asset}"
        expected = published_checksum(url + ".sha256.txt", 64)
        actual = hash_asset(url)
        if actual != expected:
            raise RuntimeError(f"JDK checksum mismatch: {arch}")
        match = re.search(rf"java_arch={arch};.*?java_sha=([0-9a-f]{{64}})", dockerfile, re.DOTALL)
        if not match or match.group(1) != actual:
            raise RuntimeError(f"JDK pin mismatch: {arch}")
        trust_match = re.search(rf"java_arch={arch};.*?java_sha=([0-9a-f]{{64}})", junie_trust, re.DOTALL)
        if not trust_match or trust_match.group(1) != actual:
            raise RuntimeError(f"Junie trust build JDK pin mismatch: {arch}")
        print(json.dumps({"kind": "distribution", "name": "temurin", "arch": arch,
                          "version": release, "latest": latest["tag_name"],
                          "sha256": actual}), flush=True)
    maven = "3.10.3"
    url = (f"https://archive.apache.org/dist/maven/maven-3/{maven}/binaries/"
           f"apache-maven-{maven}-bin.tar.gz")
    expected = published_checksum(url + ".sha512", 128)
    if hash_asset(url, "sha512") != expected:
        raise RuntimeError("Maven checksum mismatch")
    actual = hash_asset(url)
    if f"{actual} /tmp/maven.tar.gz" not in dockerfile:
        raise RuntimeError("Maven SHA256 pin mismatch")
    print(json.dumps({"kind": "distribution", "name": "maven", "version": maven,
                      "sha256": actual, "publisher_sha512": expected}), flush=True)
    gradle = "9.9.4"
    url = f"https://services.gradle.org/distributions/gradle-{gradle}-bin.zip"
    expected = published_checksum(url + ".sha256", 64)
    if hash_asset(url) != expected:
        raise RuntimeError("Gradle checksum mismatch")
    if f"{expected} /tmp/gradle.zip" not in dockerfile:
        raise RuntimeError("Gradle SHA256 pin mismatch")
    print(json.dumps({"kind": "distribution", "name": "gradle", "version": gradle,
                      "sha256": expected}), flush=True)


def audit_junie_rebuild():
    repo = "sbx/junie"
    refs = (
        "sha256:7615dafc501946488a09a96310d53ed7670562e4c1d404bcbb8bb685494ccb0e",
        "sha256:84805b2da51aa354cdf25ad8226af3bf177b77408389356096e9c7116c46365d",
        "sha256:7acceebd4bed921d5767432664cda81d060c5433311c8edb6263e1b9555bfba3",
    )
    query = urlencode({"service": "registry.docker.io", "scope": f"repository:{repo}:pull"})
    token = get_json(f"https://auth.docker.io/token?{query}")["token"]
    base = f"https://registry-1.docker.io/v2/{repo}"
    headers = {"Authorization": f"Bearer {token}", "Accept": ACCEPT}
    for ref in refs:
        data, _ = fetch(f"{base}/manifests/{ref}", headers)
        if "sha256:" + hashlib.sha256(data).hexdigest() != ref:
            raise RuntimeError("Junie manifest digest mismatch")
        obj = json.loads(data)
        try:
            raw, _ = fetch(f"{base}/referrers/{ref}", headers)
            attestations = [{"digest": item.get("digest"), "artifactType": item.get("artifactType")}
                            for item in json.loads(raw).get("manifests", [])]
        except HTTPError as exc:
            if exc.code not in (404, 405):
                raise
            attestations = None
        print(json.dumps({"kind": "junie-rebuild", "ref": ref,
                          "config": obj.get("config", {}).get("digest"),
                          "layers": [item.get("digest") for item in obj.get("layers", [])],
                          "children": [item.get("digest") for item in obj.get("manifests", [])],
                          "referrers": attestations,
                          "publisher_signature_verified": False}), flush=True)


def audit_dotnet():
    metadata = get_json("https://builds.dotnet.microsoft.com/dotnet/release-metadata/10.0/releases.json")
    dockerfile = (ROOT / "mixins/dotnet/dotnet.dockerfile").read_text()
    version = "10.0.405"
    sdk = next(sdk for release in metadata["releases"]
               for sdk in release.get("sdks", []) if sdk["version"] == version)
    for arch in ("arm64", "x64"):
        artifact = next(item for item in sdk["files"] if item["rid"] == f"linux-{arch}"
                        and item["name"].endswith(".tar.gz"))
        expected = artifact["hash"].lower()
        if not re.fullmatch(r"[a-f0-9]{128}", expected):
            raise RuntimeError("invalid Microsoft release SHA512")
        if hash_asset(artifact["url"], "sha512") != expected:
            raise RuntimeError(f".NET SDK SHA512 mismatch: {arch}")
        actual = hash_asset(artifact["url"])
        if f"sha={actual}" not in dockerfile or f"/Sdk/{version}/" not in dockerfile:
            raise RuntimeError(f".NET SDK pin mismatch: {arch}")
        print(json.dumps({"kind": "dotnet", "version": version, "arch": arch,
                          "latest": metadata["latest-sdk"], "url": artifact["url"],
                          "sha512": expected, "sha256": actual}), flush=True)


def audit_package_versions():
    dockerfile = (ROOT / "mixins/dev/dev.dockerfile").read_text()
    for package, version in re.findall(r"(pnpm|corepack|@playwright/cli|bun)@([\d.]+)", dockerfile):
        meta = get_json("https://registry.npmjs.org/" + quote(package, safe=""))
        latest = meta["dist-tags"]["latest"]
        entry = meta["versions"][version]
        print(json.dumps({"kind": "npm", "name": package, "pinned": version, "latest": latest,
                          "integrity": entry["dist"].get("integrity")}), flush=True)
    for path, version in re.findall(r"go install ([\w./-]+)@(v[\d.]+)", dockerfile):
        # Go package paths can be subpackages; identify the module with a public proxy lookup.
        module = path
        while "/" in module:
            try:
                meta = get_json(f"https://proxy.golang.org/{module}/@latest")
                break
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                module = module.rsplit("/", 1)[0]
        else:
            raise RuntimeError(f"module not found: {path}")
        candidate = meta["Version"]
        mod, _ = fetch(f"https://proxy.golang.org/{module}/@v/{candidate}.mod")
        required = re.search(r"^go\s+(\S+)", mod.decode(), re.MULTILINE)
        print(json.dumps({"kind": "go", "name": path, "module": module,
                          "pinned": version, "latest": candidate,
                          "candidate_go": required.group(1) if required else None}), flush=True)
    name = "serena-agent"
    pinned = re.search(r"serena-agent==([\d.]+)", dockerfile).group(1)
    meta = get_json(f"https://pypi.org/pypi/{name}/json")
    pinned_meta = get_json(f"https://pypi.org/pypi/{name}/{pinned}/json")
    print(json.dumps({"kind": "pypi", "name": name, "pinned": pinned,
                      "latest": meta["info"]["version"],
                      "pinned_requires_python": pinned_meta["info"]["requires_python"],
                      "latest_requires_python": meta["info"]["requires_python"]}), flush=True)
    python = re.search(r"uv python install ([\d.]+)", dockerfile).group(1)
    if python != "3.14.11" or f"uv venv --python {python}" not in dockerfile:
        raise RuntimeError("Serena must use the active-support Python 3.14.11 pin")
    print(json.dumps({"kind": "python", "pinned": python,
                      "source": "uv managed Python; version audit not a binary lock"}), flush=True)


if __name__ == "__main__":
    audit_dotnet()
    audit_python_distribution()
    audit_toolchain_candidates()
    audit_kits()
    audit_bases()
    audit_assets()
    audit_cli_pins()
    audit_junie_rebuild()
    audit_distributions()
    audit_package_versions()
    print("Read-only audit complete; no runtime or publisher signature verification.")
