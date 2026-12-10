import WORKSPACE_HTML from "./workspace.html";
import { appendMutationGuard, canonicalJson, isMutationGuardFailure, sha256, TmsError } from "./repository.mjs";
import { TmsService } from "./service.mjs";
import { buildDailySummaryFromTotals } from "./summary.mjs";
import { applyLegacySettings, previewLegacySettings } from "./legacy-settings.mjs";
import { createDateBackup, restoreDateBackup } from "./backup.mjs";
import { exportConfirmedDate, XLSX_TYPE } from "./export.mjs";
import { confirmCodeMapping, confirmProjectAlias, resolveCodes } from "./knowledge-base.mjs";
import { applyHistoricalImport, previewHistoricalImport } from "./historical-import.mjs";

const MAX_BODY_BYTES = 600 * 1024;
const MAX_WORKSPACE_BODY_BYTES = 16 * 1024;
const MAX_HISTORY_IMPORT_BODY_BYTES = 2_800_000;
const CHALLENGE_TTL_MS = 5 * 60 * 1000;
const PAGE_HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "no-store",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
  "content-security-policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
};

const json = (body, status = 200) => Response.json(body, {
  status,
  headers: { "cache-control": "no-store", "x-content-type-options": "nosniff" },
});

function errorResponse(code, status, message = code) {
  return json({ error: { code, message } }, status);
}

async function readJson(request, maxBytes = MAX_WORKSPACE_BODY_BYTES) {
  if (!request.headers.get("content-type")?.toLowerCase().startsWith("application/json")) {
    throw new TmsError("invalid_content_type", "JSON required");
  }
  const declared = Number(request.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > maxBytes) throw new TmsError("body_too_large", "Request body exceeds limit");
  const reader = request.body?.getReader();
  if (!reader) return {};
  const chunks = [];
  let length = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > maxBytes) {
      await reader.cancel();
      throw new TmsError("body_too_large", "Request body exceeds limit");
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    throw new TmsError("invalid_json", "Invalid JSON request");
  }
}

function assertWorkspacePost(request) {
  const url = new URL(request.url);
  const origin = request.headers.get("origin");
  const fetchSite = request.headers.get("sec-fetch-site");
  if (origin !== url.origin || (fetchSite && fetchSite !== "same-origin") || request.headers.get("x-easy-mail-workspace") !== "1") {
    throw new TmsError("csrf_rejected", "Workspace action must originate from this Site");
  }
}

function entryPayload(ownerId, employeeId, workDate, timesheetId, row) {
  return {
    ownerId,
    employeeId,
    workDate,
    timesheetId,
    entryId: row.id,
    version: row.version,
    projectCode: row.project_code,
    activityTaskCode: row.activity_task_code,
    clientTaskCode: row.client_task_code,
    taskName: row.task_name,
    workDescription: row.work_description,
    durationHundredths: row.duration_hundredths,
  };
}

function mapEntry(row, digest) {
  return {
    id: row.id,
    projectCode: row.project_code,
    activityTaskCode: row.activity_task_code,
    clientTaskCode: row.client_task_code,
    taskName: row.task_name,
    workDescription: row.work_description,
    durationHundredths: row.duration_hundredths,
    state: row.state,
    version: row.version,
    payloadDigest: digest,
  };
}

function token() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function makeService(request, env) {
  return new TmsService(env.DB, { workspaceBaseUrl: new URL(request.url).origin });
}

