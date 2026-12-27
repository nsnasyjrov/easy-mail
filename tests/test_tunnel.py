from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_configure_existing_profile_preserves_tunnel_and_retargets_gateway(tmp_path):
    profile = tmp_path / "easy-mail-outbound.yaml"
    profile.write_text(
        "config_version: 1\n"
        "control_plane:\n"
        "  tunnel_id: tunnel_synthetic\n"
        "  api_key: env:CONTROL_PLANE_API_KEY\n"
        "mcp:\n"
        "  commands:\n"
        "    - channel: main\n"
        "      command: C:/old/easy-mail.exe serve --transport stdio\n",
        encoding="utf-8",
    )
    gateway = tmp_path / "new path" / "easy-mail.exe"
    gateway.parent.mkdir()
    gateway.touch()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "easy_mail.cli",
            "tunnel",
            "configure",
            "--profile",
            str(profile),
            "--gateway",
            str(gateway),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    configured = profile.read_text(encoding="utf-8")
    assert "tunnel_synthetic" in configured
    assert "env:CONTROL_PLANE_API_KEY" in configured
    assert "new path/easy-mail.exe" in configured
    assert len(list(tmp_path.glob("*.bak"))) == 1
    repeated = subprocess.run(
        [
            sys.executable,
            "-m",
            "easy_mail.cli",
            "tunnel",
            "configure",
            "--profile",
            str(profile),
            "--gateway",
            str(gateway),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert repeated.returncode == 0, repeated.stderr
    assert len(list(tmp_path.glob("*.bak"))) == 1


def test_tunnel_process_logs_never_include_child_payload_or_key(tmp_path):
    from easy_mail.tunnel import run_tunnel

    gateway = tmp_path / ".venv" / "Scripts" / "easy-mail.exe"
    gateway.parent.mkdir(parents=True)
    gateway.touch()
    profile = tmp_path / "easy-mail-outbound.yaml"
    profile.write_text(
        "control_plane:\n  tunnel_id: tunnel_synthetic\n  api_key: env:CONTROL_PLANE_API_KEY\n"
        "mcp:\n  commands:\n    - channel: main\n"
        "      command: C:/old/easy-mail.exe serve --transport stdio\n",
        encoding="utf-8",
    )
    from easy_mail.tunnel import configure_profile

    configure_profile(profile, gateway)
    (tmp_path / "run").write_text(
        "import json, os\n"
        "print(json.dumps({'msg':'poll failed; backing off', 'status_code':403,"
        " 'error_code':'unsupported_country_region_territory',"
        " 'error_message':os.environ['CONTROL_PLANE_API_KEY']}))\n"
        "print(json.dumps({'msg':'private message body'}))\n",
        encoding="utf-8",
    )

    class Store:
        def get(self, name):
            return None

        def set(self, name, value):
            pytest.fail("environment key should not be stored")

    log = tmp_path / "logs" / "tunnel.log"
    key = "synthetic-secret-never-log"
    result = run_tunnel(
        Path(sys.executable),
        profile,
        tmp_path,
        log,
        Store(),
        environment={**os.environ, "CONTROL_PLANE_API_KEY": key},
        prompt=False,
    )
    assert result == 0
    text = log.read_text(encoding="utf-8")
    assert "403" in text
    assert "unsupported_country_region_territory" in text
    assert key not in text
    assert "private message body" not in text


def test_tunnel_without_key_fails_before_start(tmp_path):
    from easy_mail.tunnel import TunnelLaunchError, read_runtime_key

    class Store:
        def get(self, name):
            return None

    with pytest.raises(TunnelLaunchError, match="runtime key"):
        read_runtime_key(Store(), prompt=False, environment={})
