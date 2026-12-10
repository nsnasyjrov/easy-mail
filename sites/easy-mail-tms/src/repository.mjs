const PENDING_RESULT = "__pending__";

export class TmsError extends Error {
  constructor(code, message, details = {}) {
    super(message);
    this.name = "TmsError";
    this.code = code;
    this.details = details;
  }
}

const isoNow = () => new Date().toISOString();
const id = () => crypto.randomUUID();

export function canonicalJson(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

export async function sha256(value) {
  const bytes = new TextEncoder().encode(typeof value === "string" ? value : canonicalJson(value));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function mapEntry(row) {
  if (!row) return null;
  return {
    id: row.id,
    timesheetId: row.timesheet_id,
    projectCode: row.project_code,
    activityTaskCode: row.activity_task_code,
    clientTaskCode: row.client_task_code,
    taskName: row.task_name,
    workDescription: row.work_description,
    durationHundredths: row.duration_hundredths,
    state: row.state,
    version: row.version,
    confirmationDigest: row.confirmation_digest,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}

export function appendMutationGuard(statements, db, operationId, expectedChanges = 1) {
  statements.push(db.prepare(
    `INSERT INTO mutation_guards(operation_id, success)
     VALUES (?, CASE WHEN changes() = ? THEN 1 ELSE 0 END)`,
  ).bind(operationId, expectedChanges));
  statements.push(db.prepare("DELETE FROM mutation_guards WHERE operation_id = ?").bind(operationId));
}

export function isMutationGuardFailure(error) {
  return error instanceof Error && error.message.includes("mutation_guard_success");
}

function pendingResult(claimToken) {
  return `${PENDING_RESULT}:${claimToken}`;
}

export class TmsRepository {
  constructor(db) {
    this.db = db;
  }

  async ensureTimesheet(ownerId, employeeId, workDate) {
    const now = isoNow();
    await this.db.batch([
      this.db.prepare(
        "INSERT INTO employee_profiles(owner_id, employee_id, timezone, created_at) VALUES (?, ?, 'Europe/Moscow', ?) ON CONFLICT(owner_id, employee_id) DO NOTHING",
      ).bind(ownerId, employeeId, now),
      this.db.prepare(
        "INSERT INTO daily_timesheets(id, owner_id, employee_id, work_date, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(owner_id, employee_id, work_date) DO NOTHING",
      ).bind(id(), ownerId, employeeId, workDate, now, now),
    ]);
    return this.getTimesheet(ownerId, employeeId, workDate);
  }

  async getTimesheet(ownerId, employeeId, workDate) {
    const snapshot = await this.getTimesheetSnapshot(ownerId, employeeId, workDate);
    return snapshot ? { ...snapshot.sheet, entries: snapshot.entries } : null;
  }

  async getTimesheetSnapshot(ownerId, employeeId, workDate) {
    const weekday = new Date(`${workDate}T00:00:00.000Z`).getUTCDay();
    const [sheetResult, entryResult, summaryResult] = await this.db.batch([
      this.db.prepare("SELECT * FROM daily_timesheets WHERE owner_id = ? AND employee_id = ? AND work_date = ?").bind(ownerId, employeeId, workDate),
      this.db.prepare(
        `SELECT e.* FROM timesheet_entries e JOIN daily_timesheets s ON s.id = e.timesheet_id
         WHERE e.owner_id = ? AND s.owner_id = ? AND s.employee_id = ? AND s.work_date = ? ORDER BY e.created_at, e.id`,
      ).bind(ownerId, ownerId, employeeId, workDate),
      this.db.prepare(
        `SELECT s.work_date, s.version,
           COALESCE(SUM(CASE WHEN e.state <> 'voided' THEN e.duration_hundredths ELSE 0 END), 0) AS added,
           COALESCE(SUM(CASE WHEN e.state = 'confirmed' THEN e.duration_hundredths ELSE 0 END), 0) AS confirmed,
           COALESCE(SUM(CASE WHEN e.state = 'draft' THEN e.duration_hundredths ELSE 0 END), 0) AS draft,
           (SELECT c.planned_hundredths FROM calendar_exceptions c WHERE c.owner_id = s.owner_id AND c.employee_id = s.employee_id AND c.work_date = s.work_date) AS exception_norm,
           (SELECT c.planned_hundredths FROM work_calendars c WHERE c.owner_id = s.owner_id AND c.employee_id = s.employee_id AND c.weekday = ?) AS weekday_norm
         FROM daily_timesheets s LEFT JOIN timesheet_entries e ON e.owner_id = s.owner_id AND e.timesheet_id = s.id
         WHERE s.owner_id = ? AND s.employee_id = ? AND s.work_date = ? GROUP BY s.id`,
      ).bind(weekday, ownerId, employeeId, workDate),
    ]);
    const sheet = sheetResult.results?.[0] ?? null;
    if (!sheet) return null;
    const rows = entryResult.results ?? [];
    return { sheet, rows, entries: rows.map(mapEntry), totals: summaryResult.results?.[0] ?? null };
  }

  async getHistory(ownerId, employeeId, limit = 30) {
    const { results } = await this.db.prepare(
      "SELECT * FROM daily_timesheets WHERE owner_id = ? AND employee_id = ? ORDER BY work_date DESC LIMIT ?",
    ).bind(ownerId, employeeId, limit).all();
    return results;
  }

  async findIdempotency(ownerId, key) {
    return this.db.prepare(
      "SELECT request_digest, result_json FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ?",
    ).bind(ownerId, key).first();
  }

  async addDraft(input, requestDigest) {
    const currentRecord = await this.findIdempotency(input.ownerId, input.idempotencyKey);
    if (currentRecord) return this.readReplay(currentRecord, requestDigest);

    const now = isoNow();
    const entryId = id();
    const entry = {
      id: entryId,
      timesheetId: input.timesheetId,
      projectCode: input.entry.projectCode ?? null,
      activityTaskCode: input.entry.activityTaskCode ?? null,
      clientTaskCode: input.entry.clientTaskCode ?? null,
      taskName: input.entry.taskName,
      workDescription: input.entry.workDescription,
      durationHundredths: input.entry.durationHundredths,
      state: "draft",
      version: 1,
      confirmationDigest: null,
      createdAt: now,
      updatedAt: now,
    };
    const claimToken = id();
    const pending = pendingResult(claimToken);
    const resultJson = JSON.stringify({ entry, timesheetVersion: input.expectedTimesheetVersion + 1 });
    const idem = this.db.prepare(
      "INSERT INTO idempotency_records(owner_id, idempotency_key, request_digest, result_json, created_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(owner_id, idempotency_key) DO NOTHING",
    ).bind(input.ownerId, input.idempotencyKey, requestDigest, pending, now);
    const advanceSheet = this.db.prepare(
      `UPDATE daily_timesheets SET version = version + 1, updated_at = ?
       WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open'
         AND EXISTS (SELECT 1 FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ? AND request_digest = ? AND result_json = ?)
       RETURNING version`,
    ).bind(now, input.timesheetId, input.ownerId, input.expectedTimesheetVersion, input.ownerId, input.idempotencyKey, requestDigest, pending);
    const insertEntry = this.db.prepare(
      `INSERT INTO timesheet_entries(id, owner_id, timesheet_id, project_code, activity_task_code, client_task_code, task_name, work_description, duration_hundredths, state, version, created_at, updated_at)
       SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', 1, ?, ?
       WHERE EXISTS (SELECT 1 FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ? AND request_digest = ? AND result_json = ?)
         AND changes() = 1
         AND EXISTS (SELECT 1 FROM daily_timesheets WHERE id = ? AND version = ? AND owner_id = ?)`,
    ).bind(entryId, input.ownerId, input.timesheetId, entry.projectCode, entry.activityTaskCode, entry.clientTaskCode, entry.taskName, entry.workDescription, entry.durationHundredths, now, now, input.ownerId, input.idempotencyKey, requestDigest, pending, input.timesheetId, input.expectedTimesheetVersion + 1, input.ownerId);
    const audit = this.db.prepare(
      `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
       SELECT ?, ?, ?, ?, 'entry_drafted', ?, ?, ?, ?, ?
       WHERE EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ?)`,
    ).bind(id(), input.ownerId, input.timesheetId, entryId, input.expectedTimesheetVersion, input.expectedTimesheetVersion + 1, requestDigest, input.idempotencyKey, now, entryId, input.ownerId);
    const finishIdem = this.db.prepare(
      "UPDATE idempotency_records SET result_json = ? WHERE owner_id = ? AND idempotency_key = ? AND request_digest = ? AND result_json = ? AND EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ?)",
    ).bind(resultJson, input.ownerId, input.idempotencyKey, requestDigest, pending, entryId, input.ownerId);
    const cleanupPending = this.db.prepare(
      "DELETE FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ? AND result_json = ?",
    ).bind(input.ownerId, input.idempotencyKey, pending);

    const statements = [idem];
    appendMutationGuard(statements, this.db, `${claimToken}-claim`);
    statements.push(advanceSheet);
    appendMutationGuard(statements, this.db, `${claimToken}-sheet`);
    statements.push(insertEntry);
    appendMutationGuard(statements, this.db, `${claimToken}-entry`);
    statements.push(audit);
    appendMutationGuard(statements, this.db, `${claimToken}-audit`);
    statements.push(finishIdem);
    appendMutationGuard(statements, this.db, `${claimToken}-idempotency`);
    statements.push(cleanupPending);
    try {
      await this.db.batch(statements);
      const saved = await this.db.prepare("SELECT * FROM timesheet_entries WHERE id = ? AND owner_id = ?").bind(entryId, input.ownerId).first();
      return { entry: mapEntry(saved), timesheetVersion: input.expectedTimesheetVersion + 1, idempotentReplay: false };
    } catch (error) {
      if (!isMutationGuardFailure(error)) throw error;
    }

    const after = await this.findIdempotency(input.ownerId, input.idempotencyKey);
    if (after) return this.readReplay(after, requestDigest);
    const sheet = await this.getTimesheet(input.ownerId, input.employeeId, input.workDate);
    throw new TmsError("version_conflict", "Timesheet version changed", {
      expectedVersion: input.expectedTimesheetVersion,
      currentVersion: sheet?.version ?? null,
    });
  }

  async updateDraft(input, requestDigest) {
    const currentRecord = await this.findIdempotency(input.ownerId, input.idempotencyKey);
    if (currentRecord) return this.readReplay(currentRecord, requestDigest);

    const now = isoNow();
    const entry = {
      id: input.entryId,
      timesheetId: input.timesheetId,
      projectCode: input.entry.projectCode ?? null,
      activityTaskCode: input.entry.activityTaskCode ?? null,
      clientTaskCode: input.entry.clientTaskCode ?? null,
      taskName: input.entry.taskName,
      workDescription: input.entry.workDescription,
      durationHundredths: input.entry.durationHundredths,
      state: "draft",
      version: input.expectedEntryVersion + 1,
      confirmationDigest: null,
      updatedAt: now,
    };
    const claimToken = id();
    const pending = pendingResult(claimToken);
    const resultJson = JSON.stringify({ entry, timesheetVersion: input.expectedTimesheetVersion + 1 });
    const idem = this.db.prepare(
      "INSERT INTO idempotency_records(owner_id, idempotency_key, request_digest, result_json, created_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(owner_id, idempotency_key) DO NOTHING",
    ).bind(input.ownerId, input.idempotencyKey, requestDigest, pending, now);
    const updateEntry = this.db.prepare(
      `UPDATE timesheet_entries
       SET project_code = ?, activity_task_code = ?, client_task_code = ?, task_name = ?, work_description = ?, duration_hundredths = ?, state = 'draft', version = version + 1, confirmation_digest = NULL, updated_at = ?
       WHERE id = ? AND owner_id = ? AND timesheet_id = ? AND version = ? AND state IN ('draft', 'confirmed')
         AND EXISTS (SELECT 1 FROM daily_timesheets WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open')
         AND EXISTS (SELECT 1 FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ? AND request_digest = ? AND result_json = ?)
       RETURNING version`,
    ).bind(entry.projectCode, entry.activityTaskCode, entry.clientTaskCode, entry.taskName, entry.workDescription, entry.durationHundredths, now, entry.id, input.ownerId, input.timesheetId, input.expectedEntryVersion, input.timesheetId, input.ownerId, input.expectedTimesheetVersion, input.ownerId, input.idempotencyKey, requestDigest, pending);
    const updateSheet = this.db.prepare(
      `UPDATE daily_timesheets SET version = version + 1, updated_at = ?
       WHERE id = ? AND owner_id = ? AND version = ? AND state = 'open'
         AND EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ? AND version = ? AND state = 'draft')
       RETURNING version`,
    ).bind(now, input.timesheetId, input.ownerId, input.expectedTimesheetVersion, entry.id, input.ownerId, input.expectedEntryVersion + 1);
    const audit = this.db.prepare(
      `INSERT INTO audit_events(id, owner_id, timesheet_id, entry_id, action, prior_version, new_version, payload_digest, idempotency_key, created_at)
       SELECT ?, ?, ?, ?, 'entry_updated', ?, ?, ?, ?, ?
       WHERE EXISTS (SELECT 1 FROM timesheet_entries WHERE id = ? AND owner_id = ? AND version = ?)`,
    ).bind(id(), input.ownerId, input.timesheetId, entry.id, input.expectedTimesheetVersion, input.expectedTimesheetVersion + 1, requestDigest, input.idempotencyKey, now, entry.id, input.ownerId, input.expectedEntryVersion + 1);
    const finishIdem = this.db.prepare(
      "UPDATE idempotency_records SET result_json = ? WHERE owner_id = ? AND idempotency_key = ? AND request_digest = ? AND result_json = ? AND EXISTS (SELECT 1 FROM audit_events WHERE entry_id = ? AND idempotency_key = ?)",
    ).bind(resultJson, input.ownerId, input.idempotencyKey, requestDigest, pending, entry.id, input.idempotencyKey);
    const cleanupPending = this.db.prepare(
      "DELETE FROM idempotency_records WHERE owner_id = ? AND idempotency_key = ? AND result_json = ?",
    ).bind(input.ownerId, input.idempotencyKey, pending);

    const statements = [idem];
    appendMutationGuard(statements, this.db, `${claimToken}-claim`);
    statements.push(updateEntry);
    appendMutationGuard(statements, this.db, `${claimToken}-entry`);
    statements.push(updateSheet);
    appendMutationGuard(statements, this.db, `${claimToken}-sheet`);
    statements.push(audit);
    appendMutationGuard(statements, this.db, `${claimToken}-audit`);
    statements.push(finishIdem);
    appendMutationGuard(statements, this.db, `${claimToken}-idempotency`);
    statements.push(cleanupPending);
    try {
      await this.db.batch(statements);
      const saved = await this.db.prepare("SELECT * FROM timesheet_entries WHERE id = ? AND owner_id = ?").bind(entry.id, input.ownerId).first();
      return { entry: mapEntry(saved), timesheetVersion: input.expectedTimesheetVersion + 1, idempotentReplay: false };
    } catch (error) {
      if (!isMutationGuardFailure(error)) throw error;
    }

    const after = await this.findIdempotency(input.ownerId, input.idempotencyKey);
    if (after) return this.readReplay(after, requestDigest);
    const sheet = await this.getTimesheet(input.ownerId, input.employeeId, input.workDate);
    const currentEntryRow = await this.db.prepare("SELECT * FROM timesheet_entries WHERE owner_id = ? AND id = ? AND timesheet_id = ?")
      .bind(input.ownerId, input.entryId, input.timesheetId).first();
    throw new TmsError("version_conflict", "Entry or timesheet version changed", {
      expectedEntryVersion: input.expectedEntryVersion,
      expectedTimesheetVersion: input.expectedTimesheetVersion,
      currentVersion: sheet?.version ?? null,
      currentEntry: mapEntry(currentEntryRow),
    });
  }

  readReplay(record, requestDigest) {
    if (record.request_digest !== requestDigest) {
      throw new TmsError("idempotency_conflict", "Idempotency key was already used with a different payload");
    }
    if (record.result_json.startsWith(`${PENDING_RESULT}:`)) {
      throw new TmsError("operation_in_progress", "Idempotent operation is still being recorded");
    }
    return { ...JSON.parse(record.result_json), idempotentReplay: true };
  }
}
