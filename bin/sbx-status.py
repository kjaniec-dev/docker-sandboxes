#!/usr/bin/env python3
"""Host-only SBX 0.57+ utilities. No automatic policy or credential changes."""
import argparse
import ipaddress
import json
import re
import subprocess
import sys
from pathlib import Path

from host_tools import executable


class Failure(Exception):
    pass


def name(value):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,255}", value):
        raise argparse.ArgumentTypeError("expected an explicit SBX name or ID")
    return value


def port(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a TCP port number") from exc
    if not 1 <= number <= 65535 or number == 9418:
        raise argparse.ArgumentTypeError("invalid or protected port")
    return str(number)


def native(*args):
    try:
        result = subprocess.run(
            [executable("sbx"), "--no-input", *args], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure("SBX unavailable or timed out") from exc
    if result.returncode:
        # Daemon errors may include private URLs, headers and paths.
        raise Failure(f"{' '.join(args[:2])}: SBX exit {result.returncode}")
    return result.stdout


def structured(*args):
    try:
        return json.loads(native(*args))
    except ValueError as exc:
        raise Failure("invalid native SBX JSON") from exc


def rows(value):
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise Failure("unexpected SBX list schema")
    return value


def select(row, fields):
    return {key: row[key] for key in fields
            if key in row and isinstance(row[key], (str, int, bool))}


def inventory():
    values = rows(structured("ls", "--json"))
    if not all(isinstance(row.get("name"), str) for row in values):
        raise Failure("invalid sandbox inventory")
    return values


def ports(sandbox):
    values = rows(structured("port", "ls", sandbox, "--format", "json"))
    output = []
    for row in values:
        item = select(row, ("host_ip", "host_port", "sandbox_port", "protocol"))
        try:
            address = ipaddress.ip_address(item["host_ip"])
            host_port = int(item["host_port"])
            sandbox_port = int(item["sandbox_port"])
            if not (1 <= host_port <= 65535 and 1 <= sandbox_port <= 65535):
                raise ValueError("invalid port")
            item["loopback"] = address.is_loopback
            if address.is_loopback and str(item.get("protocol", "")).startswith("tcp"):
                host = f"[{address}]" if address.version == 6 else str(address)
                item["local_http_url"] = f"http://{host}:{host_port}"
        except (KeyError, TypeError, ValueError):
            item["loopback"] = None
        output.append(item)
    return output


def volumes(sandbox):
    return [select(row, ("name", "id", "path", "mount_path", "size", "mode", "mounted"))
            for row in rows(structured("volume", "ls", "--sandbox", sandbox, "--json"))]


def remove_volume(sandbox, volume, confirm):
    if confirm != sandbox:
        raise Failure("confirmation must match the exact sandbox name")
    if any(row["name"] == sandbox or row.get("id") == sandbox for row in inventory()):
        raise Failure("remove the sandbox deliberately before deleting retained storage")
    listed = native("volume", "ls", "--sandbox", sandbox, "--quiet").splitlines()
    if volume not in listed:
        raise Failure("volume not listed for this sandbox")
    # Repeat inventory check before mutation; never use force or wildcard removal.
    if any(row["name"] == sandbox or row.get("id") == sandbox for row in inventory()):
        raise Failure("sandbox reappeared; refusing removal")
    result = rows(structured("volume", "rm", volume, "--json"))
    if (len(result) != 1 or result[0].get("action") != "removed"
            or result[0].get("error") or result[0].get("name") != volume):
        raise Failure("native removal did not report exact success")
    return {"sandbox": sandbox, "volume": volume, "removed": True}


def identity(sandbox):
    # Explicit command only: exec may start a stopped sandbox.
    keys = ("SANDBOX_ID", "SANDBOX_NAME", "WORKSPACE_DIR", "IS_SANDBOX")
    values = native("exec", "--no-progress", sandbox, "printenv", *keys).splitlines()
    if len(values) != len(keys) or not all(values[:2]) or values[1] != sandbox:
        raise Failure("missing or inconsistent native sandbox identity (use exact name)")
    return dict(zip(keys, values, strict=True))


def version():
    value = structured("version", "--json")
    if not isinstance(value, dict) or not isinstance(value.get("client"), dict):
        raise Failure("unexpected version document")
    client = value["client"].get("version")
    check = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("check-sbx-version.py"))],
        input=json.dumps(value), text=True, capture_output=True, check=False,
    )
    if check.returncode:
        raise Failure("SBX 0.57.0+ required")
    server = value.get("server")
    return {"client": client, "server": select(server, ("version", "state"))
            if isinstance(server, dict) else {}}


def status(sandbox):
    result = {"version": version(), "sandbox": sandbox}
    matched = [row for row in inventory() if row["name"] == sandbox]
    if len(matched) != 1:
        raise Failure("exact sandbox name not found")
    result["inventory"] = select(matched[0], ("name", "id", "state", "status", "detached"))
    result["ports"] = ports(sandbox)
    result["volumes"] = volumes(sandbox)
    # Inspect can contain host paths, credentials metadata and arbitrary kit data.
    # Record whether native inspect works; do not dump its contents to a status feed.
    inspected = structured("inspect", sandbox, "--format", "json")
    if not isinstance(inspected, (dict, list)):
        raise Failure("unexpected inspect document")
    result["inspect_available"] = True
    return result



