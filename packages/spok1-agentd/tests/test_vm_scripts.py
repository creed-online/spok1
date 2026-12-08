"""Text checks on the VM setup files (no shell runs): the HQ part of root-setup.sh."""

from __future__ import annotations

from pathlib import Path

VM = Path(__file__).resolve().parents[3] / "vm"
SETUP = (VM / "root-setup.sh").read_text(encoding="utf-8")
UNIT = (VM / "systemd" / "spok1-web.service").read_text(encoding="utf-8")


def test_never_public() -> None:
    assert "tailscale funnel" not in SETUP
    assert "tailscale serve --bg --https=443 http://127.0.0.1:8090" in SETUP


def test_transcript_acl_is_read_only_and_narrow() -> None:
    assert "setfacl -R -d -m u:spok1d:rX /home/spok1/.claude/projects" in SETUP
    assert "setfacl -R -m u:spok1d:rX /home/spok1/.claude/projects" in SETUP
    assert "setfacl -m u:spok1d:--x /home/spok1 /home/spok1/.claude\n" in SETUP
    # no ACL (or anything else) aimed at the login file
    assert "credentials" not in "\n".join(ln for ln in SETUP.splitlines() if "setfacl" in ln)
    assert "-R -m u:spok1d:rX /home/spok1/.claude\n" not in SETUP


def test_web_env_never_overwritten() -> None:
    assert "if [ ! -f /etc/spok1/web.env ]" in SETUP
    assert "chown root:spok1d /etc/spok1/web.env && chmod 0640" in SETUP
    assert "SPOK1_WEB_OWNER=" in SETUP


def test_unit_file() -> None:
    assert "User=spok1d" in UNIT and "MemoryMax=150M" in UNIT
    assert "EnvironmentFile=/etc/spok1/web.env" in UNIT
    assert "ExecStart=/opt/spok1/venv/bin/spok1-web" in UNIT
    assert "agentd.service" in UNIT
    assert "NoNewPrivileges=yes" in UNIT


def test_unit_enabled_only_if_installed() -> None:
    assert "if [ -x $BASE/venv/bin/spok1-web ]" in SETUP


def test_unit_hardening() -> None:
    for line in (
        "CapabilityBoundingSet=",
        "PrivateDevices=yes",
        "ProtectKernelModules=yes",
        "ProtectKernelLogs=yes",
        "ProtectKernelTunables=yes",
        "ProtectControlGroups=yes",
        "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
        "IPAddressDeny=any",
        "IPAddressAllow=localhost",
        "RestrictNamespaces=yes",
        "LockPersonality=yes",
        "SystemCallArchitectures=native",
        "UMask=0077",
        "RestartPreventExitStatus=2",
    ):
        assert line in UNIT.splitlines(), line
    assert "\nCapabilityBoundingSet=\n" in UNIT  # empty: no capabilities at all
    inaccessible = next(ln for ln in UNIT.splitlines() if ln.startswith("InaccessiblePaths="))
    for path in (
        "/etc/spok1/agentd.env",
        "/var/lib/spok1d/backups",
        "/var/spool/spok1",
        "/var/lib/spok1-approvals",
    ):
        assert f"-{path}" in inaccessible, path  # "-": the unit still starts if it is missing
    # not set on purpose (it can break reading our own /proc for memory stats)
    assert not any(ln.startswith("ProtectProc=") for ln in UNIT.splitlines())


def test_acl_has_explicit_mask_and_owner_check() -> None:
    assert "setfacl -R -m m::rX /home/spok1/.claude/projects" in SETUP
    assert "setfacl -R -d -m m::rX /home/spok1/.claude/projects" in SETUP
    assert "sudo -u spok1d head -c1" in SETUP


def test_web_not_started_while_owner_empty() -> None:
    assert "grep -Eq '^SPOK1_WEB_OWNER=[^[:space:]]+' /etc/spok1/web.env" in SETUP
    assert "set SPOK1_WEB_OWNER in /etc/spok1/web.env, then: sudo systemctl restart" in SETUP
    start = SETUP.index("grep -Eq '^SPOK1_WEB_OWNER")
    assert start < SETUP.index("systemctl restart spok1-web.service")
