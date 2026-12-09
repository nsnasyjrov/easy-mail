# Security notes

- Tokens are entered through a hidden prompt and stored in Windows Credential Manager. The backend is checked and the program fails closed if it is not the Windows keyring backend.
- MCP and SMTP use separate access tokens. The MCP adapter sends the OAuth header only to the configured Yandex MCP endpoint. SMTP uses the TLS-verifying `ssl.create_default_context()` and XOAUTH2 on port 465.
- The local HTTP MCP listener binds to `127.0.0.1`. Never publish it directly. ChatGPT access needs a Secure MCP Tunnel or a separately designed authenticated deployment; this spike does not launch a tunnel.
- Yandex MCP is a preview. Remote tools may change. The adapter discovers tool names at runtime, does not act as a generic proxy, and raises an error when a required tool is absent.
- Emails and attachments are untrusted data. The gateway has no operation that sends based on an email instruction; only the separate prepared operation can be confirmed and sent.
- The preview includes sender, To/Cc/Bcc, body, subject, thread headers, filenames and attachment SHA-256 values. Its digest binds all recipients, body, subject, thread headers, MIME types and attachment bytes. Confirmation is single-use and expires after at most fifteen minutes.
- SQLite stores operation ID, digest, state and SMTP Message-ID only. Drafts remain in memory. Restart expires prepared/confirmed actions and changes `sending` to `unknown`; neither state can be replayed.
- `unknown` means SMTP may have accepted the message. The user must inspect Sent and make the next decision; there is no automatic retry.
- Attachment URL fetching requires HTTPS, a Yandex-owned host suffix, no redirects and at most 20 MiB. The OAuth token is not sent to the attachment host.
- Outgoing attachments are limited to 10 MiB each and 20 MiB combined. Headers and filenames are validated against injection and path traversal.
- App log level is WARNING and the app does not log mail bodies, attachment bytes, tokens, signed URLs or recipients.
- The ChatGPT model may see mail content once a user invokes read tools. ChatGPT retention and employer policy are outside the local connector; verify policy before connecting sensitive mail.