# The native disk command's default table is a summary (its JSON/YAML forms also
# contain detailed per-resource data). Copy only recognized summary columns and
# values; never emit arbitrary native output or guess a missing measurement.
DISK_TYPES = {
    "images": "images", "containers": "containers", "local volumes": "volumes",
    "volumes": "volumes", "managed volumes": "volumes", "kit cache": "kit_registry_cache",
    "kit registry cache": "kit_registry_cache",
}
DISK_COUNT = r"(?:[0-9]+|unknown|n/a|[-—])"
DISK_SIZE = r"(?:[0-9]+(?:\.[0-9]+)?\s*(?:B|[KMGTPE]i?B)|unknown|n/a|[-—])"
DISK_ROW = re.compile(
    rf"^\s*({'|'.join(DISK_TYPES)})\s+({DISK_COUNT})\s+({DISK_COUNT})\s+"
    rf"({DISK_SIZE})\s+({DISK_SIZE}(?:\s*\([0-9]+(?:\.[0-9]+)?%\))?)\s*$",
    re.IGNORECASE,
)
SAFE_TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,255}")
STATES = {"running", "running (not responding)", "starting", "stopping", "stopped",
          "created", "paused", "exited", "failed", "dead", "unknown", "error", "removing"}
KIT_REPO = r"(?:docker\.io/)?sbx/[a-z0-9][a-z0-9._-]*"
KIT_VERSION = r"[vV]?[0-9]+(?:\.[0-9]+){1,3}(?:[-+][a-zA-Z0-9.-]+)?"
KIT_DIGEST = r"sha256:[0-9a-f]{64}"
KIT_REF = re.compile(rf"{KIT_REPO}(?::{KIT_VERSION}|@{KIT_DIGEST})")


def disk_usage():
    report = {"status": "unavailable", "resources": {}, "source": "sbx df --format table",
              "note": "Reclaimable estimates are not guaranteed savings; host mounts, logs and other caches are excluded."}
    try:
        output = native("df", "--format", "table")
    except Failure:
        return report
    # Require the actual summary header; don't interpret similarly formatted
    # lines in unrelated output. Additional detail columns aren't consumed.
    if not any(line.strip().split() == ["TYPE", "TOTAL", "ACTIVE", "SIZE", "RECLAIMABLE"]
               for line in output.splitlines()):
        return report
    resources = report["resources"]
    for line in output.splitlines():
        match = DISK_ROW.fullmatch(line)
        if match:
            label, total, active, size, reclaimable = match.groups()
            key = DISK_TYPES[label.lower()]
            resources[key] = {"total": total, "active": active, "size": size, "reclaimable": reclaimable}
    if resources:
        report["status"] = "available" if len(resources) == 4 else "partial"
    return report


def inventory_item(row):
    result = {}
    for key in ("name", "id", "agent"):
        value = row.get(key)
        if isinstance(value, str) and SAFE_TOKEN.fullmatch(value):
            result[key] = value
    for key in ("state", "status"):
        value = row.get(key)
        if isinstance(value, str):
            result[key] = value.lower() if value.lower() in STATES else "unknown"
    for key in ("cpus", "memory", "memory_bytes"):
        value = row.get(key)
        if type(value) is int and value >= 0:
            result[key] = value
    if type(row.get("detached")) is bool:
        result["detached"] = row["detached"]
    return result


