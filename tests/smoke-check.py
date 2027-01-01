#!/usr/bin/env python3
"""Run inside a disposable sandbox: real tooling, Chromium, skills and MCP."""
import json
import os
import pty
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
from urllib.parse import urlsplit


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_lifecycle(stage, marker, token):
    check(stage in ("fresh", "restarted", "recreated"), f"Unknown lifecycle stage: {stage}")
    if stage == "restarted":
        check(marker.is_file() and not marker.is_symlink() and marker.read_text() == token,
              "Sandbox-local marker was lost or changed after restart")
    else:
        check(not marker.exists() and not marker.is_symlink(),
              f"Sandbox-local marker unexpectedly survived into {stage} sandbox")
        marker.write_text(token)
    print(f"smoke-check: sandbox-local marker {stage} passed")


def check_context(agent, workspace, home):
    native = {"claude": ".claude/CLAUDE.md", "codex": ".codex/AGENTS.md",
              "opencode": ".config/opencode/AGENTS.md",
              "antigravity": "AGENTS.md"}
    guidance = [home / native[agent]] if agent in native else list(Path(workspace).parent.glob("*.md"))
    matches = [path for path in guidance if path.is_file() and
               "/usr/share/sandbox/kit/dev/dev-context.md" in path.read_text()]
    check(matches, f"Native common agent context missing at {[str(path) for path in guidance]}")
    print(f"smoke-check: native common agent context at {matches[0]}")


def check_workspace_ignore(workspace):
    check((Path(workspace) / ".sbx-host-ignored/marker").is_file(), "Host ignore fixture missing from workspace")
    for path, label in ((".worktrees/.sbx-ignore-probe", "worktrees"),
                        (".sbx-host-ignored/marker", "host ignore")):
        result = subprocess.run(["git", "-C", str(workspace), "check-ignore", "-q", "--", path],
                                text=True, capture_output=True, timeout=15)
        check(result.returncode == 0, f"Workspace lost {label} decision: {result.stderr}")
    print("smoke-check: workspace Git and host ignore decisions passed")


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, text=True, capture_output=True, timeout=90, **kwargs).stdout


def decode_rpc(raw):
    text = raw.decode()
    if text.lstrip().startswith("{"):
        return json.loads(text)
    for line in text.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:].strip())
    raise RuntimeError("MCP response contains no JSON-RPC message")


def gateway_call(url, headers, method, params, identity, session=None):
    headers = {**headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
        headers["MCP-Protocol-Version"] = "2025-03-26"
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if identity is not None:
        message["id"] = identity
    request = urllib.request.Request(url, json.dumps(message).encode(), headers, method="POST")
    with urllib.request.urlopen(request, timeout=40) as response:
        raw = response.read()
        result = decode_rpc(raw) if raw else {}
        check("error" not in result, f"MCP gateway rejected {method}: {result.get('error')}")
        return result.get("result", {}), response.headers.get("Mcp-Session-Id", session)


def check_gateway(config):
    url = config.get("url") or config.get("serverUrl")
    headers = config.get("http_headers", config.get("headers", {}))
    check(url, "No MCP gateway URL in the agent's effective configuration")
    _, session = gateway_call(url, headers, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "sbx-rewrite-smoke", "version": "1"}}, 1)
    gateway_call(url, headers, "notifications/initialized", {}, None, session)
    result, _ = gateway_call(url, headers, "tools/list", {}, 2, session)
    tools = result.get("tools", [])
    tool = next((item for item in tools if "resolve" in item["name"].lower()
                 and "library" in item["name"].lower()), None)
    check(tool, f"Context7 resolve-library tool not exposed through native gateway: {[t['name'] for t in tools]}")
    result, _ = gateway_call(url, headers, "tools/call", {
        "name": tool["name"], "arguments": {"libraryName": "react", "query": "React official documentation"}}, 3, session)
    check(not result.get("isError") and result.get("content"), "Context7 tool call failed")
    print("smoke-check: Context7 gateway call passed")


