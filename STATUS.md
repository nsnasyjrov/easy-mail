# EM-000 Status

**State:** Live read-only acceptance against the personal Yandex test mailbox passed for search, read, metadata and attachment retrieval. A private Site-backed MCP with only `health_check` is published and installed. The user supplied a successful `health_check` result from a new ChatGPT chat (`structuredContent.status=ok`). This conversation's tool inventory still does not expose that plugin tool. The Yandex token remains only in Windows Credential Manager.

## Live Yandex acceptance

- Credential Manager round trip and authenticated official MCP access succeeded. Token value was never printed. No Yandex expiry was supplied; provider-validation policy is active.
- All 13 official tool descriptions and `inputSchema` values were captured in [live schemas](docs/research/live-yandex-mcp-schemas.json).
- Live search revealed `subject_query`; the adapter maps the generic marker search to it. Search returned two copies with the exact synthetic marker.
- Both copies were read and their metadata inspected. The body and personal fields were not retained or reported. Each had one `test-attachment.xlsx`.
- Yandex attachment metadata uses `hid`, `file_name`, and a `download_link` object (`href`, `method: GET`, `templated: false`). The adapter now supports this live contract while keeping its HTTPS host allowlist, redirect prohibition and 20 MiB cap.
- Both 4,925-byte attachments downloaded successfully. SHA-256 matched the local synthetic original: `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`.
- Latencies: `tools/list` 575.7 / 514.4 / 605.1 ms (mean 565.1); search 2,139.2 ms; `get_message` 1,906.8 ms; `read_message` 2,261.3 ms; attachment metadata 1,753.9 ms; download 473.1 ms.
- An anonymized response-shape record is in [live observations](docs/research/live-yandex-mcp-observations.md).

## ChatGPT Sites probe

- Created and published a separate owner-only Site-backed MCP. Deployment succeeded with `has_mcp=true`. It exposes only `health_check`, requires the Sites-injected user identity, and has no Yandex token, mailbox access, or write tools.
- The Site plugin is already installed in the account (`suggest_plugins` reported `already_installed`). Its permission state is “Use my default”. The user reports a successful direct ChatGPT tool call with `status: ok` and `Easy Mail MCP is healthy`; this API conversation still does not expose the tool for an independent second call.
- The future secret and server allowlist design is documented in [Sites MCP security design](docs/research/sites-mcp-security-design.md). No token was copied to Site secrets. No Easy Finance changes, paid services or public listener were used.

## Verification and remaining blockers

- Yandex adapter + attachment tests: 12 passed after the live-contract fix. `scripts/check.py`: 71 passed; Ruff and MyPy passed. GitHub Actions run [48366589904](https://github.com/nsnasyjrov/easy-mail/actions/runs/48366589904) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13 for code commit `c590ed129293c8efbd9311aeb4a9ceefc779c9ac`.
- ChatGPT invocation is confirmed by the user-provided result; independent invocation from this conversation remains unavailable because the tool is absent from its tool inventory.
- A future mailbox-enabled Site requires separate authorization to move a dedicated Yandex token into hosted runtime secrets. Provider-supported read-only OAuth scope was not verified. Current Site intentionally has no mailbox capability.
- SMTP OAuth and `easy-mail verify-smtp` remain unconfigured; no email was submitted or modified.

See [acceptance matrix](docs/specs/EM-000-technical-spike.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
