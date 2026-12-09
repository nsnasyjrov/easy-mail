# EM-000-R1 Handoff

## State

Independent review remediation is implemented in `codex/em-000-technical-spike`. Do not rewrite history, merge, change the default branch, or begin EM-001 without the user's direction. No live mailbox or send was used.

## Local implementation

SMTP AUTH now uses the stdlib callback contract. A local CLI approval channel is separate from MCP; send remains off by default. HTTP requires loopback Bearer auth. The outbox persists Message-ID before DATA, commits expiration, uses single-process ownership, and never retries unknown outcomes. Runtime Yandex tool schemas are retained. OAuth uses manual reconnect.

## Verification state

See the updated acceptance matrix in `docs/specs/EM-000-technical-spike.md`. Local `scripts/check.py` completed with 48 passing tests, Ruff clean and MyPy clean. GitHub Actions run [48333766907](https://github.com/nsnasyjrov/easy-mail/actions/runs/48333766907) passed on Python 3.12 and 3.13 (pytest, Ruff, MyPy). The remediation is committed on `codex/em-000-technical-spike`; remote branch matched the local head at `ae2349cede78931936b2190524f554ce50517c05` when that run completed. The remote currently has no `main` branch; its default branch remains the existing feature branch and was not changed.

## Remaining live blockers

- Confirm personal Yandex OAuth consent, scopes, live tool schemas, reply metadata and attachment links.
- Run SMTP AUTH verification against the personal account without sending mail.
- Verify whether the chosen client can reach the authenticated loopback listener. A trusted ChatGPT connection or tunnel is not implemented.
- The existing Easy Finance tool is callable, but Easy Mail routing through it is unconfirmed; Easy Finance was not changed.

No corporate account, real message, paid infrastructure, tunnel, or public listener is authorized for this spike.
