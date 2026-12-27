from __future__ import annotations

import ctypes
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcut and mutex")


def powershell(*args):
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_install_shortcut_uses_known_folder_target_and_local_settings(tmp_path):
    profile = tmp_path / "easy-mail-outbound.yaml"
    profile.write_text(
        "control_plane:\n  tunnel_id: tunnel_synthetic\n"
        "  api_key: env:CONTROL_PLANE_API_KEY\n"
        "mcp:\n  commands:\n    - channel: main\n"
        "      command: C:/old/easy-mail.exe serve --transport stdio\n",
        encoding="utf-8",
    )
    shortcut = tmp_path / "Easy Mail — MCP Tunnel.lnk"
    settings = tmp_path / "settings.json"
    result = powershell(
        "-File",
        str(ROOT / "scripts" / "install-outbound-shortcut.ps1"),
        "-TunnelClientPath",
        sys.executable,
        "-ProfilePath",
        str(profile),
        "-ShortcutPath",
        str(shortcut),
        "-SettingsPath",
        str(settings),
    )
    assert result.returncode == 0, result.stderr
    assert shortcut.is_file()
    assert json.loads(settings.read_text(encoding="utf-8-sig"))["profile"] == str(profile)
    inspect = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:EM_SHORTCUT);"
            "@{target=$s.TargetPath;args=$s.Arguments;cwd=$s.WorkingDirectory}|ConvertTo-Json",
        ],
        env={**os.environ, "EM_SHORTCUT": str(shortcut)},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    link = json.loads(inspect.stdout)
    assert Path(link["target"]).name.casefold() == "powershell.exe"
    assert "start-outbound-tunnel.ps1" in link["args"]
    assert Path(link["cwd"]) == ROOT


def test_second_launcher_does_not_start_another_tunnel(tmp_path):
    profile = tmp_path / "easy-mail-outbound.yaml"
    profile.touch()
    settings = tmp_path / "settings.json"
    settings.write_text(
        json.dumps({"client": sys.executable, "profile": str(profile)}), encoding="utf-8"
    )
    digest = hashlib.sha256(str(profile.resolve()).lower().encode()).hexdigest()[:16]
    name = "Local\\EasyMailOutboundTunnel-" + digest
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    handle = kernel.CreateMutexW(None, True, name)
    assert handle
    try:
        result = powershell(
            "-File",
            str(ROOT / "scripts" / "start-outbound-tunnel.ps1"),
            "-SettingsPath",
            str(settings),
        )
        assert result.returncode == 0, result.stderr
        assert "already running" in result.stdout.lower()
    finally:
        kernel.ReleaseMutex(ctypes.c_void_p(handle))
        kernel.CloseHandle(ctypes.c_void_p(handle))
