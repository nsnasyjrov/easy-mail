from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from unicodedata import category

from easy_mail.approval import ApprovalChannelClient, ApprovalChannelServer
from easy_mail.auth import (
    OAuthTokenProvider,
    WindowsKeyringStore,
    delete_oauth_token,
    set_oauth_token,
)
from easy_mail.gateway import MailGateway, create_server
from easy_mail.smtp import SmtpAdapter


def main() -> None:
    parser = argparse.ArgumentParser(prog="easy-mail")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="run the local MCP server")
    serve.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--synthetic-mode",
        action="store_true",
        help="use temporary synthetic storage and disable all mailbox/SMTP access",
    )
    auth = subparsers.add_parser(
        "auth", help="store a Yandex OAuth token in Windows Credential Manager"
    )
    auth.add_argument("kind", choices=("mcp", "smtp"))
    auth.add_argument("action", choices=("set", "delete"))
    auth.add_argument(
        "--stdin", action="store_true", dest="token_from_stdin", help="read token from a pipe"
    )
    auth.add_argument("--expires-in", type=int, help="optional provider token lifetime in seconds")
    gateway_auth = subparsers.add_parser("auth-gateway", help="configure local HTTP bearer token")
    gateway_auth.add_argument("action", choices=("set", "delete"))
    subparsers.add_parser("verify-smtp", help="check SMTP authorization without sending")
    send_control = subparsers.add_parser("send", help="enable or disable outbound SMTP locally")
    send_control.add_argument("action", choices=("enable", "disable"))
    approve = subparsers.add_parser("approve", help="inspect and approve one prepared send")
    approve.add_argument("operation_id")
    reconcile = subparsers.add_parser(
        "reconcile", help="reconcile an unknown SMTP result after checking the Sent folder"
    )
    reconcile.add_argument("operation_id")
    args = parser.parse_args()

    if args.command == "auth":
        store = WindowsKeyringStore()
        if args.action == "set":
            if args.token_from_stdin:
                if sys.stdin.isatty():
                    parser.error("--stdin requires a pipe; do not type the token into the console")
                token = sys.stdin.read().strip()
            else:
                token = getpass.getpass("Yandex OAuth access token: ").strip()
            if not token:
                parser.error("token may not be empty")
            if args.expires_in is not None and args.expires_in <= 0:
                parser.error("expires_in must be a positive number of seconds")
            try:
                set_oauth_token(store, f"yandex_{args.kind}", token, args.expires_in)
            except ValueError as exc:
                parser.error(str(exc))
            print(f"Stored {args.kind} token in Windows Credential Manager.")
        else:
            delete_oauth_token(store, f"yandex_{args.kind}")
            print(f"Deleted {args.kind} token from Windows Credential Manager.")
        return

    if args.command == "auth-gateway":
        store = WindowsKeyringStore()
        if args.action == "delete":
            store.delete("gateway_http_token")
            print("Local HTTP bearer token deleted.")
        else:
            token = secrets.token_urlsafe(32)
            store.set("gateway_http_token", token)
            print(f"Configure this bearer token in the local client: {token}")
        return
    if args.command == "send":
        store = WindowsKeyringStore()
        if args.action == "enable":
            phrase = input("Type ENABLE OUTBOUND EMAIL to enable local SMTP sends: ")
            if phrase != "ENABLE OUTBOUND EMAIL":
                parser.error("send enable phrase did not match")
            store.set("send_enabled", "true")
            print("Outbound SMTP is enabled locally.")
        else:
            store.set("send_enabled", "false")
            print("Outbound SMTP is disabled locally.")
        return
    if args.command == "approve":
        approve_operation(
            args.operation_id, client=ApprovalChannelClient(WindowsKeyringStore())
        )
        return
    if args.command == "reconcile":
        reconcile_unknown_operation(
            args.operation_id, client=ApprovalChannelClient(WindowsKeyringStore())
        )
        return

    if args.command == "verify-smtp":
        store = WindowsKeyringStore()
        email = os.getenv("YANDEX_EMAIL", "")
        smtp_token = OAuthTokenProvider("yandex_smtp", store)
        SmtpAdapter(
            email, smtp_token, on_auth_failure=smtp_token.invalidate
        ).verify_authorization()
        print("SMTP authorization succeeded. No message was sent.")
        return

    if args.synthetic_mode and args.transport != "stdio":
        parser.error("synthetic mode is supported only with stdio transport")
    gateway = (
        MailGateway(synthetic_mode=True)
        if args.synthetic_mode
        else MailGateway(store=WindowsKeyringStore())
    )
    approval_server = ApprovalChannelServer(gateway.outbox, gateway.store).start()
    server = create_server(gateway)
    try:
        if args.transport == "http":
            # Loopback only; an authenticated HTTP port is not a public tunnel.
            server.settings.host = "127.0.0.1"
            server.settings.port = args.port
            server.run(transport="streamable-http")
        else:
            server.run(transport="stdio")
    finally:
        approval_server.close()
        gateway.close()

