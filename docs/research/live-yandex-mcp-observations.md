# Live Yandex MCP observations

Captured during read-only acceptance using a synthetic test message in the connected mailbox. The user later clarified that this mailbox contains corporate correspondence; it was not a personal test mailbox. Message values, addresses, message IDs, URLs with query strings and body text are intentionally omitted. This observation does not establish employer permission for further processing or disclosure.

## Search and read

- `mail.search_messages` accepts `subject_query`; the live schema also includes `body_query`, `from_query`, `recipients_query`, `folder_id`, date bounds, attachment filter, limit and cursor. The Easy Mail adapter maps its generic exact marker to `subject_query`.
- Search for the generated synthetic marker returned two copies. Both were read-only checked; each had one matching XLSX attachment. No message was changed or sent.
- `mail.get_message` response shape: `structuredContent.items[]` contains message metadata. Observed keys included `message_id`, `folder_id`, `thread_id`, `received_at`, `sent_at`, `subject`, `from`, `to`, `reply_to`, `in_reply_to`, `references`, `rfc_message_id`, `labels`, `attachments_count`, `attachments_full_size`, `attachments`, and provider state fields. Values are not retained here.
- `mail.read_message` response shape: `structuredContent.items[]` contains `body`. The body was not copied into logs, docs or reports.

## Attachment contract

Each observed `attachments[]` entry used `hid`, `file_name`, `size`, `content_type`, and `download_link`. `download_link` was an object with `href`, `method: GET`, and `templated: false`; its href used HTTPS on `webattach.mail.yandex.net` and had a temporary query string. The URL itself is not recorded.

The adapter now recognizes `hid`, `file_name` and the structured GET link. Download still passes the existing HTTPS Yandex-host allowlist, redirect prohibition and 20 MiB size bound.

Both observed XLSX copies downloaded as 4,925 bytes. Their SHA-256 matched the local synthetic original: `81d2d8f81d849ba4589ddcf270e838a2c4794d02c23767e2c0e3d4e934421988`.

## Latency samples

Successful live requests, measured from the local adapter:

- Authenticated `tools/list`: 575.7, 514.4, 605.1 ms; mean 565.1 ms.
- Exact-marker search: 2,139.2 ms.
- `mail.get_message`: 1,906.8 ms.
- `mail.read_message`: 2,261.3 ms.
- Attachment metadata lookup (including its message metadata call): 1,753.9 ms.
- Temporary URL download: 473.1 ms.

These are individual local acceptance samples, not provider performance guarantees.
