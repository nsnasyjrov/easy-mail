# EM-002-C outbound automation

## Scope

The existing local gateway and Secure MCP Tunnel are retained. The owner can activate
a bounded sending policy once. New drafts within that policy can be sent without a
per-operation CLI confirmation. ChatGPT write confirmations still apply. No policy is
installed or activated by default.

## Local policy

Create a JSON file locally using the following schema. These addresses and limits
are synthetic examples. Replace them with the owner's reviewed scope before activation.

```json
{
  "version": 1,
  "senders": ["sender@example.test"],
  "recipients": ["recipient@example.test"],
  "allow_cc": false,
  "allow_bcc": false,
  "max_attachments": 1,
  "max_total_attachment_bytes": 1048576,
  "content_types": ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
  "max_sends_per_utc_day": 5,
  "expires_at": "2030-01-01T00:00:00+00:00"
}
```

Addresses must be exact bare ASCII mailboxes. Domain matching is case-insensitive
and local parts are case-sensitive. CC and BCC recipients must also appear in
`recipients` when their respective flags are enabled. Wildcards are unsupported.
Supported attachment types are UTF-8 text and CSV, PDF, and XLSX. The gateway checks
the extension and basic byte structure, applies size limits and binds the SHA-256
of the actual bytes to the draft digest. These checks do not establish that a file
is safe to open.

Run `easy-mail policy enable --file <reviewed-policy.json>` in an interactive
local terminal. Review the displayed scope and type `ENABLE OUTBOUND POLICY`.
The command writes the policy under the local Easy Mail data directory, stores its
SHA-256 in Windows Credential Manager and enables the send gate. Editing the file
without reactivation invalidates the policy. The policy is checked before preflight,
before the journal claim and immediately before SMTP. The daily limit counts claims,
including failed and uncertain attempts, by UTC date.

Run `easy-mail policy status` to check the effective mode.
`easy-mail policy disable` revokes the policy and turns off the gate.
`easy-mail send disable` turns off the gate while retaining the policy.
`easy-mail send enable` requires an already activated, unexpired policy.
Revocation cannot recall an SMTP transaction already in progress.

The MCP has no policy-management or approval endpoint. `confirm_send` always rejects.
A draft created through `prepare_reply` requires the existing local
`easy-mail approve <operation_id>` review even if its thread headers are removed.
Other drafts with thread headers also require local review. All routes, including
`send_email` and the terminal fallback, enforce the active policy.

## Send flow

1. Prepare a draft with an idempotency key and inspect its revision and digest.
2. Apply any edits or attachments. Each material change creates a new immutable
   operation and supersedes the old one.
3. For an explicit user request, call `mail_request_send` with the latest revision.
4. The gateway checks the digest, policy, gate and unresolved-outcome barrier.
   It verifies IMAP authorization and the Sent mailbox before claiming the operation.
5. The journal claims the operation once and records the policy decision and daily
   count. The exact MIME is protected with current-user DPAPI before SMTP.
6. SMTP acceptance and Sent verification are reported separately. An uncertain SMTP
   outcome is never resubmitted. Sent recovery searches and verifies an existing
   copy without issuing a second APPEND.

`get_mail_status` reports configuration presence, the raw send gate, effective
authorization, unresolved SMTP status, application version and source fingerprint.
It does not perform live SMTP or IMAP authentication. `easy-mail verify-smtp` and
`easy-mail verify-imap` are separate owner-authorized live checks. A configured token
alone does not establish provider validity or delivery.

## Windows tunnel shortcut

The installer uses the existing `easy-mail-outbound.yaml` profile and installed
`tunnel-client` executable. It updates only the profile's main MCP command to the
current checkout's virtual environment, retaining a local backup. Run the installer
from this checkout with the path to the existing executable.

```powershell
.\scripts\install-outbound-shortcut.ps1 -TunnelClientPath <path-to-tunnel-client.exe>
```

The installer creates **Easy Mail — MCP Tunnel.lnk** in the Windows Desktop Known
Folder. The shortcut starts the tunnel in the foreground. Stop it with Ctrl+C or
close its console. A second launch detects the same tunnel and leaves it running.
If another live Easy Mail gateway owns the outbox, close that gateway's owning
client first. The launcher never stops another process and does not configure
Windows startup.

The profile references `CONTROL_PLANE_API_KEY`. On first interactive launch, the
launcher can prompt without echo and store the existing runtime key in Windows
Credential Manager. Alternatively, use `easy-mail tunnel-key set` locally.
The runtime principal needs Tunnels Read and Use for the existing tunnel.
`easy-mail tunnel-key delete` removes the stored key. No OAuth permission changes
or tunnel creation are performed.

The launcher writes a bounded, sanitized local log under the Easy Mail data directory.
Only fixed event categories, status codes and a small set of error codes are retained.
The hosted connection must be checked separately with `get_mail_status` in ChatGPT.
A local success does not prove hosted availability. See the
[Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
and [ChatGPT custom MCP guidance](https://developers.openai.com/api/docs/guides/custom-mcp-server).