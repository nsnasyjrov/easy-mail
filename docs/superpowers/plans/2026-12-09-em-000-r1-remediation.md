# EM-000-R1 Remediation Plan

**Goal:** Close the independent review findings without live mail, real credentials, history rewrite, or EM-001 work.

**Architecture:** Keep Easy Mail local-first. Make a separate local CLI approval channel authoritative, require bearer auth for loopback HTTP, and preserve the outbox journal as the single source of send state. Keep OAuth reconnect manual and test all external protocol behavior synthetically.

**Tech Stack:** Python 3.12+, FastMCP, smtplib, SQLite, Windows Credential Manager, pytest, Ruff, MyPy, GitHub Actions.

**Spec:** User-provided EM-000-R1 requirements and existing `docs/specs/EM-000-technical-spike.md`.

## Global Constraints

- Stay on `codex/em-000-technical-spike`; do not rewrite history, merge, or change the default branch.
- No real messages, corporate mailbox, secrets in tests, Easy Finance changes, new paid infrastructure, or EM-001.
- HTTP remains loopback-only with TLS enabled; default outbound send remains disabled.

## Review Focus

- Protocol compatibility: exercise real `smtplib.SMTP.auth` against a synthetic SMTP transport.
- Authority separation: MCP cannot approve; local CLI approval binds to the full prepared message and expiry.
- Concurrent state: a second process cannot recover an active send; terminal states never regress.
- Remote data: preserve Yandex MCP schemas and reject ambiguous reply metadata.
- Uncertain acceptance: SMTP DATA and SQLite errors must not permit automatic replay.

## Tasks

1. SMTP AUTH and durable outbox: fix XOAUTH2 callback, generated Message-ID/digest, SQLite expiry commits, single-instance lock, unknown outcomes.
2. Approval and gateway security: local secret-backed CLI channel, read-only by default, local send-enable setting, authenticated loopback HTTP, safe OAuth lifecycle.
3. Yandex and MIME correctness: preserve tool descriptions/schemas, explicit reply parsing, attachment bounds, synthetic transport coverage.
4. Operations and acceptance: CI workflow, docs/matrix updates, Easy Finance availability evidence, branch/Actions status, final regression run and SHA.