def approve_operation(
    operation_id: str,
    *,
    client: ApprovalChannelClient,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> bool:
    preview = client.get_preview(operation_id)
    for label, value in (
        ("From", preview.from_address or "(unknown)"),
        ("To", ", ".join(preview.to)),
        ("Cc", ", ".join(preview.cc)),
        ("Bcc", ", ".join(preview.bcc)),
        ("Subject", preview.subject),
        ("Message-ID", preview.message_id or "(missing)"),
        ("In-Reply-To", preview.in_reply_to or "(none)"),
        ("References", " ".join(preview.references) or "(none)"),
        ("Attachments", ", ".join(preview.attachment_names) or "(none)"),
        ("Attachment SHA-256", ", ".join(preview.attachment_sha256) or "(none)"),
        ("Expires at", preview.expires_at),
        ("Digest", preview.digest),
        ("Body", preview.body),
    ):
        output_fn(f"{label}: {safe_terminal_text(value)}")
    for index, attachment in enumerate(preview.attachment_details):
        inspect_answer = input_fn(
            f"Inspect {safe_terminal_text(attachment.filename)} bytes before approval? [y/N]: "
        )
        if inspect_answer.casefold() not in {"y", "yes"}:
            continue
        actual, content = client.get_attachment(operation_id, index)
        if actual != attachment:
            raise RuntimeError("attachment metadata changed after preview")
        suffix = Path(attachment.filename).suffix
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix="easy-mail-inspect-", suffix=suffix, delete=False
        ) as inspection_copy:
            inspection_copy.write(content)
            inspection_path = inspection_copy.name
        output_fn(
            "Inspection copy: "
            f"{inspection_path} (open manually in a trusted viewer; not opened by Easy Mail)"
        )
    required = f"SEND {preview.operation_id} {preview.digest}"
    if input_fn(f"Type exactly '{required}' to approve: ") != required:
        return False
    client.approve(preview.operation_id, preview.digest)
    output_fn("Local approval recorded. The MCP client may now request sending if enabled.")
    return True


def reconcile_unknown_operation(
    operation_id: str,
    *,
    client: ApprovalChannelClient,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> bool:
    status = client.get_unknown_status(operation_id)
    message_id = status.get("message_id")
    if not isinstance(message_id, str) or not message_id:
        raise RuntimeError("unknown operation has no persisted Message-ID for reconciliation")
    output_fn(f"Operation: {safe_terminal_text(operation_id)}")
    output_fn(f"Message-ID: {safe_terminal_text(message_id)}")
    output_fn(
        "Search the Sent folder for this exact Message-ID before choosing. "
        "This does not retry the unknown operation."
    )
    if input_fn(f"Type exactly 'FOUND {operation_id}' if present: ") == f"FOUND {operation_id}":
        outcome = "found"
    else:
        if input_fn(f"Type exactly 'NOT FOUND {operation_id}' if absent: ") != (
            f"NOT FOUND {operation_id}"
        ):
            return False
        outcome = "not_found"
    client.reconcile_unknown(operation_id, outcome)
    output_fn(
        f"Recorded local reconciliation ({outcome}). Operation remains unknown and cannot be "
        "resent; future approved operations may proceed."
    )
    return True


def safe_terminal_text(value: str) -> str:
    """Keep untrusted mail data readable without terminal controls or bidi formatting."""
    escaped: list[str] = []
    for char in value:
        codepoint = ord(char)
        char_category = category(char)
        if char == "\n":
            escaped.append(r"\n")
        elif char == "\r":
            escaped.append(r"\r")
        elif char == "\t":
            escaped.append(r"\t")
        elif char_category in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            if codepoint <= 0xFF:
                escaped.append(f"\\x{codepoint:02x}")
            elif codepoint <= 0xFFFF:
                escaped.append(f"\\u{codepoint:04x}")
            else:
                escaped.append(f"\\U{codepoint:08x}")
        else:
            escaped.append(char)
    return "".join(escaped)


if __name__ == "__main__":
    main()
