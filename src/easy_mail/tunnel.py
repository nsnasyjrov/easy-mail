from __future__ import annotations

import getpass
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import uuid
import warnings
from collections.abc import Mapping
from logging.handlers import RotatingFileHandler
from pathlib import Path

from easy_mail.auth import SecretStore


class TunnelLaunchError(RuntimeError):
    pass


def read_runtime_key(
    store: SecretStore,
    *,
    prompt: bool,
    use_environment: bool = True,
    environment: Mapping[str, str] | None = None,
) -> str:
    env = os.environ if environment is None else environment
    key = None
    if use_environment:
        key = env.get("CONTROL_PLANE_API_KEY") or store.get("tunnel_runtime_api_key")
    if not key and prompt and sys.stdin.isatty():
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                key = getpass.getpass("OpenAI tunnel runtime API key: ").strip()
            except (getpass.GetPassWarning, EOFError):
                raise TunnelLaunchError("secure runtime key entry is unavailable") from None
        if key and use_environment:
            _validate_key(key)
            try:
                store.set("tunnel_runtime_api_key", key)
            except Exception:
                raise TunnelLaunchError("tunnel runtime key could not be stored") from None
    if not key:
        raise TunnelLaunchError(
            "tunnel runtime key is unavailable; configure it locally with "
            "'easy-mail tunnel-key set'"
        )
    _validate_key(key)
    return key


def _validate_key(key: str) -> None:
    if not key.isascii() or not all(char.isprintable() and not char.isspace() for char in key):
        raise TunnelLaunchError("tunnel runtime key is invalid")


def _gateway_command(gateway: Path) -> str:
    try:
        executable = gateway.resolve(strict=True)
    except OSError:
        raise TunnelLaunchError("Easy Mail gateway executable is missing") from None
    if executable.name.casefold() != "easy-mail.exe" or not executable.is_file():
        raise TunnelLaunchError("Easy Mail gateway executable is invalid")
    return subprocess.list2cmdline([executable.as_posix(), "serve", "--transport", "stdio"])


