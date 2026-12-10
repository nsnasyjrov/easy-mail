# EM-003 staging readiness

**State: deployment blocked pending explicit cloud authorization and account checks.** No TMS Site or D1 was created, migrated, or deployed during EM-003-R2 or this focused follow-up.

Focused domain-fix code SHA `63ddc90b1b83fcb5bceb5506d5c8f346eafab8d1` passed GitHub Actions [48614656999](https://github.com/nsnasyjrov/easy-mail/actions/runs/48614656999) (all five jobs). Local acceptance: 55 EM-003 tests and 71 root Python tests passed; Ruff and MyPy passed.

## Prepared configuration

- [`hosting.json.example`](../../sites/easy-mail-tms/.openai/hosting.json.example) declares the MCP capability and D1 binding. Its Site ID is deliberately an unresolved placeholder; it is not a deployable Site manifest.
- [`wrangler.staging.example.toml`](../../sites/easy-mail-tms/wrangler.staging.example.toml) records the intended Worker entry point, migration directory, `DB` binding, non-public Worker setting, and synthetic employee/timezone. The D1 ID is deliberately unresolved.
- The ordered D1 migrations are in `sites/easy-mail-tms/migrations/`; the local Worker harness applies them in tests. Migration 0007 adds active INC uniqueness while leaving project-level default GT mappings outside that uniqueness rule. Remote migration has not run.
- `fixtures/synthetic.sql` resets the owner-scoped local fixture and seeds two explicit synthetic INC → project/GT mappings. This is safe only for `lex-synthetic-owner`; it must not be run against another owner or a hosted database.

## Checks and boundaries

On 2026-12-10 the authenticated Sites inventory contained only the existing private Easy Mail health-probe Site; it did not contain an EM-003 TMS staging Site. The account usage tool reported a Plus plan and Codex usage limits, but does not report Sites hosting spend, D1 usage, remaining storage, account billing ownership, or a Site provisioning warning. The Sites tools available in this session expose no quota/billing endpoint. No creation attempt was made, so no provisioning warning could be observed. Those facts are **unverified**, not assumed.

The current [OpenAI Sites help page](https://help.openai.com/en/articles/20001339-creating-and-using-chatgpt-sites) says Plus/Pro have no fixed Site-count limit, shared usage/storage limits apply, each Site database supports up to 10 GB, and reaching a shared limit can prevent Site creation. It says building/editing counts toward Codex usage and running/hosting use separate usage. This documentation does not expose this account's remaining Sites/D1 quota or guarantee that this specific provisioning causes no additional charge. Therefore the no-additional-charges condition cannot yet be verified.

Consequently, a real private Site identity, hosted D1 binding, actual authenticated-owner synthetic fixture, remote migration, redeploy persistence, Workspace approval boundary, and MCP binary-resource delivery cannot yet be verified. No deployment, resource creation, paid upgrade, or change to the production Mail Site occurred.

## Authorization-gated staging procedure

After the user separately confirms the account/billing review and authorizes creation:

1. Create a new private Site for this project only; retain its returned `project_id` and verify owner-only audience.
2. Bind a new D1 named for the staging Site using `DB`; retain its generated database ID and verify free-tier/quota availability before any write.
3. Replace placeholders in the hosting and Wrangler configuration; add the Site MCP capability and preserve `workers_dev = false`.
4. Apply migrations 0001–0007 in order. Seed only visibly synthetic rows associated with the authenticated staging owner; do not copy the local fixture owner's identity or any corporate data.
5. From two separate ChatGPT chats, resolve a synthetic INC, create a draft, and confirm the same owner/date state appears in Workspace. Verify draft approval requires Workspace review and the MCP cannot confirm/finalize.
6. Redeploy without schema changes and verify D1 rows persist. Export a synthetic date and validate the actual MCP resource MIME and SHA-256. Exercise owner isolation and unauthorized access.
7. Record Site/D1 IDs, account ownership evidence, quota evidence, migration versions, and tool-call evidence without recording secrets or user content.

The current Sites API inventory cannot establish steps 1–3, so staging remains blocked. Never use production Mail credentials or Easy Finance for this staging project.