def check_serena(command, workspace):
    with tempfile.TemporaryFile() as errors:
        server = subprocess.Popen(command, cwd=workspace, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=errors, text=True, bufsize=1)
        try:
            def request(method, params, identity):
                message = {"jsonrpc": "2.0", "method": method, "params": params}
                if identity is not None:
                    message["id"] = identity
                server.stdin.write(json.dumps(message) + "\n")
                server.stdin.flush()
                if identity is None:
                    return {}
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    readable, _, _ = select.select([server.stdout], [], [], max(0, deadline - time.monotonic()))
                    if not readable:
                        break
                    line = server.stdout.readline()
                    check(line, "Serena stopped before its MCP response")
                    response = json.loads(line)
                    if response.get("id") == identity:
                        check("error" not in response, f"Serena RPC failed: {response.get('error')}")
                        return response["result"]
                raise RuntimeError("Serena MCP response timed out")
            request("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                    "clientInfo": {"name": "sbx-rewrite-smoke", "version": "1"}}, 1)
            request("notifications/initialized", {}, None)
            tools = request("tools/list", {}, 2)["tools"]
            names = sorted(tool["name"] for tool in tools)
            check("find_symbol" in names, f"Serena symbol navigation unavailable; advertised tools: {names}")
            result = request("tools/call", {"name": "find_symbol", "arguments": {
                "name_path_pattern": "smoke_symbol", "relative_path": "main.py"}}, 3)
            # The MCP response must contain the actual symbol record, not an
            # error message which happens to repeat the search string.
            check(not result.get("isError"), "Serena symbol lookup failed")
            records = []
            for item in result.get("content", []):
                if item.get("type") == "text":
                    try:
                        data = json.loads(item["text"])
                    except (KeyError, json.JSONDecodeError):
                        continue
                    if isinstance(data, list):
                        records.extend(data)
                    elif isinstance(data, dict):
                        records.append(data)
            # Serena 2.x can group results by relative file.
            def contains_symbol(value):
                if isinstance(value, dict):
                    return (value.get("name_path") == "smoke_symbol" or
                            value.get("name") == "smoke_symbol" or
                            any(contains_symbol(v) for v in value.values()))
                return isinstance(value, list) and any(contains_symbol(v) for v in value)
            check(contains_symbol(records) or contains_symbol(result.get("structuredContent")),
                  "Serena did not return the mounted project's symbol: " + json.dumps(result)[:3000])
            print("smoke-check: sandbox-local Serena symbol lookup passed")
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def check_junie_gateway():
    """Exercise Junie's actual JVM MCP transport, without making a model request."""
    # Probe JVM inheritance, rather than a version/current launcher pathname. This
    # covers a freshly installed or updated runtime without rewriting vendor files.
    result = subprocess.run(["/opt/sbx-junie-trust/runtime/bin/java", "-XshowSettings:properties", "-version"],
                            check=True, text=True, capture_output=True, timeout=30)
    properties = dict(re.findall(r"^\s+([\w.]+) = (.*)$", result.stderr, re.MULTILINE))
    truststore = "/opt/sbx-dev/java/lib/security/cacerts"
    check(properties.get("javax.net.ssl.trustStore") == truststore and Path(truststore).is_file(),
          "Junie's dedicated truststore is missing or not selected")
    if Path("/usr/local/share/ca-certificates/proxy-ca.crt").is_file():
        run(["/opt/sbx-junie-trust/runtime/bin/keytool", "-list", "-alias", "sbx-proxy",
             "-keystore", truststore, "-storepass", "changeit"])
    http = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    for scheme, address in (("http", http), ("https", os.environ.get("HTTPS_PROXY")
                            or os.environ.get("https_proxy") or http)):
        check(address, f"Native SBX {scheme} proxy is missing")
        proxy = urlsplit(address)
        check(properties.get(f"{scheme}.proxyHost") == proxy.hostname
              and properties.get(f"{scheme}.proxyPort") == str(proxy.port or 80),
              f"Junie's inherited {scheme} JVM settings differ from the SBX runtime proxy")
    logs = Path.home() / ".junie/logs"
    before = set(logs.glob("*.log"))
    master, slave = pty.openpty()
    process = subprocess.Popen(["junie", "--skip-update-check"], stdin=slave, stdout=slave,
                               stderr=slave, start_new_session=True)
    os.close(slave)
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            # Drain the terminal so startup output cannot block the client.
            readable, _, _ = select.select([master], [], [], 0)
            if readable:
                try:
                    os.read(master, 65536)
                except OSError:
                    pass
            content = "\n".join(path.read_text() for path in set(logs.glob("*.log")) - before)
            check("UnknownHostException: mcp-gateway.docker.internal" not in content,
                  "Junie's MCP client bypassed the native SBX proxy")
            if "Connected to MCP server 'mcp-gateway'" in content:
                print("smoke-check: actual Junie MCP gateway initialization passed")
                return
            check(process.poll() is None, "Junie exited before its MCP gateway initialized")
            time.sleep(0.2)
        raise RuntimeError("Junie's MCP gateway initialization timed out")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        os.close(master)


def check_gateway_merge_guard(path, key):
    # Run the installed official hook rather than a copied jq command. This catches
    # a future hook using stdin or another transport that a path guard cannot see.
    hooks = []
    for descriptor in Path("/usr/share/sandbox/kit").glob("*/kit.yaml"):
        if descriptor.parent.name == "dev":
            continue
        kit = json.loads(run(["yq", "-o=json", ".", str(descriptor)]))
        for capability in kit.get("capabilities", []):
            if capability.get("type") != "com.docker.sandbox/lifecycle@1":
                continue
            for hook in capability.get("config", {}).get("startup", []):
                command = hook.get("command", "")
                if "MCP_GATEWAY_URL" in command and path.name in command:
                    hooks.append(hook)
    check(len(hooks) == 1, "Cannot identify the installed official gateway hook; review jq protection")
    import pwd
    hook = hooks[0]
    user = str(hook.get("user", "0"))
    try:
        account = pwd.getpwuid(int(user)) if user.isdecimal() else pwd.getpwnam(user)
    except KeyError:
        raise RuntimeError(f"Installed official gateway hook has an unknown user: {user}") from None
    check(account.pw_uid == os.getuid(),
          f"Gateway hook user {user} differs from smoke user {os.getuid()}; run smoke as the hook user")
    original = path.read_bytes()
    config = json.loads(original)
    gateway = config[key]["mcp-gateway"]
    url = gateway.get("url") or gateway.get("serverUrl")
    authorization = gateway.get("headers", {}).get("Authorization", "")
    check(url and authorization.startswith("Bearer "),
          "Cannot reconstruct native gateway hook environment from the effective configuration")
    token = authorization.removeprefix("Bearer ")
    # SBX exec does not inject the lifecycle-only gateway variables. Recover the
    # native values from the installed config and honor the hook's declared env.
    native = {**os.environ, "MCP_GATEWAY_URL": url, "MCP_SENTINEL_TOKEN_NAME": token}
    base = ("PATH", "HOME", "USER", "TERM", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
            "http_proxy", "https_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR",
            "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS")
    env = {name: native[name] for name in (*base, *hook.get("env", [])) if name in native}
    env.update(HOME=str(Path.home()), USER=account.pw_name)

    def invoke():
        result = subprocess.run(["sh", "-c", hook["command"]], env=env,
                                capture_output=True, text=True, timeout=30)
        # jq may echo config excerpts (including auth headers) in its errors.
        # Report categories and status without publishing raw hook output.
        if "sbx-dev: cannot validate" in result.stderr or "sbx-dev: expected" in result.stderr:
            detail = "protected config validator rejected input"
        elif "jq: parse error:" in result.stderr:
            detail = "jq rejected malformed JSON"
        elif "jq: error" in result.stderr:
            detail = "jq reported an input or filter error"
        else:
            detail = "unrecognized hook failure" if result.stderr else "no stderr diagnostic"
        return result, f"exit {result.returncode}; {detail}"

    try:
        config[key].pop("mcp-gateway")
        config[key]["sbx-smoke-user-server"] = {"command": "sbx-smoke-user-command"}
        path.write_text(json.dumps(config))
        result, diagnostic = invoke()
        check(result.returncode == 0, f"Gateway hook positive control failed ({diagnostic})")
        try:
            merged = json.loads(path.read_text())
        except (ValueError, OSError):
            raise RuntimeError("Gateway hook positive control produced unreadable config") from None
        expected = {**config, key: {**config[key], "mcp-gateway": gateway}}
        check(merged == expected,
              "Gateway hook positive control failed to merge the gateway and preserve user settings")
        for bad in ("{broken", "[]", json.dumps({key: [{"command": "user-server"}]}),
                    json.dumps({key: None})):
            path.write_text(bad)
            result, diagnostic = invoke()
            check(result.returncode != 0 and path.read_text() == bad,
                  f"Installed official gateway hook destroyed malformed MCP configuration ({diagnostic})")
            check("sbx-dev: cannot validate" in result.stderr or "sbx-dev: expected" in result.stderr
                  or (bad == "{broken" and "jq: parse error:" in result.stderr)
                  or (bad == "[]" and "jq: error" in result.stderr
                      and "cannot be multiplied" in result.stderr),
                  f"Gateway hook failed without a config validation diagnostic ({diagnostic})")
    finally:
        path.write_bytes(original)
        path.with_name(path.name + ".tmp").unlink(missing_ok=True)
    print("smoke-check: installed official gateway hook rejects malformed MCP without data loss")


def check_native_identity(workspace, sandbox):
    check(os.environ.get("SANDBOX_NAME") == sandbox, "Native sandbox name mismatch")
    check(bool(os.environ.get("SANDBOX_ID")), "Native sandbox ID missing")
    check(bool(os.environ.get("IS_SANDBOX")), "Native IS_SANDBOX missing")
    native_workspace = os.environ.get("WORKSPACE_DIR")
    check(native_workspace and Path(native_workspace).resolve() == Path(workspace).resolve(),
          "Native workspace path mismatch")
    print("smoke-check: native SBX identity passed")


def check_persistent_cache(stage, sandbox):
    root = Path("/home/agent/.sbx-build-cache")
    check(root.is_dir() and not root.is_symlink() and root.stat().st_uid == os.getuid(),
          "Persistent cache must be a guest-owned directory")
    for key, subdir in (("GOCACHE", "go-build"), ("GOMODCACHE", "go-mod"),
                        ("NPM_CONFIG_CACHE", "npm"), ("UV_CACHE_DIR", "uv"), ("PIP_CACHE_DIR", "pip"),
                        ("NUGET_PACKAGES", "nuget")):
        check(os.environ.get(key) == str(root / subdir), f"Cache environment mismatch: {key}")
    marker = root / ".sbx-smoke-marker"
    if stage == "fresh":
        check(not marker.exists() and not marker.is_symlink(), "Fresh cache unexpectedly contains marker")
        marker.write_text(sandbox)
    else:
        check(marker.is_file() and not marker.is_symlink() and marker.read_text() == sandbox,
              f"Persistent cache did not survive {stage}")
    print(f"smoke-check: persistent cache {stage} passed")


def check_java(enabled, stage):
    root = Path("/opt/sbx-java")
    for old in ("/opt/sbx-dev/java/bin/javac", "/opt/sbx-dev/maven", "/opt/sbx-dev/gradle-9.9.4"):
        check(not Path(old).exists(), f"Legacy shared project Java artifact remains: {old}")
    if not enabled:
        check(not root.exists(), "Optional project Java present without SBX_JAVA=1")
        print("smoke-check: no shared project Java SDK (vendor runtimes allowed)")
        return
    check(os.environ.get("JAVA_HOME") == str(root / "jdk"), "Wrong project JAVA_HOME")
    for tool in ("java", "javac", "jar", "keytool", "mvn", "gradle"):
        resolved = shutil.which(tool)
        check(resolved and Path(resolved).resolve() == (root / "bin" / tool).resolve(),
              f"Wrong project Java executable: {tool} ({resolved})")
    check(re.match(r"(?:openjdk|java) 25(?:[. ]|$)", run(["java", "--version"])), "Java 25 required")
    check(re.match(r"javac 25(?:[. ]|$)", run(["javac", "--version"])), "javac 25 required")
    check("3.10.3" in run(["mvn", "--version"]), "Maven pin mismatch")
    check("Gradle 9.9.4" in run(["gradle", "--version"]), "Gradle pin mismatch")
    if Path("/usr/local/share/ca-certificates/proxy-ca.crt").is_file():
        run(["keytool", "-list", "-alias", "sbx-proxy", "-keystore",
             str(root / "jdk/lib/security/cacerts"), "-storepass", "changeit"])
    if stage == "fresh":
        with tempfile.TemporaryDirectory(prefix="sbx-java-smoke-") as tmp:
            (Path(tmp) / "Smoke.java").write_text(
                "class Smoke { public static void main(String[] args) { System.out.println(42); } }")
            run(["javac", "Smoke.java"], cwd=tmp)
            check(run(["java", "-cp", tmp, "Smoke"], cwd=tmp).strip() == "42", "Java compile/run failed")
    print("smoke-check: optional Java SDK, Maven, Gradle and proxy CA passed")


def check_dotnet(stage):
    check(run(["dotnet", "--version"]).strip() == "10.0.405", "Expected .NET 10 SDK pin")
    if stage != "fresh":
        return
    with tempfile.TemporaryDirectory(prefix="sbx-dotnet-smoke-") as tmp:
        run(["dotnet", "new", "xunit", "--framework", "net10.0", "--no-restore", "--output", tmp])
        run(["dotnet", "restore", "--source", "https://api.nuget.org/v3/index.json"], cwd=tmp)
        run(["dotnet", "build", "--no-restore"], cwd=tmp)
        run(["dotnet", "test", "--no-build", "--no-restore"], cwd=tmp)
    print("smoke-check: .NET restore, build and test passed")


def check_cli_versions():
    root = Path("/opt/sbx-dev")
    pins = json.loads((root / "cli-pins.json").read_text())
    git_version = "git version " + pins["git"]["version"]
    expected_exec = str(root / "git/libexec/git-core")
    # Bare commands matter because agents invoke Git/LFS/gh without an absolute path.
    for command in ("git", "git-lfs", "gh"):
        resolved = shutil.which(command)
        check(resolved, f"Missing tool: {command}")
        print(f"smoke-check: PATH {command}={resolved}", flush=True)
    check(run(["git", "--version"]).strip() == git_version, "PATH Git pin mismatch")
    check(run(["git", "--exec-path"]).strip() == expected_exec, "PATH Git helper path mismatch")
    check(Path(expected_exec, "git-remote-https").is_file(), "Missing Git HTTPS helper")
    versions = {name: item["version"] for name, item in pins["tools"].items()}
    check(run(["git-lfs", "version"]).split()[0] == "git-lfs/" + versions["git-lfs"],
          "PATH Git LFS pin mismatch")
    check(run(["git", "lfs", "version"]).split()[0] == "git-lfs/" + versions["git-lfs"],
          "Git subcommand resolves wrong LFS version")
    check(run(["gh", "--version"]).split()[2] == versions["gh"], "PATH GitHub CLI pin mismatch")
    commands = {
        "jq": (["--version"], "jq-" + versions["jq"]),
        "fd": (["--version"], "fd " + versions["fd"]),
        "fzf": (["--version"], versions["fzf"]),
        "shellcheck": (["--version"], "version: " + versions["shellcheck"]),
        "shfmt": (["--version"], "v" + versions["shfmt"]),
        "just": (["--version"], "just " + versions["just"]),
    }
    for name, (args, version) in commands.items():
        # A vendor-owned path is deliberately not overwritten by installation.
        result = run([str(root / "bin" / name), *args])
        check(version in result, f"Shared {name} pin mismatch")
        print(f"smoke-check: shared {name} {version}; PATH={shutil.which(name)}", flush=True)
    for argv in (["curl", "--version"], ["ssh", "-V"], ["openssl", "version"]):
        if shutil.which(argv[0]):
            output = subprocess.run(argv, check=True, text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=30).stdout
            print(f"smoke-check: {output.splitlines()[0]}", flush=True)


def main():
    agent, workspace, gamedev, godot, java_enabled, dotnet_enabled, cache_enabled, stage, sandbox = sys.argv[1:]
    check_native_identity(workspace, sandbox)
    check_java(java_enabled == "1", stage)
    if cache_enabled == "1":
        check_persistent_cache(stage, sandbox)
    if dotnet_enabled == "1":
        check_dotnet(stage)
    for kit, enabled in (("gamedev", gamedev), ("godot", godot)):
        if enabled == "1":
            subprocess.run(["sh", f"/opt/sbx-{kit}/smoke.sh"], check=True, timeout=180)
    os.chdir(workspace)
    check_lifecycle(stage, Path.home() / ".sbx-smoke-lifecycle", sandbox)
    check_workspace_ignore(workspace)
    if agent == "claude" and os.environ.get("CLAUDE_CODE_USE_VERTEX") == "1":
        check(os.environ.get("CLAUDE_CODE_SKIP_VERTEX_AUTH") == "1", "Vertex must use host authentication")
        check(not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"), "Unexpected sandbox ADC override")
        check(not (Path.home() / ".config/gcloud/application_default_credentials.json").exists(),
              "ADC must remain host-only")
        check(re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]+", os.environ.get("ANTHROPIC_AUTH_TOKEN", "")),
              "Vertex environment must contain only the native placeholder")
        print("smoke-check: host-only Vertex authentication and placeholder passed")
    command_name = "agy" if agent == "antigravity" else agent
    for tool in (command_name, "git", "gh", "curl", "wget", "ssh", "rg", "fd", "jq", "yq", "fzf",
                 "make", "just", "shellcheck", "shfmt", "docker", "node", "npm", "corepack", "pnpm", "bun", "bunx",
                 "python3", "uv", "uvx", "go", "gopls", "goimports", "golangci-lint", "staticcheck", "govulncheck",
                 "dlv", "playwright-cli", "psql", "sqlite3", "redis-cli", "serena"):
        check(shutil.which(tool), f"Missing tool: {tool}")
    check_cli_versions()
    # Report loader failures for Node without printing environment or secrets.
    for node_command in ("/opt/sbx-dev/bin/node26", "node", "npm"):
        result = subprocess.run([node_command, "--version"], text=True, capture_output=True, timeout=30)
        resolved = shutil.which(node_command)
        print(f"smoke-check: {node_command} ({resolved} -> {Path(resolved).resolve() if resolved else None}): "
              f"exit={result.returncode}, version={result.stdout.strip()!r}", flush=True)
        check(result.returncode == 0, f"{node_command} failed: {result.stderr.strip()[:1000]}")
    for argv in (("python3", "--version"), ("uv", "--version"),
                 ("uvx", "--version"), ("go", "version"),
                 ("docker", "compose", "version"),
                 (command_name, "--help")):
        run(argv)
    # Explicit project toolchains coexist with vendor runtimes.
    check(run(["node26", "--version"]).strip() == "v26.15.1", "Node 26 pin mismatch")
    run(["npm26", "--version"])
    check(run(["bun", "--version"]).strip() == "1.5.0", "Bun pin mismatch")
    run(["bun", "-e", "if (1 + 1 !== 2) process.exit(1)"])
    with tempfile.TemporaryDirectory(prefix="sbx-pnpm-smoke-") as tmp:
        check(run(["pnpm12", "--version"], cwd=tmp).strip() == "12.31.0", "pnpm pin mismatch")
        (Path(tmp) / "package.json").write_text(json.dumps({"name": "sbx-pnpm-check", "version": "1.0.0", "private": True}))
        check(run(["pnpm12", "--version"], cwd=tmp).strip() == "12.31.0",
              "Expected installed pnpm version")
        run(["pnpm12", "install", "--offline", "--ignore-scripts"], cwd=tmp)
        check(run(["pnpm12", "--version"], cwd=tmp).strip() == "12.31.0",
              "pnpm version changed after install")
    # Official workloads may put their own Corepack ahead of the shared mixin.
    # Check the exact exported project tool, not the vendor's PATH selection.
    shared_corepack = "/opt/sbx-dev/bin/corepack"
    corepack_version = run([shared_corepack, "--version"]).strip()
    print(f"smoke-check: shared Corepack {corepack_version}; PATH corepack={shutil.which('corepack')}")
    check(corepack_version == "0.37.0",
          f"Corepack pin mismatch at {shared_corepack}: expected 0.37.0, got {corepack_version!r}")
    check(run(["go127", "version"]).split()[2] == "go1.27.5", "Go pin mismatch")
    check(run(["python3.15", "--version"]).strip() == "Python 3.15.3", "Python 3.15 pin mismatch")
    run(["python3.15", "-c", "import ssl, sqlite3, venv"])
    check(run(["/opt/sbx-dev/serena/bin/python", "--version"]).strip() == "Python 3.14.11",
          "Serena requires the pinned active-support Python 3.14.11")
    # Exercise the workload's distro rg, including on 16 KiB ARM64 kernels.
    run(["getconf", "PAGE_SIZE"])
    check(shutil.which("rg") == "/usr/bin/rg",
          f"Expected workload ripgrep: {shutil.which('rg')}")
    check(not Path("/opt/sbx-dev/bin/rg").exists() and not Path("/opt/sbx-dev/libexec/rg").exists(),
          "Shared mixin must not duplicate workload ripgrep")
    run(["rg", "--version"])
    run(["rg", "--files"])
    browser = '/opt/sbx-dev/npm/lib/node_modules/@playwright/cli/node_modules/playwright'
    run(["node", "-e", """
const {chromium} = require(process.argv[1]);
(async () => { const browser = await chromium.launch({headless:true});
try { const page=await browser.newPage(); await page.setContent('<h1>SBX Chromium</h1>');
if(await page.textContent('h1') !== 'SBX Chromium') throw Error('Browser DOM check failed');
} finally { await browser.close(); } })().catch(e=>{console.error(e);process.exit(1)});
""", browser], env={**os.environ, "LD_LIBRARY_PATH": "/opt/sbx-dev/lib", "FONTCONFIG_FILE": "/opt/sbx-dev/fonts.conf"})
    home = Path.home()
    if agent == "claude":
        settings = json.loads((home / '.claude/settings.json').read_text())
        status = settings.get('statusLine', {})
        check(status.get('command') == 'python3 /opt/sbx-dev/claude-statusline.py',
              'Claude status line is not configured')
        rendered = subprocess.run(['python3', '/opt/sbx-dev/claude-statusline.py'],
            input=json.dumps({'model': {'display_name': 'Smoke'}, 'context_window': {
                'used_percentage': 20, 'context_window_size': 200000,
                'current_usage': {'input_tokens': 1000, 'cache_creation_input_tokens': 2000,
                                  'cache_read_input_tokens': 37000}}}),
            text=True, capture_output=True, check=True).stdout
        check('Smoke | context 40,000/200,000 tokens | 20%' in rendered, 'Claude status rendering failed')
    elif agent == 'codex':
        settings = tomllib.loads((home / '.codex/config.toml').read_text())
        check(settings.get('tui', {}).get('status_line') ==
              ['model-with-reasoning', 'context-used', 'used-tokens', 'context-window-size'],
              'Codex status line is not configured')
    if agent == "antigravity":
        for directory in (home / ".gemini", home / ".gemini/config"):
            check(directory.stat().st_uid == os.getuid(), f"Antigravity config ancestor not agent-owned: {directory}")
            with tempfile.TemporaryFile(dir=directory):
                pass
    paths = {
        "claude": (".claude.json", "mcpServers", ".claude/skills"),
        "codex": (".codex/config.toml", "mcp_servers", ".agents/skills"),
        "opencode": (".config/opencode/opencode.json", "mcp", ".config/opencode/skills"),
        "antigravity": (".gemini/config/mcp_config.json", "mcpServers", ".gemini/config/skills"),
        "junie": (".junie/mcp/mcp.json", "mcpServers", ".junie/skills"),
        "copilot": (".copilot/mcp-config.json", "mcpServers", ".copilot/skills"),
    }
    relative, key, skills = paths[agent]
    content = (home / relative).read_text()
    config = (tomllib.loads(content) if agent == "codex" else json.loads(content))[key]
    server = config["serena"]
    if agent in ("antigravity", "opencode"):
        check_gateway_merge_guard(home / relative, key)
    command = server["command"]
    command = command if isinstance(command, list) else [command, *server["args"]]
    check(command[0] == "serena", "Serena must run as sandbox-local stdio")
    check(command[-2:] == ["--agent-interface", "tools"], "Serena must expose the configured MCP tools interface")
    for name in ("using-superpowers", "caveman", "playwright-cli"):
        matches = list((home / skills).glob(f"**/{name}/SKILL.md"))
        check(matches, f"Native shared skill missing: {name}")
        try:
            descriptor = os.open(matches[0], os.O_WRONLY)
        except OSError:
            pass
        else:
            os.close(descriptor)
            raise RuntimeError(f"Shared skill is writable: {name}")
    check_context(agent, workspace, home)
    print("smoke-check: tooling, Chromium, read-only native skills and context passed")
    check_serena(command, workspace)
    check_gateway(config["mcp-gateway"])
    if agent == "junie":
        check_junie_gateway()


if __name__ == "__main__":
    main()