def _profile_command(profile: Path) -> tuple[str, re.Match[str], str]:
    if profile.name.casefold() != "easy-mail-outbound.yaml":
        raise TunnelLaunchError("only the existing Easy Mail Outbound profile may be configured")
    try:
        with profile.open("rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise TunnelLaunchError("tunnel profile is too large")
        text = raw.decode("utf-8")
    except (OSError, UnicodeError):
        raise TunnelLaunchError("tunnel profile cannot be read") from None
    if not re.search(
        r"(?m)^[ \t]+api_key:[ \t]*[\x22']?env:CONTROL_PLANE_API_KEY[\x22']?[ \t]*\r?$",
        text,
    ) or not re.search(r"(?m)^[ \t]+tunnel_id:[ \t]*\S+", text):
        raise TunnelLaunchError(
            "tunnel profile must reference the runtime key environment variable"
        )
    section = re.search(r"(?m)^mcp:[ \t]*\r?\n(?:[ \t]+[^\r\n]*\r?\n?)+", text)
    if section is None or not re.search(
        r"(?m)^[ \t]*(?:-[ \t]+)?channel:[ \t]*main[ \t]*\r?$", section.group(0)
    ):
        raise TunnelLaunchError("tunnel profile must contain the main MCP command")
    commands = list(re.finditer(r"(?m)^([ \t]+command:[ \t]*)([^\r\n]+)", section.group(0)))
    if len(commands) != 1:
        raise TunnelLaunchError("tunnel profile must contain exactly one MCP command")
    match = commands[0]
    value = match.group(2).strip()
    if value.startswith('"'):
        try:
            value = json.loads(value)
        except ValueError:
            raise TunnelLaunchError("tunnel profile command is invalid") from None
    else:
        value = value.strip("'")
    if (
        not isinstance(value, str)
        or not all(part in value.casefold() for part in ("easy-mail.exe", "serve", "stdio"))
        or "--synthetic-mode" in value
    ):
        raise TunnelLaunchError("tunnel profile does not target the live Easy Mail gateway")
    # Return a match whose offsets refer to the full profile text.
    full = re.compile(r"(?m)^([ \t]+command:[ \t]*)([^\r\n]+)").search(
        text, section.start(), section.end()
    )
    assert full is not None
    return text, full, value


def configure_profile(profile: Path, gateway: Path) -> None:
    text, match, previous = _profile_command(profile)
    command = _gateway_command(gateway)
    if previous == command:
        return
    replacement = match.group(1) + json.dumps(command, ensure_ascii=False)
    updated = (text[: match.start()] + replacement + text[match.end() :]).encode("utf-8")
    backup = profile.with_name(f"{profile.name}.pre-em002c-{uuid.uuid4().hex}.bak")
    try:
        with backup.open("xb") as stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        descriptor, temporary = tempfile.mkstemp(prefix=".easy-mail-profile-", dir=profile.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(updated)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, profile)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError:
        raise TunnelLaunchError("tunnel profile could not be updated") from None


_SAFE_REASONS = {
    "unsupported_country_region_territory",
    "permission_denied",
    "invalid_api_key",
    "rate_limit_exceeded",
    "not_found",
}


def _log_event(logger: logging.Logger, line: str) -> None:
    try:
        event = json.loads(line)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    message = str(event.get("msg", "")).casefold()
    status = event.get("status_code")
    reason = event.get("error_code")
    if "poll failed" in message:
        kind = "poll_failed"
    elif "mcp channel route resolved" in message:
        kind = "mcp_route_resolved"
    elif "dispatcher forwarded command" in message:
        kind = "mcp_request_forwarded"
    elif "failed" in message:
        kind = "client_error"
    else:
        return
    safe_status = status if type(status) is int and 100 <= status <= 599 else None
    safe_reason = reason if isinstance(reason, str) and reason in _SAFE_REASONS else None
    logger.info("event=%s status=%s reason=%s", kind, safe_status, safe_reason)


def run_tunnel(
    client: Path,
    profile: Path,
    working_directory: Path,
    log: Path,
    store: SecretStore,
    *,
    environment: Mapping[str, str] | None = None,
    prompt: bool = False,
) -> int:
    try:
        executable = client.resolve(strict=True)
        root = working_directory.resolve(strict=True)
    except OSError:
        raise TunnelLaunchError("tunnel client or working directory is missing") from None
    if not executable.is_file():
        raise TunnelLaunchError("tunnel client executable is invalid")
    _, _, configured_command = _profile_command(profile)
    if configured_command != _gateway_command(root / ".venv" / "Scripts" / "easy-mail.exe"):
        raise TunnelLaunchError("tunnel profile targets a different Easy Mail build")
    env = dict(os.environ if environment is None else environment)
    key = read_runtime_key(store, prompt=prompt, environment=env)
    env["CONTROL_PLANE_API_KEY"] = key
    log.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log, maxBytes=1024 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger = logging.Logger("easy-mail-tunnel", level=logging.INFO)
    logger.addHandler(handler)
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
    try:
        logger.info("event=client_start")
        try:
            process = subprocess.Popen(
                [
                    str(executable),
                    "run",
                    "--profile-file",
                    str(profile.resolve()),
                    "--log.file",
                    "stdout",
                    "--log.format",
                    "json",
                    "--log.level",
                    "info",
                    "--log.http-raw-unsafe=false",
                ],
                cwd=root,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
        except OSError:
            logger.info("event=client_start_failed")
            raise TunnelLaunchError("tunnel client could not be started") from None
        print("Tunnel client started. Press Ctrl+C to stop.")
        try:
            assert process.stdout is not None
            with process.stdout:
                while line := process.stdout.readline(65536):
                    _log_event(logger, line)
            code = process.wait()
        except KeyboardInterrupt:
            if os.name == "nt":
                try:
                    process.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGTERM))
                except (OSError, ValueError):
                    pass
            else:
                process.terminate()
            try:
                code = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                code = process.wait()
        logger.info("event=client_exit code=%s", code)
        if code:
            print("Tunnel client stopped with an error. Check the sanitized local log.")
        return code
    finally:
        handler.close()
        logger.removeHandler(handler)
