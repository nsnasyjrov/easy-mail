import { TmsError } from "./repository.mjs";
import { TmsService } from "./service.mjs";
import { createDateBackup } from "./backup.mjs";
import { digestBytes, exportConfirmedDate, XLSX_TYPE } from "./export.mjs";
import { resolveCodes } from "./knowledge-base.mjs";
import { initializeSyntheticFixtures } from "./staging-fixtures.mjs";

const PROTOCOL_VERSION = "2026-07-28";
const MAX_BODY_BYTES = 32 * 1024;

const dateSchema = { type: "string", format: "date", pattern: "^\\d{4}-\\d{2}-\\d{2}$" };
const shortText = { type: "string", minLength: 1, maxLength: 5000 };
const optionalCode = { type: "string", minLength: 1, maxLength: 100 };
const entryProperties = {
  project_code: optionalCode,
  activity_task_code: optionalCode,
  client_task_code: optionalCode,
  task_name: shortText,
  work_description: shortText,
  duration_hundredths: { type: "integer", minimum: 1, maximum: 2400 },
};
const requiredEntry = ["task_name", "work_description", "duration_hundredths"];

const TOOL_DEFINITIONS = [
  { name: "tms_get_current", description: "Get today's persistent timesheet for this authenticated user.", inputSchema: schema({}, []) },
  { name: "tms_get_by_date", description: "Get or lazily create a persistent timesheet for one date.", inputSchema: schema({ work_date: dateSchema }, ["work_date"]) },
  { name: "tms_resolve_codes", description: "Resolve exact project, GT, and INC identifiers from confirmed mappings. Historical observations and imported favorites are evidence or suggestions only; ambiguous and unknown codes are never guessed.", inputSchema: schema({
    project_code: optionalCode,
    activity_task_code: optionalCode,
    client_task_code: optionalCode,
  }, []) },
  {
    name: "tms_add_draft_entry",
    description: "Add work to a draft. Returns current daily totals and the Workspace link; approval remains a separate user action in Workspace.",
    inputSchema: schema({
      work_date: dateSchema,
      ...entryProperties,
      idempotency_key: { type: "string", minLength: 8, maxLength: 200 },
      expected_timesheet_version: { type: "integer", minimum: 1 },
    }, ["work_date", ...requiredEntry, "idempotency_key", "expected_timesheet_version"]),
  },
  {
    name: "tms_update_draft_entry",
    description: "Edit an entry. Any edit clears its previous approval and returns it to draft. Returns current daily totals and Workspace link.",
    inputSchema: schema({
      work_date: dateSchema,
      entry_id: { type: "string", minLength: 1, maxLength: 100 },
      expected_entry_version: { type: "integer", minimum: 1 },
      expected_timesheet_version: { type: "integer", minimum: 1 },
      ...entryProperties,
      idempotency_key: { type: "string", minLength: 8, maxLength: 200 },
    }, ["work_date", "entry_id", "expected_entry_version", "expected_timesheet_version", ...requiredEntry, "idempotency_key"]),
  },
  { name: "tms_get_pending_entries", description: "List draft entries awaiting user review for one date.", inputSchema: schema({ work_date: dateSchema }, ["work_date"]) },
  { name: "tms_get_daily_summary", description: "Get current added, confirmed, draft, norm and remaining hours for one date.", inputSchema: schema({ work_date: dateSchema }, ["work_date"]) },
  { name: "tms_get_history", description: "List recent daily timesheets for the authenticated employee.", inputSchema: schema({ limit: { type: "integer", minimum: 1, maximum: 100 } }, []) },
  { name: "tms_search_tasks", description: "Search synthetic/authorized project and task registries by text.", inputSchema: schema({ query: { type: "string", minLength: 1, maxLength: 200 }, limit: { type: "integer", minimum: 1, maximum: 50 } }, ["query"]) },
  { name: "tms_export_confirmed_date", description: "Export confirmed entries for one work date as XLSX.", inputSchema: schema({ work_date: dateSchema }, ["work_date"]) },
  { name: "tms_download_backup", description: "Download a portable backup of one work date. Restore creates drafts and requires fresh approval.", inputSchema: schema({ work_date: dateSchema }, ["work_date"]) },
];

function schema(properties, required) {
  return { type: "object", properties, required, additionalProperties: false };
}

function response(id, result) {
  return Response.json({ jsonrpc: "2.0", id, result }, { headers: { "cache-control": "no-store" } });
}

