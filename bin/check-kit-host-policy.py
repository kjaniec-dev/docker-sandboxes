"""Fail closed before launching kits with newly requested host capabilities."""
import os
import subprocess
import sys

from host_tools import executable


def main():
    agent = sys.argv[1]
    settings = [("secret.allowPlaintextHTTP", "none")]
    if agent in {"claude", "codex", "opencode", "antigravity"}:
        settings.append(("browser.enabled", "false"))
    if agent == "codex":
        settings.append(("ssh.agentForwardingEnabled", "false"))
    for setting, required in settings:
        try:
            value = subprocess.check_output(
                [executable("sbx"), "settings", "get", setting], text=True, timeout=15,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            sys.exit(f"sbx: cannot verify {setting}; refusing launch")
        if value != required:
            sys.exit(
                f"sbx: {setting} must be {required} for the updated {agent} kit. "
                f"Review the host-wide impact before running sbx settings set {setting} {required}; "
                "restart the daemon after SSH changes. See docs/upgrade-sbx-0.56.md."
            )
    if agent == "antigravity" and os.environ.get("SBX_ACCEPT_ANTIGRAVITY_NETWORK") != "1":
        sys.exit(
            "sbx: updated Antigravity declares HTTP egress to deb.debian.org:80 and dhi.io:80 "
            "and optional ACP. Review the native plan and documentation; "
            "set SBX_ACCEPT_ANTIGRAVITY_NETWORK=1 only if approved."
        )


if __name__ == "__main__":
    main()
