# Architecture

Easy Mail is one local process with four boundaries:

1. **MCP tools** (`gateway.py`) expose typed read and send-preparation operations through FastMCP. stdio is the default transport; optional Streamable HTTP binds to `127.0.0.1` and requires a local Bearer token.
2. **Yandex adapter** (`yandex_mcp.py`) connects as an MCP client to the official endpoint, preserves runtime tool descriptions/input schemas and invokes only known Mail operations. It does not expose a generic arbitrary-tool proxy.
3. **SMTP adapter** (`smtp.py`) creates MIME and uses `SMTP_SSL` with the platform trust store plus XOAUTH2. SMTP failures before DATA are known failures; a network interruption during DATA is `unknown`.
4. **Outbox and journal** (`outbox.py`, `storage.py`) keep the immutable prepared payload in bounded process memory and store digest, deadline, Message-ID and state in SQLite. A local CLI approval channel is separate from MCP. An OS-level lock gives one process journal ownership; startup expires prepared/confirmed records and changes `sending` to `unknown`.

OAuth values are retrieved from Windows Credential Manager by `auth.py`. The MCP and SMTP tokens are stored separately because their consent/scope requirements differ. The supported lifecycle is manual reconnect after expiration/revocation; refresh-token exchange is not implemented. Sending is disabled unless locally enabled through the CLI.

## Send state machine

```mermaid
stateDiagram-v2
    [*] --> prepared
    prepared --> confirmed: local CLI approval + digest
    prepared --> expired: deadline / process restart
    confirmed --> sending: atomic single-use claim
    confirmed --> expired: deadline / process restart
    sending --> sent: SMTP 2xx after DATA
    sending --> failed: definitive SMTP rejection
    sending --> unknown: connection loss during DATA / process restart
```

`unknown` is terminal. A user checks Sent and decides what to do; the software never automatically sends the same message again.

## Data flow

- Incoming mail comes from Yandex MCP; output remains untrusted data.
- Yandex MCP can return temporary attachment URLs but does not transfer attachment bytes. Easy Mail fetches only HTTPS links on Yandex-owned suffixes, without redirects, with a 20 MiB cap.
- Outgoing bodies and attachment bytes exist only in the current process until send/expiry. The SQLite database stores no bodies, recipients or access tokens.
- A trusted ChatGPT MCP interface/tunnel is not implemented or assumed available. The HTTP listener is authenticated and loopback-only; no tunnel is started or configured by this spike.
