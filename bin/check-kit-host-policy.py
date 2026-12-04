"""Fail closed before launching kits with newly requested host capabilities."""
import os
import subprocess
import sys


def main():
    agent = sys.argv[1]
    settings = []
    if agent in {"claude", "codex", "opencode", "antigravity"}:
        settings.append("browser.enabled")
    if agent == "codex":
        settings.append("ssh.agentForwardingEnabled")
    for setting in settings:
        try:
            value = subprocess.check_output(
                ["sbx", "settings", "get", setting], text=True, timeout=15,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            sys.exit(f"sbx: cannot verify {setting}; refusing launch")
        if value != "false":
            sys.exit(
                f"sbx: {setting} must be false for the updated {agent} kit. "
                f"Review the host-wide impact before running sbx settings set {setting} false; "
                "restart the daemon after SSH changes. See docs/upgrade-sbx-0.55.md."
            )
    if agent == "antigravity" and os.environ.get("SBX_ACCEPT_ANTIGRAVITY_NETWORK") != "1":
        sys.exit(
            "sbx: updated Antigravity declares HTTP egress to deb.debian.org:80 and dhi.io:80 "
            "and optional ACP. Review the native plan and documentation; "
            "set SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 only if approved."
        )


if __name__ == "__main__":
    main()
