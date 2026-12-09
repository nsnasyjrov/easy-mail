from __future__ import annotations

import argparse
import getpass

from easy_mail.auth import WindowsKeyringStore
from easy_mail.gateway import MailGateway, create_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="easy-mail")
    subparsers = parser.add_subparsers(dest="command", required=True)
    serve = subparsers.add_parser("serve", help="run the local MCP server")
    serve.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    serve.add_argument("--port", type=int, default=8000)
    auth = subparsers.add_parser(
        "auth", help="store a Yandex OAuth token in Windows Credential Manager"
    )
    auth.add_argument("kind", choices=("mcp", "smtp"))
    auth.add_argument("action", choices=("set", "delete"))
    args = parser.parse_args()

    if args.command == "auth":
        key = f"yandex_{args.kind}_access_token"
        store = WindowsKeyringStore()
        if args.action == "set":
            token = getpass.getpass("Yandex OAuth access token: ").strip()
            if not token:
                parser.error("token may not be empty")
            store.set(key, token)
            print(f"Stored {args.kind} token in Windows Credential Manager.")
        else:
            import keyring

            keyring.delete_password("easy-mail", key)
            print(f"Deleted {args.kind} token from Windows Credential Manager.")
        return

    server = create_server(MailGateway())
    if args.transport == "http":
        # Loopback only. Public access must be provided by a separately configured secure tunnel.
        server.settings.host = "127.0.0.1"
        server.settings.port = args.port
        server.run(transport="streamable-http")
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