function toolResult(id, value, isError = false) {
  if (value?.mcpResource) {
    const resource = value.mcpResource;
    return response(id, {
      content: [{ type: "resource", resource: {
        uri: resource.uri,
        mimeType: resource.mimeType,
        blob: resource.blob,
      } }],
      structuredContent: value.structuredContent,
    });
  }
  return response(id, {
    content: [{ type: "text", text: JSON.stringify(value) }],
    structuredContent: value,
    ...(isError ? { isError: true } : {}),
  });
}

function validateArgs(name, args) {
  const tool = TOOL_DEFINITIONS.find((item) => item.name === name);
  if (!tool) return "unknown_tool";
  if (!args || typeof args !== "object" || Array.isArray(args)) return "arguments_must_be_object";
  for (const key of tool.inputSchema.required) if (!(key in args)) return `missing_required_argument:${key}`;
  for (const key of Object.keys(args)) if (!(key in tool.inputSchema.properties)) return `unexpected_argument:${key}`;
  for (const [key, value] of Object.entries(args)) {
    const property = tool.inputSchema.properties[key];
    if (property.type === "string" && (typeof value !== "string" || value.length > (property.maxLength ?? 5000) || value.length < (property.minLength ?? 0))) return `invalid_argument:${key}`;
    if (property.type === "integer" && (!Number.isInteger(value) || value < (property.minimum ?? -Infinity) || value > (property.maximum ?? Infinity))) return `invalid_argument:${key}`;
  }
  return null;
}

