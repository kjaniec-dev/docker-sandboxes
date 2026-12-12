#!/usr/bin/env python3
"""Host-only SBX 0.56 utilities. No automatic policy or credential changes."""
import argparse
import ipaddress
import json
import re
import subprocess
import sys
from pathlib import Path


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
            ["sbx", "--no-input", *args], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60, check=False,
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
        raise Failure("SBX 0.56.0+ required")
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
