import { buildDailySummaryFromTotals } from "./summary.mjs";
import { canonicalJson, sha256, TmsError, TmsRepository } from "./repository.mjs";

function validateDate(workDate) {
  if (
    typeof workDate !== "string" ||
    !/^\d{4}-\d{2}-\d{2}$/.test(workDate) ||
    Number.isNaN(Date.parse(`${workDate}T00:00:00Z`)) ||
    new Date(`${workDate}T00:00:00.000Z`).toISOString().slice(0, 10) !== workDate
  ) {
    throw new TmsError("invalid_work_date", "Work date must be YYYY-MM-DD");
  }
}

function validateEntry(entry) {
  if (!entry || typeof entry !== "object") throw new TmsError("invalid_entry", "Entry is required");
  for (const field of ["taskName", "workDescription"]) {
    if (typeof entry[field] !== "string" || !entry[field].trim() || entry[field].length > 5000) {
      throw new TmsError("invalid_entry", `${field} is required and must be at most 5000 characters`);
    }
  }
  if (!Number.isInteger(entry.durationHundredths) || entry.durationHundredths < 1 || entry.durationHundredths > 2400) {
    throw new TmsError("invalid_duration", "Duration must be between 0.01 and 24 hours in hundredths");
  }
  for (const field of ["projectCode", "activityTaskCode", "clientTaskCode"]) {
    if (entry[field] != null && (typeof entry[field] !== "string" || entry[field].length > 100)) {
      throw new TmsError("invalid_entry", `${field} must be a string of at most 100 characters`);
    }
  }
}

export class TmsService {
  constructor(db, { workspaceBaseUrl }) {
    this.db = db;
    this.repository = new TmsRepository(db);
    this.workspaceBaseUrl = workspaceBaseUrl;
  }

  async ensureTimesheet(ownerId, employeeId, workDate) {
    validateDate(workDate);
    return this.repository.ensureTimesheet(ownerId, employeeId, workDate);
  }

  async getTimesheet(ownerId, employeeId, workDate) {
    validateDate(workDate);
    return this.repository.getTimesheet(ownerId, employeeId, workDate);
  }

  async getHistory(ownerId, employeeId, limit = 30) {
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw new TmsError("invalid_limit", "History limit must be between 1 and 100");
    }
    return this.repository.getHistory(ownerId, employeeId, limit);
  }

  async getDailySummary(ownerId, employeeId, workDate) {
    const sheet = await this.ensureTimesheet(ownerId, employeeId, workDate);
    const snapshot = await this.repository.getTimesheetSnapshot(ownerId, employeeId, workDate);
    return buildDailySummaryFromTotals(snapshot.totals, this.workspaceBaseUrl);
  }

  async getTimesheetView(ownerId, employeeId, workDate) {
    await this.ensureTimesheet(ownerId, employeeId, workDate);
    const snapshot = await this.repository.getTimesheetSnapshot(ownerId, employeeId, workDate);
    return {
      timesheet: { ...snapshot.sheet, entries: snapshot.entries },
      dailySummary: buildDailySummaryFromTotals(snapshot.totals, this.workspaceBaseUrl),
    };
  }

  async addDraftEntry(input) {
    validateDate(input.workDate);
    validateEntry(input.entry);
    if (typeof input.idempotencyKey !== "string" || input.idempotencyKey.length < 8 || input.idempotencyKey.length > 200) {
      throw new TmsError("invalid_idempotency_key", "Idempotency key must be 8–200 characters");
    }
    if (!Number.isInteger(input.expectedTimesheetVersion) || input.expectedTimesheetVersion < 1) {
      throw new TmsError("invalid_version", "Expected timesheet version is required");
    }

    const sheet = await this.ensureTimesheet(input.ownerId, input.employeeId, input.workDate);
    const request = {
      ownerId: input.ownerId,
      employeeId: input.employeeId,
      workDate: input.workDate,
      entry: {
        projectCode: input.entry.projectCode ?? null,
        activityTaskCode: input.entry.activityTaskCode ?? null,
        clientTaskCode: input.entry.clientTaskCode ?? null,
        taskName: input.entry.taskName.trim(),
        workDescription: input.entry.workDescription.trim(),
        durationHundredths: input.entry.durationHundredths,
      },
      idempotencyKey: input.idempotencyKey,
      expectedTimesheetVersion: input.expectedTimesheetVersion,
      timesheetId: sheet.id,
    };
    const requestDigest = await sha256(canonicalJson({
      employeeId: request.employeeId,
      workDate: request.workDate,
      entry: request.entry,
      expectedTimesheetVersion: request.expectedTimesheetVersion,
    }));
    const result = await this.repository.addDraft(request, requestDigest);
    const latest = await this.repository.getTimesheetSnapshot(input.ownerId, input.employeeId, input.workDate);
    return {
      ...result,
      changedEntryHours: result.entry.durationHundredths / 100,
      dailySummary: buildDailySummaryFromTotals(latest.totals, this.workspaceBaseUrl),
    };
  }

  async updateDraftEntry(input) {
    validateDate(input.workDate);
    validateEntry(input.entry);
    if (typeof input.idempotencyKey !== "string" || input.idempotencyKey.length < 8 || input.idempotencyKey.length > 200) {
      throw new TmsError("invalid_idempotency_key", "Idempotency key must be 8–200 characters");
    }
    if (!Number.isInteger(input.expectedTimesheetVersion) || input.expectedTimesheetVersion < 1 ||
        !Number.isInteger(input.expectedEntryVersion) || input.expectedEntryVersion < 1) {
      throw new TmsError("invalid_version", "Expected entry and timesheet versions are required");
    }
    const sheet = await this.ensureTimesheet(input.ownerId, input.employeeId, input.workDate);
    const request = {
      ...input,
      timesheetId: sheet.id,
      entry: {
        projectCode: input.entry.projectCode ?? null,
        activityTaskCode: input.entry.activityTaskCode ?? null,
        clientTaskCode: input.entry.clientTaskCode ?? null,
        taskName: input.entry.taskName.trim(),
        workDescription: input.entry.workDescription.trim(),
        durationHundredths: input.entry.durationHundredths,
      },
    };
    const requestDigest = await sha256(canonicalJson({
      entryId: request.entryId,
      employeeId: request.employeeId,
      workDate: request.workDate,
      entry: request.entry,
      expectedEntryVersion: request.expectedEntryVersion,
      expectedTimesheetVersion: request.expectedTimesheetVersion,
    }));
    const result = await this.repository.updateDraft(request, requestDigest);
    const latest = await this.repository.getTimesheetSnapshot(input.ownerId, input.employeeId, input.workDate);
    return {
      ...result,
      changedEntryHours: result.entry.durationHundredths / 100,
      dailySummary: buildDailySummaryFromTotals(latest.totals, this.workspaceBaseUrl),
    };
  }
}