function currentDate(timeZone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const fields = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${fields.year}-${fields.month}-${fields.day}`;
}

async function boundedText(request) {
  const declared = Number(request.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) return null;
  const reader = request.body?.getReader();
  if (!reader) return "";
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
}

async function callTool(name, args, request, env) {
  const ownerId = request.headers.get("oai-authenticated-user-id")?.trim();
  const employeeId = env.TMS_EMPLOYEE_ID;
  if (!ownerId || !employeeId) throw new TmsError("not_configured", "TMS identity is not configured");
  const date = args.work_date ?? currentDate(env.TMS_TIMEZONE ?? "Europe/Moscow");
  if (env.TMS_STAGING_FIXTURES === "1") {
    await initializeSyntheticFixtures(env.DB, ownerId, employeeId, date);
  }
  const service = new TmsService(env.DB, { workspaceBaseUrl: new URL(request.url).origin });

  switch (name) {
    case "tms_resolve_codes":
      return resolveCodes(env.DB, ownerId, args);
    case "tms_get_current":
    case "tms_get_by_date": {
      const workDate = name === "tms_get_current" ? currentDate(env.TMS_TIMEZONE ?? "Europe/Moscow") : date;
      const view = await service.getTimesheetView(ownerId, employeeId, workDate);
      return { timesheet: view.timesheet, daily_summary: view.dailySummary };
    }
    case "tms_add_draft_entry": {
      const result = await service.addDraftEntry({
        ownerId,
        employeeId,
        workDate: date,
        entry: {
          projectCode: args.project_code,
          activityTaskCode: args.activity_task_code,
          clientTaskCode: args.client_task_code,
          taskName: args.task_name,
          workDescription: args.work_description,
          durationHundredths: args.duration_hundredths,
        },
        idempotencyKey: args.idempotency_key,
        expectedTimesheetVersion: args.expected_timesheet_version,
      });
      return {
        entry: result.entry,
        changed_entry_hours: result.changedEntryHours,
        daily_summary: result.dailySummary,
        idempotent_replay: result.idempotentReplay,
      };
    }
    case "tms_update_draft_entry": {
      const result = await service.updateDraftEntry({
        ownerId,
        employeeId,
        workDate: date,
        entryId: args.entry_id,
        expectedEntryVersion: args.expected_entry_version,
        expectedTimesheetVersion: args.expected_timesheet_version,
        idempotencyKey: args.idempotency_key,
        entry: {
          projectCode: args.project_code,
          activityTaskCode: args.activity_task_code,
          clientTaskCode: args.client_task_code,
          taskName: args.task_name,
          workDescription: args.work_description,
          durationHundredths: args.duration_hundredths,
        },
      });
      return {
        entry: result.entry,
        changed_entry_hours: result.changedEntryHours,
        daily_summary: result.dailySummary,
        idempotent_replay: result.idempotentReplay,
      };
    }
    case "tms_get_daily_summary":
      return service.getDailySummary(ownerId, employeeId, date);
    case "tms_get_pending_entries": {
      const sheet = await service.ensureTimesheet(ownerId, employeeId, date);
      return { work_date: date, entries: sheet.entries.filter((entry) => entry.state === "draft") };
    }
    case "tms_get_history":
      return { items: await service.getHistory(ownerId, employeeId, args.limit ?? 30) };
    case "tms_search_tasks": {
      const like = `%${args.query.replace(/[\\%_]/g, "\\$&")}%`;
      const limit = args.limit ?? 20;
      const [projects, activityTasks, clientTasks] = await Promise.all([
        env.DB.prepare("SELECT project_code AS code, project_name AS name FROM projects WHERE owner_id = ? AND project_name LIKE ? ESCAPE '\\' ORDER BY project_code LIMIT ?").bind(ownerId, like, limit).all(),
        env.DB.prepare("SELECT task_code AS code, task_name AS name FROM activity_tasks WHERE owner_id = ? AND task_name LIKE ? ESCAPE '\\' ORDER BY task_code LIMIT ?").bind(ownerId, like, limit).all(),
        env.DB.prepare("SELECT task_code AS code, task_name AS name FROM client_tasks WHERE owner_id = ? AND task_name LIKE ? ESCAPE '\\' ORDER BY task_code LIMIT ?").bind(ownerId, like, limit).all(),
      ]);
      return { projects: projects.results, activity_tasks: activityTasks.results, client_tasks: clientTasks.results };
    }
    case "tms_export_confirmed_date": {
      await service.ensureTimesheet(ownerId, employeeId, date);
      const output = await exportConfirmedDate(env.DB, ownerId, employeeId, date);
      const hash = output.outputDigest ?? await digestBytes(output.bytes);
      let binary = "";
      for (let offset = 0; offset < output.bytes.length; offset += 0x8000) {
        binary += String.fromCharCode(...output.bytes.subarray(offset, offset + 0x8000));
      }
      return {
        mcpResource: {
          uri: `urn:easy-mail-tms:xlsx:${date}:${hash}`,
          mimeType: XLSX_TYPE,
          blob: btoa(binary),
        },
        structuredContent: { work_date: date, confirmed_entry_count: output.count, sha256: hash, mime_type: XLSX_TYPE },
      };
    }
    case "tms_download_backup":
      await service.ensureTimesheet(ownerId, employeeId, date);
      return await createDateBackup(env.DB, ownerId, employeeId, date);
    default:
      throw new TmsError("unknown_tool", "Tool is not available");
  }
}

export async function handleMcp(request, env) {
  if (!request.headers.get("content-type")?.toLowerCase().startsWith("application/json")) {
    return new Response("JSON required", { status: 415 });
  }
  let text;
  try {
    text = await boundedText(request);
  } catch {
    return new Response("Invalid request body", { status: 400 });
  }
  if (text === null) return new Response("Request too large", { status: 413 });
  let message;
  try {
    message = JSON.parse(text);
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }
  if (!message || typeof message !== "object" || message.jsonrpc !== "2.0" || typeof message.method !== "string") {
    return Response.json({ jsonrpc: "2.0", id: message?.id, error: { code: -32600, message: "Invalid JSON-RPC request" } }, { status: 400 });
  }
  const id = message.id;
  if (message.method === "server/discover") {
    return response(id, { supportedVersions: [PROTOCOL_VERSION], capabilities: { tools: {} } });
  }
  if (message.method === "notifications/initialized" || id === undefined) return new Response(null, { status: 202 });
  if (message.method === "tools/list") return response(id, { tools: TOOL_DEFINITIONS });
  if (message.method !== "tools/call") {
    return Response.json({ jsonrpc: "2.0", id, error: { code: -32601, message: "Method not found" } });
  }

  const name = message.params?.name;
  const args = message.params?.arguments ?? {};
  const invalid = validateArgs(name, args);
  if (invalid) return toolResult(id, { error: {
    code: invalid === "unknown_tool" ? "unknown_tool" : "invalid_arguments",
    message: invalid,
  } }, true);
  try {
    return toolResult(id, await callTool(name, args, request, env));
  } catch (error) {
    const code = error instanceof TmsError ? error.code : "internal_error";
    const message = error instanceof TmsError ? error.message : "Request could not be completed";
    const details = error instanceof TmsError ? error.details : {};
    return toolResult(id, { error: { code, message, ...(Object.keys(details).length ? { details } : {}) } }, true);
  }
}

export { TOOL_DEFINITIONS };
