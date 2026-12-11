# EM-002-B local setup and acceptance

## One-time owner setup

1. In [Yandex OAuth settings](https://m.yandex.ru/support/yandex-360/business/mail/ru/web/security/oauth.html), create an application for mailbox access and enable the IMAP permission `mail:imap_full`. The existing SMTP authorization (`mail:smtp`) is separate and must not be replaced. Yandex currently exposes IMAP read-only (`mail:imap_ro`) and read/delete (`mail:imap_full`) permissions; APPEND requires the latter. It grants more permission than Easy Mail uses.
2. Obtain an OAuth access token through the owner-authenticated Yandex flow. Do not send it in ChatGPT, put it in a command line, repository, or log.
3. In a local terminal, run `easy-mail auth imap set --confirm-imap-full`. The flag is an explicit owner assertion that the app has the full IMAP permission; paste the token only into the hidden local prompt. Easy Mail stores the token and scope confirmation in Windows Credential Manager under the `yandex_imap` credential family.
4. Run `easy-mail verify-imap`. It authenticates to `imap.yandex.com:993`, discovers exactly one `\\Sent` special-use mailbox, and selects it read-only. It does not change mail. If the check fails, sending must remain disabled.

## Implemented behavior

- The exact RFC 5322/MIME bytes are serialized once before SMTP. Message-ID and Date are retained across the SMTP and IMAP operations.
- Before SMTP, the MIME bytes are protected with current-user Windows DPAPI and atomically stored under the local Easy Mail data directory. They are deleted after Sent-copy verification or definite SMTP rejection; an uncertain SMTP outcome retains the protected bytes for local reconciliation.
- SMTP acceptance is recorded separately from `sent_copy_pending` and `sent_copy_verified`. Pending verification never repeats SMTP.
- Initial archive searches the discovered `\\Sent` folder by Message-ID, appends the exact MIME only if no copy is found, then fetches the copy and verifies Message-ID plus every attachment filename and SHA-256.
- Recovery is search-and-verify only. It never issues a second APPEND after restart or an uncertain archive result. If no copy is found, it leaves the operation pending for owner review.
- Synthetic tests use fake SMTP/IMAP only. No live mailbox, token, or real send is part of test execution.

## Acceptance limitations

- An actual Yandex `mail:imap_full` grant and `easy-mail verify-imap` are still owner-authorized live setup steps.
- ChatGPT's MCP write confirmation does not provide a server-verifiable approval proof to this local server. The existing per-operation local approval gate remains in force. A supported one-click local approval flow and ordinary ChatGPT confirmation acceptance are not yet implemented; do not claim a finished no-terminal send UX until that trust boundary is resolved and independently accepted.
- Live SMTP submission, Sent-folder visibility, and inbox delivery require separate owner approval and are not tested here.
