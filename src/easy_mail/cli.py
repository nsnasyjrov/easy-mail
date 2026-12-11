from __future__ import annotations

import argparse
import getpass
import secrets
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from unicodedata import category

from easy_mail.approval import ApprovalChannelClient, ApprovalChannelServer
from easy_mail.auth import (
    OAuthTokenProvider,
    SecretStore,
    WindowsKeyringStore,
    delete_oauth_token,
    resolve_yandex_email,
    set_oauth_token,
    validate_yandex_email,
)
from easy_mail.gateway import MailGateway, create_server
from easy_mail.models import (
    MAX_ATTACHMENT_BYTES,
    MAX_TOTAL_ATTACHMENT_BYTES,
    AttachmentInput,
    EmailDraft,
)
from easy_mail.sent_archive import YandexSentArchiver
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
    auth.add_argument("kind", choices=("mcp", "smtp", "imap"))
    auth.add_argument("action", choices=("set", "delete"))
    auth.add_argument(
        "--stdin", action="store_true", dest="token_from_stdin", help="read token from a pipe"
    )
    auth.add_argument("--expires-in", type=int, help="optional provider token lifetime in seconds")
    auth.add_argument("--email", help="local Yandex sender address (smtp only)")
    auth.add_argument(
        "--confirm-imap-full",
        action="store_true",
        help="confirm the Yandex OAuth app was granted mail:imap_full",
    )
    gateway_auth = subparsers.add_parser("auth-gateway", help="configure local HTTP bearer token")
    gateway_auth.add_argument("action", choices=("set", "delete"))
    subparsers.add_parser("verify-smtp", help="check SMTP authorization without sending")
    subparsers.add_parser("verify-imap", help="check IMAP Sent-folder access without changing mail")
    send_control = subparsers.add_parser("send", help="enable or disable outbound SMTP locally")
    send_control.add_argument("action", choices=("enable", "disable"))
    approve = subparsers.add_parser("approve", help="inspect and approve one prepared send")
    approve.add_argument("operation_id")
    subparsers.add_parser(
        "terminal-send", help="prepare, locally approve, and send one email from this terminal"
    )
    reconcile = subparsers.add_parser(
        "reconcile", help="reconcile an unknown SMTP result after checking the Sent folder"
    )
    reconcile.add_argument("operation_id")
    args = parser.parse_args()

    if args.command == "auth":
        store = WindowsKeyringStore()
        if args.action == "set":
            if args.kind == "imap" and not args.confirm_imap_full:
                parser.error(
                    "verify the Yandex app has mail:imap_full, then pass --confirm-imap-full"
                )
            sender_email = ""
            if args.kind == "smtp":
                try:
                    sender_email = args.email or resolve_yandex_email(store)
                except ValueError as exc:
                    parser.error(str(exc))
                if not sender_email:
                    if args.token_from_stdin and not sys.stdin.isatty():
                        parser.error(
                            "SMTP --stdin requires --email or a configured YANDEX_EMAIL"
                        )
                    sender_email = input("Yandex mailbox email: ").strip()
                try:
                    sender_email = validate_yandex_email(sender_email)
                except ValueError as exc:
                    parser.error(str(exc))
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
            if args.kind == "smtp":
                store.set("yandex_smtp_email", sender_email)
            elif args.kind == "imap":
                store.set("yandex_imap_scope", "mail:imap_full")
            print(f"Stored {args.kind} token in Windows Credential Manager.")
        else:
            delete_oauth_token(store, f"yandex_{args.kind}")
            if args.kind == "imap":
                store.delete("yandex_imap_scope")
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
    if args.command == "terminal-send":
        terminal_send(store=WindowsKeyringStore())
        return
    if args.command == "reconcile":
        reconcile_unknown_operation(
            args.operation_id, client=ApprovalChannelClient(WindowsKeyringStore())
        )
        return

    if args.command == "verify-smtp":
        store = WindowsKeyringStore()
        try:
            email = resolve_yandex_email(store)
        except ValueError as exc:
            parser.error(str(exc))
        if not email:
            parser.error("YANDEX_EMAIL is not configured in the process or Credential Manager")
        smtp_token = OAuthTokenProvider("yandex_smtp", store)
        SmtpAdapter(
            email, smtp_token, on_auth_failure=smtp_token.invalidate
        ).verify_authorization()
        print("SMTP authorization succeeded. No message was sent.")
        return

    if args.command == "verify-imap":
        store = WindowsKeyringStore()
        try:
            email = resolve_yandex_email(store)
        except ValueError as exc:
            parser.error(str(exc))
        if not email:
            parser.error("YANDEX_EMAIL is not configured in the process or Credential Manager")
        if store.get("yandex_imap_scope") != "mail:imap_full":
            parser.error("confirm mail:imap_full through 'easy-mail auth imap set' first")
        imap_token = OAuthTokenProvider("yandex_imap", store)
        mailbox = YandexSentArchiver(email, imap_token).verify_authorization()
        print(f"IMAP authorization succeeded; special-use Sent mailbox: {mailbox}.")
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


def terminal_send(
    *,
    store: SecretStore,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> None:
    """Use the local outbox and the existing loopback approval channel without a plugin host."""
    if not sys.stdin.isatty():
        raise RuntimeError("terminal-send requires an interactive local terminal")
    gateway = MailGateway(store=store)
    approval_server: ApprovalChannelServer | None = None
    try:
        if not gateway.email:
            raise RuntimeError("configure YANDEX_EMAIL with 'easy-mail auth smtp set' first")
        if not gateway.send_enabled:
            raise RuntimeError(
                "sending is disabled; explicitly enable it with 'easy-mail send enable'"
            )
        output_fn("Recipients (comma-separated):")
        recipients = [value.strip() for value in input_fn("").split(",") if value.strip()]
        subject = input_fn("Subject: ")
        output_fn("Body (enter a single dot on a line to finish):")
        body_lines: list[str] = []
        while (line := input_fn("")) != ".":
            body_lines.append(line)
        attachments: list[AttachmentInput] = []
        total_size = 0
        while path_value := input_fn("XLSX attachment path (blank to finish): ").strip():
            path = Path(path_value).expanduser()
            if path.suffix.casefold() != ".xlsx" or not path.is_file():
                raise ValueError("each attachment must be an existing .xlsx file")
            size = path.stat().st_size
            if size > MAX_ATTACHMENT_BYTES or total_size + size > MAX_TOTAL_ATTACHMENT_BYTES:
                raise ValueError("XLSX attachment size limit exceeded")
            total_size += size
            attachments.append(
                AttachmentInput(
                    filename=path.name,
                    content_type=(
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    ),
                    data=path.read_bytes(),
                )
            )
        draft = EmailDraft(
            to=recipients,
            subject=subject,
            body="\n".join(body_lines),
            attachments=attachments,
        )
        preview = gateway.outbox.prepare(draft, sender_email=gateway.email)
        approval_server = ApprovalChannelServer(gateway.outbox, store).start()
        if not approve_operation(
            preview.operation_id,
            client=ApprovalChannelClient(store),
            input_fn=input_fn,
            output_fn=output_fn,
        ):
            gateway.outbox.cancel(preview.operation_id, expected_revision=preview.revision)
            output_fn("Draft cancelled; no message was sent.")
            return
        if not gateway.send_enabled:
            raise RuntimeError("sending was disabled during approval; no message was sent")
        result = gateway.outbox.send(preview.operation_id, expected_revision=preview.revision)
        output_fn(f"Status: {result.state}")
        output_fn(result.detail)
    finally:
        if approval_server is not None:
            approval_server.close()
        gateway.close()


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