def declared_kits():
    """Report literal official OCI pins in this checkout, not installed versions."""
    root = Path(__file__).resolve().parents[1]
    result = []
    # Match the existing literal pin syntax only (no YAML evaluation, no project
    # configuration files, no registry lookups or kit inspection/builds).
    for path in sorted((root / "env").glob("*/*.sbxenv.yaml")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        for index, line in enumerate(lines):
            match = re.fullmatch(rf"\s+-\s+({KIT_REPO}@{KIT_DIGEST})\s*", line)
            if not match:
                continue
            item = {"environment": path.relative_to(root).as_posix(), "reference": match[1]}
            if index and lines[index - 1].lstrip().startswith("# Official "):
                version = re.search(rf"\b({KIT_VERSION})(?=,|\s|$)", lines[index - 1])
                if version:
                    item["documented_version"] = version[1]
            result.append(item)
    return result


def effective_kits(sandbox):
    result = {"status": "unavailable", "references": []}
    try:
        inspected = structured("inspect", sandbox, "--format", "json")
    except Failure:
        return result
    # Native inspect is documented to report kits, but internal schema can
    # change. Only copy recognized official OCI references (never local kit
    # paths, arbitrary URLs, environment, credentials, mounts, or logs).
    if isinstance(inspected, list) and len(inspected) == 1:
        inspected = inspected[0]
    kits = inspected.get("kits") if isinstance(inspected, dict) else None
    if not isinstance(kits, list):
        return result
    for kit in kits:
        reference = kit if isinstance(kit, str) else (
            kit.get("reference") or kit.get("source") if isinstance(kit, dict) else None
        )
        if not isinstance(reference, str) or not KIT_REF.fullmatch(reference):
            continue
        item = {"reference": reference}
        if isinstance(kit, dict):
            version = kit.get("version")
            if isinstance(version, str) and re.fullmatch(KIT_VERSION, version):
                item["version"] = version
            digest = kit.get("digest")
            if isinstance(digest, str) and re.fullmatch(KIT_DIGEST, digest):
                item["digest"] = digest
        result["references"].append(item)
    if result["references"]:
        result["status"] = "available" if len(result["references"]) == len(kits) else "partial"
    return result


def prune_candidates(*args, sandbox_names=False):
    result = {"status": "unavailable", "candidate_count": None, "candidates": []}
    try:
        # Do not let callers select a write operation, flags or broad filters.
        values = structured(*args, "--dry-run", "--format", "json")
        if isinstance(values, dict):
            values = values.get("candidates")
        values = rows(values)
    except Failure:
        return result
    for row in values:
        item = {}
        if sandbox_names:
            value = row.get("name")
            if isinstance(value, str) and SAFE_TOKEN.fullmatch(value):
                item["name"] = value
        else:
            for key in ("id", "digest", "reference"):
                value = row.get(key)
                if isinstance(value, str) and (re.fullmatch(KIT_DIGEST, value) or KIT_REF.fullmatch(value)):
                    item[key] = value
        if item:
            result["candidates"].append(item)
    result["candidate_count"] = len(values)
    result["status"] = "available" if len(result["candidates"]) == len(values) else "partial"
    return result


def prune_preview():
    return {"sandboxes": prune_candidates("prune", sandbox_names=True),
            "templates": prune_candidates("template", "prune"),
            "note": "Native dry runs only; candidates and reclaimable estimates can change. Nothing removed."}


def overview(*, include_kits=False, include_preview=False):
    result = {"version": version(), "sandboxes": [], "declared_kits": declared_kits(),
              "effective_kits": {"status": "unavailable (use --kits to inspect)"}}
    result["sandboxes"] = [inventory_item(row) for row in inventory()]
    if include_kits:
        result["effective_kits"] = {"status": "per-sandbox", "sandboxes": [
            {"name": row["name"], **effective_kits(row["name"])}
            for row in result["sandboxes"] if "name" in row
        ]}
    result["disk"] = disk_usage()
    if include_preview:
        result["prune_preview"] = prune_preview()
    return result


def doctor():
    report = {"version": version(), "settings": {}}
    for key in ("browser.enabled", "ssh.agentForwardingEnabled"):
        value = native("settings", "get", key).strip()
        report["settings"][key] = value if value in ("true", "false") else "unknown"
    plaintext = native("settings", "get", "secret.allowPlaintextHTTP").strip()
    report["settings"]["secret.allowPlaintextHTTP"] = (
        plaintext if plaintext in ("none", "localhost", "all") else "unknown"
    )
    # No --upload; only locally generated diagnostic data. Avoid raw logs.
    diagnostic = structured("diagnose", "--format", "json")
    if not isinstance(diagnostic, (dict, list)):
        raise Failure("unexpected diagnostic document")
    report["diagnostics_available"] = True
    report["host_access_disabled"] = all(
        report["settings"][key] == "false" for key in ("browser.enabled", "ssh.agentForwardingEnabled")
    )
    report["https_only"] = plaintext == "none"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("status", "identity", "ports", "volumes"):
        sub = subs.add_parser(command)
        sub.add_argument("sandbox", type=name)
    subs.add_parser("doctor")
    overview_parser = subs.add_parser("overview", help="read-only local inventory, declared kit pins and disk summary")
    overview_parser.add_argument("--kits", action="store_true", help="inspect each sandbox for reported official kit references")
    overview_parser.add_argument("--preview", action="store_true", help="include native dry-run cleanup candidates")
    for command in ("publish", "unpublish"):
        sub = subs.add_parser(command)
        sub.add_argument("sandbox", type=name)
        sub.add_argument("port", type=port)
    sub = subs.add_parser("volume-remove")
    sub.add_argument("sandbox", type=name)
    sub.add_argument("volume", type=name)
    sub.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = status(args.sandbox)
        elif args.command == "doctor":
            result = doctor()
        elif args.command == "overview":
            result = overview(include_kits=args.kits, include_preview=args.preview)
        else:
            version()
            if args.command == "identity":
                result = identity(args.sandbox)
            elif args.command == "ports":
                result = ports(args.sandbox)
            elif args.command == "volumes":
                result = volumes(args.sandbox)
            elif args.command == "volume-remove":
                result = remove_volume(args.sandbox, args.volume, args.confirm)
            else:
                # The native CLI's bare port syntax is ephemeral loopback TCP.
                # Never accept a host IP, fixed host port, range or arbitrary flag.
                native("port", args.command, args.sandbox, args.port)
                result = ports(args.sandbox)
        print(json.dumps(result, indent=2, sort_keys=True))
    except Failure as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