async function setEntryVoided(db, ownerId, body) {
  const now = new Date().toISOString();
  const operationId = crypto.randomUUID();
  const digest = await sha256({ action: "entry_voided", ownerId, entryId: body.entry_id, expectedEntryVersion: body.expected_entry_version, expectedTimesheetVersion: body.expected_timesheet_version });
  const statements = [db.prepare(
    `UPDATE timesheet_entries SET state = 'voided', version = version + 1, confirmation_digest = NULL, updated_at = ?
     WHERE id = ? AND owner_id = ? AND timesheet_id = ? AND version = ? AND state IN ('draft','confirmed')
       AND EXISTS (SELECT 1 FROM daily_timesheets s WHERE s.id = ? AND s.owner_id = ? AND s.employee_id = ? AND s.work_date = ? AND s.version = ? AND s.state = 'open')`,
  ).bind(now, body.entry_id, ownerId, body.timesheet_id, body.expected_entry_version, body.timesheet_id, ownerId, body.employee_id, body.work_date, body.expected_timesheet_version)];
  appendMutationGuard(statements, db, `${operationId}-entry`);
  statements.push(db.prepare(
    `UPDATE daily_timesheets SET version = version + 1, updated_at = ? WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open'
     AND EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ? AND state = 'voided' AND version = ?)`,
  ).bind(now, body.timesheet_id, ownerId, body.expected_timesheet_version, body.entry_id, ownerId, body.expected_entry_version + 1));
  appendMutationGuard(statements, db, `${operationId}-sheet`);
  statements.push(db.prepare(
    `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
     VALUES (?, ?, ?, ?, 'entry_voided', ?, ?, ?, ?, ?)`,
  ).bind(crypto.randomUUID(), ownerId, body.timesheet_id, body.entry_id, body.expected_entry_version, body.expected_entry_version + 1, digest, operationId, now));
  appendMutationGuard(statements, db, `${operationId}-audit`);
  try { await db.batch(statements); } catch (error) {
    if (isMutationGuardFailure(error)) throw new TmsError("version_conflict", "Entry or timesheet changed; refresh before voiding");
    throw error;
  }
  return { timesheet_version: body.expected_timesheet_version + 1 };
}

async function setTimesheetState(db, ownerId, employeeId, body, nextState) {
  const now = new Date().toISOString();
  const operationId = crypto.randomUUID();
  const action = nextState === "finalized" ? "timesheet_finalized" : "timesheet_reopened";
  const digest = await sha256({ action, ownerId, employeeId, workDate: body.work_date, timesheetId: body.timesheet_id, expectedVersion: body.expected_timesheet_version });
  const eligibility = nextState === "finalized"
    ? `AND EXISTS (SELECT 1 FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ? AND state = 'confirmed')
       AND NOT EXISTS (SELECT 1 FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ? AND state = 'draft')
       AND NOT EXISTS (SELECT 1 FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ? AND state IN ('draft','confirmed') AND (trim(task_name) = '' OR trim(work_description) = ''))
       AND NOT EXISTS (SELECT 1 FROM timesheet_entries e LEFT JOIN projects p ON p.owner_id = e.owner_id AND p.project_code = e.project_code
                       WHERE e.owner_id = ? AND e.timesheet_id = ? AND e.state = 'confirmed'
                         AND (e.project_code IS NULL OR p.project_code IS NULL))`
    : "";
  const stateArgs = nextState === "finalized"
    ? [ownerId, body.timesheet_id, ownerId, body.timesheet_id, ownerId, body.timesheet_id, ownerId, body.timesheet_id]
    : [];
  const statement = db.prepare(
    `UPDATE daily_timesheets SET state = ?, version = version + 1, updated_at = ?
     WHERE id = ? AND owner_id = ? AND employee_id = ? AND work_date = ? AND state = ? AND version = ? ${eligibility}`,
  ).bind(nextState, now, body.timesheet_id, ownerId, employeeId, body.work_date, nextState === "finalized" ? "open" : "finalized", body.expected_timesheet_version, ...stateArgs);
  const statements = [statement];
  appendMutationGuard(statements, db, `${operationId}-sheet`);
  statements.push(db.prepare(
    `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
     VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)`,
  ).bind(crypto.randomUUID(), ownerId, body.timesheet_id, action, body.expected_timesheet_version, body.expected_timesheet_version + 1, digest, operationId, now));
  appendMutationGuard(statements, db, `${operationId}-audit`);
  try { await db.batch(statements); } catch (error) {
    if (isMutationGuardFailure(error)) throw new TmsError("version_conflict_or_blocked", "Timesheet changed or does not meet the requested state transition");
    throw error;
  }
  return { timesheet_version: body.expected_timesheet_version + 1, state: nextState };
}

