# EM-001 Status

**State:** the updated private Site is deployed with MCP capability and synthetic tests pass; live mail access is blocked until the owner sets the Yandex token as a Site runtime secret. No token has been moved to the cloud. Branch: `codex/em-001-read-only-integration`.

**Implementation SHA before the verification note:** `617aa9591b07064626bee2836ab786014e3491a5`.

## Implemented in this branch

- Site Worker exposes exactly ten owner-authenticated MCP tools: `health_check`, `get_auth_status`, `list_folders`, `list_inbox`, `list_sent`, `search_messages`, `read_message`, `get_message_metadata`, `list_attachments`, and `get_attachment`.
- Yandex calls use the fixed official endpoint and an explicit allowlist. Mutation tools and arbitrary provider calls are rejected locally.
- Inbox/Sent folders resolve from live folder metadata and fail closed on ambiguity. Search maps only to captured Yandex arguments; cursor continuation passes only the opaque cursor. Result sorting is page-local and marked as not provider-guaranteed.
- Provider calls, response bodies, attachment downloads, input and outputs are bounded; redirects are rejected. OAuth is sent only to Yandex MCP, never to attachment hosts. Mail text and files are marked untrusted.
- Sites platform identity is required. The existing Site access policy remains custom/owner-only; its secret list is still empty. Latest deployment `appgdep_6b1a86b125ec8191b21d7277187e0dd3` succeeded (`has_mcp=true`, Site source commit `fba1cf72c696b9e74445c8a75dac5a45635b85b4`).
- The current ChatGPT tool inventory still exposes the cached health-probe schema only. A successful health call reached the deployed Site, but tool-schema refresh must be confirmed from a new ChatGPT chat after publication.

## Verification

- `node --test sites/easy-mail-readonly-mcp/tests/worker.test.mjs`: 15 passed. Covers tool surface, missing identity/secret, denied mutations, Yandex argument mapping, provider pagination, folder ambiguity, untrusted mail text, attachment resource and size, SSRF/redirect protections, and token redaction.
- Live Yandex read acceptance completed earlier on the synthetic message `EM000-LIVE-20261209T172005Z-E95850`; local attachment SHA-256 matched the expected original. This was performed by the local adapter, not by the new Site Worker.
- The existing ChatGPT `health_check` was called successfully by the user and again after the latest deployment. The connected plugin metadata/tool inventory in this conversation remains the earlier health-probe snapshot; refresh all ten tool definitions in a new ChatGPT chat.
- GitHub Actions run [48531522831](https://github.com/nsnasyjrov/easy-mail/actions/runs/48531522831) passed on Ubuntu Python 3.12/3.13 and Windows Python 3.13, including Site Worker tests and build.

## Blockers

1. Owner must add `YANDEX_MCP_TOKEN` directly in the private Site runtime-secret UI, mark it secret, and redeploy. Do not send the value in chat. Then confirm only that the key was installed.
2. Verify that a new ChatGPT chat refreshes the generated plugin to expose all ten tools; the present conversation has a stale one-tool schema. The Sites title now says Easy Mail, while the connected plugin's short description still reflects the old health-probe wording; its metadata update path is not exposed by the Sites tool.
3. Perform the acceptance sequence from ChatGPT: auth status, inbox, sent, exact-marker search, message read, attachment download and SHA-256 comparison. Do not report EM-001 complete until the XLSX can be analyzed from ChatGPT with the expected hash.
4. SMTP, sending and mailbox mutations remain excluded.

See [EM-001 acceptance matrix](docs/specs/EM-001-read-only-integration.md), [security model](docs/security.md), and [handoff](HANDOFF.md).
