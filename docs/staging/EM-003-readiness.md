# EM-003 staging acceptance

**State: accepted for synthetic staging.** Lex independently completed cross-chat acceptance on the existing private Site. No new Site was created for this acceptance, and no paid upgrade or additional infrastructure was acquired.

## Deployment and data

- Site: [Easy Mail TMS Staging](https://easy-mail-tms-staging.adored-yak-7208.chatgpt.site)
- Site visibility: private, authenticated owner
- Deployment reported for the accepted staging build: `015b9952676809274a776f8f6b433d096f8cc742`
- Repository synchronization: `39cd222f1ff35c91893e4ec8bffeefe618bed29f`; GitHub Actions [48630596915](https://github.com/nsnasyjrov/easy-mail/actions/runs/48630596915) passed all five jobs, including Windows
- D1 binding: `DB`; migrations 0001–0007 applied
- Fixtures: synthetic only; owner-scoped initialization is idempotent
- Redeploy: data and migration state persisted

## Independent acceptance evidence

Lex reported successful use of 11 MCP tools, reading existing entries, directory lookup, resolving a synthetic INC, adding and rereading a distinct synthetic 3-hour draft, and repeating the write idempotently. The observed sheet was version 5 with 3 entries and 5.00 hours total: 1.25 confirmed and 3.75 draft. Workspace approval boundaries and periodic refresh were verified.

The actual XLSX was transferred through MCP as a binary resource, independently validated with `openpyxl`, and its SHA-256 matched the original. TMS structure was valid and draft entries were excluded. No message/mail data or corporate records were imported.

## Limits and remaining gates

- Sites hosting is currently included with Plus/Pro according to the [OpenAI Sites FAQ](https://help.openai.com/en/articles/20001339-creating-and-using-chatgpt-sites). The user accepted uncertainty about the account’s remaining shared quota. Exact per-account quota is unavailable and is not claimed.
- Owner-side successful access was exercised; a negative request from a different owner was not part of Lex’s independent acceptance.
- Acceptance is limited to synthetic staging. It does not authorize loading, retaining, or processing corporate TMS records. Obtain separate employer/data-processing authorization before that milestone.
- No production Mail Site, SMTP, EM-002, Easy Finance, or corporate source/template was modified or used.

The Site, MCP and Workspace are ready for synthetic staging use. EM-003 may be closed for this scope once the synchronized repository branch passes CI. Do not merge as part of this acceptance record.