async function getWorkspaceState(request, env, ownerId) {
  const date = new URL(request.url).searchParams.get("date");
  if (!date) return errorResponse("work_date_required", 400);
  if (!env.TMS_EMPLOYEE_ID) return errorResponse("not_configured", 503);
  const service = makeService(request, env);
  await service.ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, date);
  const snapshot = await service.repository.getTimesheetSnapshot(ownerId, env.TMS_EMPLOYEE_ID, date);
  const timesheet = { ...snapshot.sheet, entries: snapshot.entries };
  const entries = [];
  for (const dbRow of snapshot.rows) {
    const digest = await sha256(entryPayload(ownerId, env.TMS_EMPLOYEE_ID, date, timesheet.id, dbRow));
    entries.push(mapEntry(dbRow, digest));
  }
  return json({
    timesheet: {
      id: timesheet.id,
      employee_id: timesheet.employee_id,
      work_date: timesheet.work_date,
      state: timesheet.state,
      version: timesheet.version,
      entries,
    },
    daily_summary: buildDailySummaryFromTotals(snapshot.totals, service.workspaceBaseUrl),
  });
}

async function createApprovalChallenge(request, env, ownerId) {
  assertWorkspacePost(request);
  const body = await readJson(request);
  if (!body || typeof body !== "object" || typeof body.work_date !== "string" ||
      !Number.isInteger(body.expected_timesheet_version) || body.expected_timesheet_version < 1 ||
      !Array.isArray(body.selections) || body.selections.length < 1 || body.selections.length > 25) {
    return errorResponse("invalid_selection", 400);
  }
  const ids = body.selections.map((item) => item?.entryId);
  if (ids.some((id) => typeof id !== "string" || id.length > 100) || new Set(ids).size !== ids.length) {
    return errorResponse("invalid_selection", 400);
  }
  const service = makeService(request, env);
  const sheet = await service.ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, body.work_date);
  if (sheet.version !== body.expected_timesheet_version || sheet.state !== "open") {
    return errorResponse("version_conflict", 409, "Timesheet changed; refresh and review it again");
  }
  const placeholders = ids.map(() => "?").join(",");
  const { results } = await env.DB.prepare(
    `SELECT * FROM timesheet_entries WHERE owner_id = ? AND timesheet_id = ? AND state = 'draft' AND id IN (${placeholders})`,
  ).bind(ownerId, sheet.id, ...ids).all();
  if (results.length !== ids.length) return errorResponse("version_conflict", 409, "One or more entries changed");
  const unresolvedProject = await env.DB.prepare(
    `SELECT e.id FROM timesheet_entries e LEFT JOIN projects p ON p.owner_id = e.owner_id AND p.project_code = e.project_code
     WHERE e.owner_id = ? AND e.timesheet_id = ? AND e.id IN (${placeholders})
       AND (e.project_code IS NULL OR p.project_code IS NULL) LIMIT 1`,
  ).bind(ownerId, sheet.id, ...ids).first();
  if (unresolvedProject) return errorResponse("project_code_unresolved", 409, "A project code is missing or unknown; correct it in Workspace before approval");
  const rowsById = new Map(results.map((row) => [row.id, row]));
  const selected = [];
  for (let index = 0; index < body.selections.length; index += 1) {
    const requested = body.selections[index];
    const row = rowsById.get(ids[index]);
    if (!Number.isInteger(requested.version) || requested.version !== row.version || typeof requested.digest !== "string") {
      return errorResponse("version_conflict", 409, "One or more entries changed");
    }
    const payload = entryPayload(ownerId, env.TMS_EMPLOYEE_ID, body.work_date, sheet.id, row);
    const digest = await sha256(payload);
    if (requested.digest !== digest) return errorResponse("digest_conflict", 409, "One or more displayed fields changed");
    selected.push({
      id: row.id,
      version: row.version,
      digest,
      projectCode: row.project_code,
      activityTaskCode: row.activity_task_code,
      clientTaskCode: row.client_task_code,
      taskName: row.task_name,
      workDescription: row.work_description,
      durationHundredths: row.duration_hundredths,
    });
  }
  selected.sort((left, right) => left.id.localeCompare(right.id));
  const selectionJson = canonicalJson(selected);
  const selectionDigest = await sha256({
    ownerId,
    employeeId: env.TMS_EMPLOYEE_ID,
    workDate: body.work_date,
    timesheetId: sheet.id,
    timesheetVersion: sheet.version,
    selections: selected,
  });
  const actionToken = token();
  const nonceDigest = await sha256(actionToken);
  const createdAt = new Date();
  const expiresAt = new Date(createdAt.getTime() + CHALLENGE_TTL_MS).toISOString();
  await env.DB.prepare("DELETE FROM workspace_challenges WHERE expires_at < ? OR used_at IS NOT NULL").bind(new Date(createdAt.getTime() - CHALLENGE_TTL_MS).toISOString()).run();
  await env.DB.prepare(
    `INSERT INTO workspace_challenges(nonce_digest, owner_id, timesheet_id, work_date, action, expected_timesheet_version, selection_json, selection_digest, expires_at, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  ).bind(nonceDigest, ownerId, sheet.id, body.work_date, selected.length === 1 ? "approve_one" : "approve_batch", sheet.version, selectionJson, selectionDigest, expiresAt, createdAt.toISOString()).run();
  return json({ token: actionToken, expires_at: expiresAt, action: selected.length === 1 ? "approve_one" : "approve_batch", selection_digest: selectionDigest }, 201);
}

function approvalBatch(db, challenge, nonceDigest, ownerId) {
  const selected = JSON.parse(challenge.selection_json);
  const selectionJson = challenge.selection_json;
  const now = new Date().toISOString();
  const count = selected.length;
  const matchesAll = `(
    SELECT COUNT(*) FROM timesheet_entries e
    JOIN json_each(?) j ON e.id = json_extract(j.value, '$.id')
    WHERE e.owner_id = ? AND e.timesheet_id = ? AND e.state = 'draft'
      AND e.version = json_extract(j.value, '$.version')
      AND e.project_code IS json_extract(j.value, '$.projectCode')
      AND e.activity_task_code IS json_extract(j.value, '$.activityTaskCode')
      AND e.client_task_code IS json_extract(j.value, '$.clientTaskCode')
      AND e.task_name = json_extract(j.value, '$.taskName')
      AND e.work_description = json_extract(j.value, '$.workDescription')
      AND e.duration_hundredths = json_extract(j.value, '$.durationHundredths')
  ) = ?`;
  const verifyChallenge = `EXISTS (
    SELECT 1 FROM workspace_challenges c
    WHERE c.nonce_digest = ? AND c.owner_id = ? AND c.used_at IS NULL
      AND c.selection_digest = ? AND c.expires_at > ?
  )`;
  const updateEntries = db.prepare(
    `UPDATE timesheet_entries
     SET state = 'confirmed', version = version + 1,
         confirmation_digest = (SELECT json_extract(j.value, '$.digest') FROM json_each(?) j WHERE json_extract(j.value, '$.id') = timesheet_entries.id),
         updated_at = ?
     WHERE owner_id = ? AND timesheet_id = ? AND state = 'draft'
       AND id IN (SELECT json_extract(j.value, '$.id') FROM json_each(?) j)
       AND ${matchesAll}
       AND EXISTS (SELECT 1 FROM daily_timesheets s WHERE s.id = ? AND s.owner_id = ? AND s.state = 'open' AND s.version = ?)
       AND ${verifyChallenge}`,
  ).bind(selectionJson, now, ownerId, challenge.timesheet_id, selectionJson, selectionJson, ownerId, challenge.timesheet_id, count, challenge.timesheet_id, ownerId, challenge.expected_timesheet_version, nonceDigest, ownerId, challenge.selection_digest, now);
  const updateSheet = db.prepare(
    `UPDATE daily_timesheets SET version = version + 1, updated_at = ?
     WHERE id = ? AND owner_id = ? AND state = 'open' AND version = ?
       AND (SELECT COUNT(*) FROM timesheet_entries e JOIN json_each(?) j ON e.id = json_extract(j.value, '$.id')
            WHERE e.owner_id = ? AND e.timesheet_id = ? AND e.state = 'confirmed'
              AND e.version = json_extract(j.value, '$.version') + 1
              AND e.confirmation_digest = json_extract(j.value, '$.digest')) = ?`,
  ).bind(now, challenge.timesheet_id, ownerId, challenge.expected_timesheet_version, selectionJson, ownerId, challenge.timesheet_id, count);
  const audits = selected.map((entry) => db.prepare(
    `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
     SELECT ?, ?, ?, ?, 'entry_confirmed', ?, ?, ?, ?, ?
     WHERE EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ? AND state = 'confirmed' AND version = ? AND confirmation_digest = ?)
       AND EXISTS (SELECT 1 FROM daily_timesheets WHERE id = ? AND owner_id = ? AND version = ?)`,
  ).bind(crypto.randomUUID(), ownerId, challenge.timesheet_id, entry.id, entry.version, entry.version + 1, entry.digest, nonceDigest, now, entry.id, ownerId, entry.version + 1, entry.digest, challenge.timesheet_id, ownerId, challenge.expected_timesheet_version + 1));
  const useChallenge = db.prepare(
    `UPDATE workspace_challenges SET used_at = ?
     WHERE nonce_digest = ? AND owner_id = ? AND used_at IS NULL AND expires_at > ?
       AND (SELECT COUNT(*) FROM audit_events WHERE idempotency_key = ?) = ?`,
  ).bind(now, nonceDigest, ownerId, now, nonceDigest, count);
  const statements = [];
  const guardId = crypto.randomUUID();
  statements.push(updateEntries);
  appendMutationGuard(statements, db, `${guardId}-entries`, count);
  statements.push(updateSheet);
  appendMutationGuard(statements, db, `${guardId}-sheet`);
  audits.forEach((audit, index) => {
    statements.push(audit);
    appendMutationGuard(statements, db, `${guardId}-audit-${index}`);
  });
  statements.push(useChallenge);
  appendMutationGuard(statements, db, `${guardId}-challenge`);
  return { selected, statements };
}

async function approveChallenge(request, env, ownerId) {
  assertWorkspacePost(request);
  const body = await readJson(request);
  if (!body || typeof body.token !== "string" || body.token.length > 100) return errorResponse("invalid_token", 400);
  const nonceDigest = await sha256(body.token);
  const challenge = await env.DB.prepare(
    "SELECT * FROM workspace_challenges WHERE nonce_digest = ? AND owner_id = ?",
  ).bind(nonceDigest, ownerId).first();
  const now = new Date().toISOString();
  if (!challenge || challenge.used_at) return errorResponse("challenge_unavailable", 409);
  if (challenge.expires_at <= now) return errorResponse("challenge_expired", 410);
  const { selected, statements } = approvalBatch(env.DB, challenge, nonceDigest, ownerId);
  try {
    await env.DB.batch(statements);
  } catch (error) {
    if (!isMutationGuardFailure(error)) throw error;
    return errorResponse("version_conflict", 409, "One or more entries changed; review the current fields again");
  }
  const service = makeService(request, env);
  const summary = await service.getDailySummary(ownerId, env.TMS_EMPLOYEE_ID, challenge.work_date);
  return json({ approved_count: selected.length, timesheet_version: summary.timesheet_version, daily_summary: summary });
}

export async function handleWorkspaceRequest(request, env, ownerId) {
  const url = new URL(request.url);
  if (!env.TMS_EMPLOYEE_ID) return errorResponse("not_configured", 503);
  if (request.method === "GET" && url.pathname === "/workspace") {
    return new Response(WORKSPACE_HTML, { headers: PAGE_HEADERS });
  }
  if (request.method === "GET" && url.pathname === "/api/export") {
    try {
      const date = url.searchParams.get("date");
      if (!date) return errorResponse("work_date_required", 400);
      const service = makeService(request, env);
      await service.ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, date);
      const output = await exportConfirmedDate(env.DB, ownerId, env.TMS_EMPLOYEE_ID, date);
      return new Response(output.bytes, { headers: {
        "content-type": XLSX_TYPE,
        "content-disposition": `attachment; filename*=UTF-8''${encodeURIComponent(output.filename)}`,
        "cache-control": "no-store",
        "x-timesheet-sha256": output.outputDigest,
        "x-confirmed-entry-count": String(output.count),
        "x-content-type-options": "nosniff",
      } });
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "unresolved_required_field" ? 409 : 400, error.message);
      return errorResponse("export_failed", 500);
    }
  }
  if (request.method === "GET" && url.pathname === "/api/backup") {
    try {
      const date = url.searchParams.get("date");
      if (!date) return errorResponse("work_date_required", 400);
      const service = makeService(request, env);
      await service.ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, date);
      const backup = await createDateBackup(env.DB, ownerId, env.TMS_EMPLOYEE_ID, date);
      return Response.json(backup, { headers: {
        "content-type": "application/json; charset=utf-8",
        "content-disposition": `attachment; filename="easy-mail-timesheet-${date}.json"`,
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
      } });
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, 400, error.message);
      return errorResponse("backup_failed", 500);
    }
  }
  if (request.method === "GET" && url.pathname === "/api/favorites") {
    const project = url.searchParams.get("project") ?? "";
    const taskNumber = url.searchParams.get("task") ?? "";
    const [projects, tasks, matchingTasks] = await env.DB.batch([
      env.DB.prepare("SELECT project_code AS code, comment FROM tms_favorite_projects WHERE owner_id = ? ORDER BY project_code LIMIT 500").bind(ownerId),
      env.DB.prepare("SELECT task_number AS number, project_code AS project, comment FROM tms_favorite_tasks WHERE owner_id = ? AND (? = '' OR project_code = ?) ORDER BY task_number LIMIT 500")
        .bind(ownerId, project, project),
      env.DB.prepare("SELECT task_number AS number, project_code AS project, comment FROM tms_favorite_tasks WHERE owner_id = ? AND task_number = ? ORDER BY project_code LIMIT 100")
        .bind(ownerId, taskNumber),
    ]);
    return json({ projects: projects.results ?? [], tasks: tasks.results ?? [], matching_tasks: matchingTasks.results ?? [] });
  }
  if (request.method === "GET" && url.pathname === "/api/knowledge-base/resolve") {
    try {
      return json(await resolveCodes(env.DB, ownerId, {
        project_code: url.searchParams.get("project_code"),
        activity_task_code: url.searchParams.get("activity_task_code"),
        client_task_code: url.searchParams.get("client_task_code"),
      }));
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, 400, error.message);
      return errorResponse("knowledge_base_lookup_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/history-import/preview") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request, MAX_HISTORY_IMPORT_BODY_BYTES);
      const result = await previewHistoricalImport(env.DB, ownerId, body?.source_name, body?.archive_base64);
      return json(result);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : error.code === "body_too_large" ? 413 : 400, error.message);
      return errorResponse("history_import_preview_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/history-import/apply") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request, MAX_HISTORY_IMPORT_BODY_BYTES);
      return json(await applyHistoricalImport(env.DB, ownerId, body?.source_name, body?.archive_base64, body?.preview_id, body?.revision_action), 201);
    } catch (error) {
      if (error instanceof TmsError) {
        const conflict = ["history_import_preview_expired", "history_import_revision_changed", "history_import_revision_choice_required", "history_import_preview_used", "history_import_duplicate"].includes(error.code);
        return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : error.code === "body_too_large" ? 413 : conflict ? 409 : 400, error.message);
      }
      return errorResponse("history_import_apply_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/knowledge-base/mapping") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request);
      const result = await confirmCodeMapping(env.DB, ownerId, body ?? {});
      return json(result, 201);
    } catch (error) {
      if (error instanceof TmsError) {
        if (error.code === "mapping_conflict") return json({ error: { code: error.code, message: error.message, details: error.details } }, 409);
        return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      }
      return errorResponse("knowledge_mapping_save_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/knowledge-base/project-alias") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request);
      return json(await confirmProjectAlias(env.DB, ownerId, body ?? {}), 201);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      return errorResponse("project_alias_save_failed", 500);
    }
  }
  if (request.method === "GET" && url.pathname === "/api/history") {
    const service = makeService(request, env);
    return json({ items: await service.getHistory(ownerId, env.TMS_EMPLOYEE_ID, 30) });
  }
  if (request.method === "GET" && url.pathname === "/api/calendar") {
    const date = url.searchParams.get("date");
    if (!date) return errorResponse("work_date_required", 400);
    await makeService(request, env).ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, date);
    const weekday = new Date(`${date}T00:00:00.000Z`).getUTCDay();
    const row = await env.DB.prepare(
      `SELECT COALESCE((SELECT planned_hundredths FROM calendar_exceptions WHERE owner_id = ? AND employee_id = ? AND work_date = ?),
                       (SELECT planned_hundredths FROM work_calendars WHERE owner_id = ? AND employee_id = ? AND weekday = ?)) AS planned_hundredths`,
    ).bind(ownerId, env.TMS_EMPLOYEE_ID, date, ownerId, env.TMS_EMPLOYEE_ID, weekday).first();
    return json({ work_date: date, planned_hundredths: row?.planned_hundredths ?? null });
  }
  if (request.method === "POST" && url.pathname === "/api/calendar") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request);
      if (!Number.isInteger(body?.planned_hundredths) || body.planned_hundredths < 0 || body.planned_hundredths > 2400) return errorResponse("invalid_norm", 400);
      await makeService(request, env).ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, body.work_date);
      await env.DB.prepare(
        `INSERT INTO calendar_exceptions(owner_id, employee_id, work_date, planned_hundredths) VALUES (?, ?, ?, ?)
         ON CONFLICT(owner_id, employee_id, work_date) DO UPDATE SET planned_hundredths = excluded.planned_hundredths`,
      ).bind(ownerId, env.TMS_EMPLOYEE_ID, body.work_date, body.planned_hundredths).run();
      return json({ work_date: body.work_date, planned_hundredths: body.planned_hundredths });
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      return errorResponse("calendar_update_failed", 500);
    }
  }
  if (request.method === "POST" && (url.pathname === "/api/entries" || url.pathname === "/api/entries/update")) {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request);
      const service = makeService(request, env);
      const common = {
        ownerId,
        employeeId: env.TMS_EMPLOYEE_ID,
        workDate: body?.work_date,
        entry: {
          projectCode: body?.project_code || null,
          activityTaskCode: body?.activity_task_code || null,
          clientTaskCode: body?.client_task_code || null,
          taskName: body?.task_name,
          workDescription: body?.work_description,
          durationHundredths: body?.duration_hundredths,
        },
        idempotencyKey: body?.idempotency_key,
      };
      const result = url.pathname.endsWith("/update")
        ? await service.updateDraftEntry({ ...common, entryId: body?.entry_id, expectedEntryVersion: body?.expected_entry_version, expectedTimesheetVersion: body?.expected_timesheet_version })
        : await service.addDraftEntry({ ...common, expectedTimesheetVersion: body?.expected_timesheet_version });
      return json({ entry: result.entry, daily_summary: result.dailySummary }, 201);
    } catch (error) {
      if (error instanceof TmsError) {
        const status = error.code === "csrf_rejected" ? 403 : error.code === "version_conflict" ? 409 : 400;
        return errorResponse(error.code, status, error.message);
      }
      return errorResponse("entry_save_failed", 500);
    }
  }
  if (request.method === "POST" && ["/api/entries/void", "/api/timesheets/finalize", "/api/timesheets/reopen"].includes(url.pathname)) {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request);
      if (url.pathname === "/api/entries/void") {
        if (typeof body?.entry_id !== "string" || typeof body?.timesheet_id !== "string" ||
            typeof body?.work_date !== "string" || !Number.isInteger(body.expected_entry_version) || body.expected_entry_version < 1 ||
            !Number.isInteger(body.expected_timesheet_version) || body.expected_timesheet_version < 1) return errorResponse("invalid_selection", 400);
        await makeService(request, env).ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, body.work_date);
        const result = await setEntryVoided(env.DB, ownerId, { ...body, employee_id: env.TMS_EMPLOYEE_ID });
        return json({ ...result, daily_summary: await makeService(request, env).getDailySummary(ownerId, env.TMS_EMPLOYEE_ID, body.work_date) });
      }
      if (typeof body?.timesheet_id !== "string" || typeof body?.work_date !== "string" ||
          !Number.isInteger(body.expected_timesheet_version) || body.expected_timesheet_version < 1) return errorResponse("invalid_selection", 400);
      await makeService(request, env).ensureTimesheet(ownerId, env.TMS_EMPLOYEE_ID, body.work_date);
      const nextState = url.pathname.endsWith("/finalize") ? "finalized" : "open";
      const result = await setTimesheetState(env.DB, ownerId, env.TMS_EMPLOYEE_ID, body, nextState);
      return json({ ...result, daily_summary: await makeService(request, env).getDailySummary(ownerId, env.TMS_EMPLOYEE_ID, body.work_date) });
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : error.code.startsWith("version_conflict") ? 409 : 400, error.message);
      return errorResponse("timesheet_action_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/restore") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request, MAX_BODY_BYTES);
      const result = await restoreDateBackup(env.DB, ownerId, env.TMS_EMPLOYEE_ID, body?.backup, new URL(request.url).origin);
      return json({ ...result, daily_summary: await makeService(request, env).getDailySummary(ownerId, env.TMS_EMPLOYEE_ID, body.backup.work_date) }, 201);
    } catch (error) {
      if (error instanceof TmsError) {
        const status = error.code === "csrf_rejected" ? 403 : error.code === "backup_scope_mismatch" ? 403 : error.code === "backup_already_restored" ? 409 : error.code === "body_too_large" ? 413 : 400;
        return errorResponse(error.code, status, error.message);
      }
      return errorResponse("restore_failed", 500);
    }
  }
  if (request.method === "GET" && url.pathname === "/api/timesheets") {
    try {
      return await getWorkspaceState(request, env, ownerId);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, 400, error.message);
      return errorResponse("internal_error", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/approval-challenges") {
    try {
      return await createApprovalChallenge(request, env, ownerId);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      return errorResponse("internal_error", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/approvals") {
    try {
      return await approveChallenge(request, env, ownerId);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      return errorResponse("internal_error", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/settings/import-preview") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request, MAX_BODY_BYTES);
      return json(await previewLegacySettings(env.DB, ownerId, body?.settings));
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : 400, error.message);
      return errorResponse("settings_import_failed", 500);
    }
  }
  if (request.method === "POST" && url.pathname === "/api/settings/import-apply") {
    try {
      assertWorkspacePost(request);
      const body = await readJson(request, MAX_BODY_BYTES);
      const result = await applyLegacySettings(env.DB, ownerId, body?.settings, body?.choices);
      return json(result);
    } catch (error) {
      if (error instanceof TmsError) return errorResponse(error.code, error.code === "csrf_rejected" ? 403 : error.code === "settings_changed_retry_preview" ? 409 : 400, error.message);
      return errorResponse("settings_import_failed", 500);
    }
  }
  return errorResponse("not_found", 404);
}
