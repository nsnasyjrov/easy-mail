# EM-000-R1 Handoff

## State

Independent review remediation is implemented in `codex/em-000-technical-spike`. Do not rewrite history, merge, change the default branch, or begin EM-001 without the user's direction. No live mailbox or send was used.

## Local implementation

SMTP AUTH now uses the stdlib callback contract. A local CLI approval channel is separate from MCP; send remains off by default. HTTP requires loopback Bearer auth. The outbox persists Message-ID before DATA, commits expiration, uses single-process ownership, and never retries unknown outcomes. Runtime Yandex tool schemas are retained. OAuth uses manual reconnect.

## Verification state

See the updated acceptance matrix in `docs/specs/EM-000-technical-spike.md`. Before handoff, run the full synthetic suite, Ruff and MyPy; inspect branch/default-branch state; push the remediation to the existing branch only if needed to obtain the GitHub Actions run; report the resulting run state and new SHA.

## Remaining live blockers

- Confirm personal Yandex OAuth consent, scopes, live tool schemas, reply metadata and attachment links.
- Run SMTP AUTH verification against the personal account without sending mail.
- Verify whether the chosen client can reach the authenticated loopback listener. A trusted ChatGPT connection or tunnel is not implemented.
- The existing Easy Finance tool is callable, but Easy Mail routing through it is unconfirmed; Easy Finance was not changed.

No corporate account, real message, paid infrastructure, tunnel, or public listener is authorized for this spike.
