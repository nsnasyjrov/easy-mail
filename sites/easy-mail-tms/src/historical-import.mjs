import { unzipSync } from "fflate";
import { XMLParser, XMLValidator } from "fast-xml-parser";
import { appendMutationGuard, isMutationGuardFailure, TmsError } from "./repository.mjs";
import { digestBytes } from "./export.mjs";

const MAX_FILE_BYTES = 2_000_000;
const MAX_UNCOMPRESSED_BYTES = 12_000_000;
const MAX_ARCHIVE_FILES = 100;
const MAX_ROWS = 500;
const PREVIEW_TTL_MS = 10 * 60 * 1000;
const EXPECTED_HEADERS = {
  2: "Код проекта",
  3: "Дата",
  4: "Описание работы",
  5: "Номер задачи (вид деятельности)",
  7: "Часы",
  10: "Задача клиента",
};

const parser = new XMLParser({
  ignoreAttributes: false,
  attributeNamePrefix: "@_",
  processEntities: false,
  trimValues: false,
  removeNSPrefix: false,
  allowBooleanAttributes: false,
});

function invalid(code, message) {
  throw new TmsError(code, message);
}

function archiveBytes(base64) {
  if (typeof base64 !== "string" || base64.length < 1 || base64.length > Math.ceil(MAX_FILE_BYTES * 4 / 3) + 8 ||
      !/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(base64)) {
    invalid("history_import_invalid_archive", "Upload must be a base64 XLSX or ODS archive within the size limit");
  }
  let binary;
  try { binary = atob(base64); } catch { invalid("history_import_invalid_archive", "Upload is not valid base64"); }
  if (binary.length < 22 || binary.length > MAX_FILE_BYTES) invalid("history_import_too_large", "Workbook must be at most 2 MB");
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

function zipManifest(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const lower = Math.max(0, bytes.length - 22 - 65535);
  let eocd = -1;
  for (let offset = bytes.length - 22; offset >= lower; offset -= 1) {
    if (view.getUint32(offset, true) === 0x06054b50) { eocd = offset; break; }
  }
  if (eocd < 0 || eocd + 22 > bytes.length) invalid("history_import_invalid_archive", "ZIP directory is missing");
  const diskNumber = view.getUint16(eocd + 4, true);
  const directoryDisk = view.getUint16(eocd + 6, true);
  const entryCount = view.getUint16(eocd + 10, true);
  const directoryBytes = view.getUint32(eocd + 12, true);
  const directoryOffset = view.getUint32(eocd + 16, true);
  if (diskNumber || directoryDisk || entryCount < 1 || entryCount > MAX_ARCHIVE_FILES ||
      directoryOffset + directoryBytes > eocd || directoryOffset === 0xffffffff || directoryBytes === 0xffffffff) {
    invalid("history_import_invalid_archive", "ZIP features or entry counts are not supported");
  }
  const entries = new Map();
  let offset = directoryOffset;
  let uncompressedBytes = 0;
  for (let index = 0; index < entryCount; index += 1) {
    if (offset + 46 > directoryOffset + directoryBytes || view.getUint32(offset, true) !== 0x02014b50) {
      invalid("history_import_invalid_archive", "ZIP directory entry is malformed");
    }
    const flags = view.getUint16(offset + 8, true);
    const method = view.getUint16(offset + 10, true);
    const compressedSize = view.getUint32(offset + 20, true);
    const uncompressedSize = view.getUint32(offset + 24, true);
    const nameLength = view.getUint16(offset + 28, true);
    const extraLength = view.getUint16(offset + 30, true);
    const commentLength = view.getUint16(offset + 32, true);
    const localOffset = view.getUint32(offset + 42, true);
    if ((flags & 1) || (method !== 0 && method !== 8) || compressedSize === 0xffffffff ||
        uncompressedSize === 0xffffffff || localOffset === 0xffffffff || uncompressedSize > MAX_UNCOMPRESSED_BYTES) {
      invalid("history_import_invalid_archive", "Encrypted, ZIP64, or unsupported compressed entries are rejected");
    }
    const nameStart = offset + 46;
    const nameEnd = nameStart + nameLength;
    if (!nameLength || nameEnd + extraLength + commentLength > directoryOffset + directoryBytes) {
      invalid("history_import_invalid_archive", "ZIP entry name or metadata is malformed");
    }
    let name;
    try { name = new TextDecoder("utf-8", { fatal: true }).decode(bytes.subarray(nameStart, nameEnd)); }
    catch { invalid("history_import_invalid_archive", "ZIP entry names must be UTF-8"); }
    if (name.startsWith("/") || name.includes("\\") || name.split("/").includes("..") || name.includes("\u0000") || entries.has(name)) {
      invalid("history_import_invalid_archive", "ZIP contains an unsafe or duplicate entry path");
    }
    if (compressedSize === 0 ? uncompressedSize > 0 : uncompressedSize / compressedSize > 1000) {
      invalid("history_import_invalid_archive", "ZIP compression ratio exceeds the safety limit");
    }
    uncompressedBytes += uncompressedSize;
    if (uncompressedBytes > MAX_UNCOMPRESSED_BYTES) invalid("history_import_too_large", "Uncompressed workbook exceeds 12 MB");
    entries.set(name, { method, compressedSize, uncompressedSize, localOffset });
    offset = nameEnd + extraLength + commentLength;
  }
  if (offset !== directoryOffset + directoryBytes) invalid("history_import_invalid_archive", "ZIP directory size does not match its entries");
  return entries;
}

function xmlDocument(bytes, label) {
  let source;
  try { source = new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
  catch { invalid("history_import_invalid_xml", `${label} must be UTF-8 XML`); }
  if (/<!DOCTYPE|<!ENTITY/i.test(source)) invalid("history_import_invalid_xml", "DTD and entity declarations are not allowed");
  const validation = XMLValidator.validate(source);
  if (validation !== true) invalid("history_import_invalid_xml", `${label} is malformed XML`);
  try { return parser.parse(source); }
  catch { invalid("history_import_invalid_xml", `${label} could not be parsed`); }
}

function xmlText(value) {
  if (value == null) return "";
  if (typeof value === "string" || typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.map(xmlText).join("");
  if (typeof value === "object") {
    if (Object.hasOwn(value, "#text")) return xmlText(value["#text"]);
    return Object.entries(value).filter(([key]) => !key.startsWith("@_") && key !== ":@").map(([, item]) => xmlText(item)).join("");
  }
  return "";
}

const list = (value) => value == null ? [] : Array.isArray(value) ? value : [value];

function columnIndex(reference) {
  const match = /^([A-Z]+)\d+$/.exec(reference ?? "");
  if (!match) return -1;
  let index = 0;
  for (const char of match[1]) index = index * 26 + char.charCodeAt(0) - 64;
  return index - 1;
}

function safeTarget(base, target) {
  if (typeof target !== "string" || !target || target.includes(":") || target.includes("\\")) {
    invalid("history_import_invalid_workbook", "Workbook relationship target is invalid");
  }
  const parts = target.startsWith("/") ? [] : base.split("/").filter(Boolean);
  for (const part of target.replace(/^\//, "").split("/")) {
    if (!part || part === ".") continue;
    if (part === "..") {
      if (!parts.length) invalid("history_import_invalid_workbook", "Workbook relationship escapes the archive root");
      parts.pop();
    } else parts.push(part);
  }
  return parts.join("/");
}

function xlsxRows(files) {
  const workbookBytes = files["xl/workbook.xml"];
  const relationsBytes = files["xl/_rels/workbook.xml.rels"];
  if (!workbookBytes || !relationsBytes) invalid("history_import_invalid_workbook", "XLSX workbook metadata is missing");
  const workbook = xmlDocument(workbookBytes, "xl/workbook.xml").workbook;
  const relations = xmlDocument(relationsBytes, "xl/_rels/workbook.xml.rels").Relationships;
  const sheets = list(workbook?.sheets?.sheet);
  if (sheets.length !== 1) invalid("history_import_unsupported_workbook", "Exactly one TMS sheet is supported");
  const relationId = sheets[0]["@_r:id"];
  const worksheetRelation = list(relations?.Relationship).find((item) => item["@_Id"] === relationId && String(item["@_Type"]).endsWith("/worksheet"));
  const stylesRelation = list(relations?.Relationship).find((item) => String(item["@_Type"]).endsWith("/styles"));
  if (!worksheetRelation || !stylesRelation) invalid("history_import_invalid_workbook", "Worksheet or styles relationship is missing");
  const worksheetPath = safeTarget("xl", worksheetRelation["@_Target"]);
  if (!files[worksheetPath]) invalid("history_import_invalid_workbook", "Worksheet relationship points to a missing part");
  const sharedStrings = files["xl/sharedStrings.xml"]
    ? list(xmlDocument(files["xl/sharedStrings.xml"], "xl/sharedStrings.xml").sst?.si).map(xmlText)
    : [];
  const worksheet = xmlDocument(files[worksheetPath], worksheetPath).worksheet;
  const rows = [];
  for (const row of list(worksheet?.sheetData?.row)) {
    if (rows.length >= MAX_ROWS + 11) invalid("history_import_too_large", "XLSX worksheet has more than 500 historical rows");
    const cells = new Map();
    for (const cell of list(row.c)) {
      const index = columnIndex(cell["@_r"]);
      if (index < 0 || index > 100) invalid("history_import_invalid_workbook", "Worksheet cell reference is invalid or too wide");
      const type = cell["@_t"];
      const value = cell.v;
      let text = "";
      if (type === "inlineStr") text = xmlText(cell.is);
      else if (type === "s") {
        const sharedIndex = Number(xmlText(value));
        if (!Number.isInteger(sharedIndex) || sharedIndex < 0 || sharedIndex >= sharedStrings.length) invalid("history_import_invalid_workbook", "Shared string index is invalid");
        text = sharedStrings[sharedIndex];
      } else text = xmlText(value);
      cells.set(index, { text, numeric: type === undefined ? Number(xmlText(value)) : null });
    }
    rows.push({ rowNumber: Number(row["@_r"]), cells });
  }
  return rows;
}

function preserveOrderParser() {
  return new XMLParser({ ignoreAttributes: false, attributeNamePrefix: "@_", processEntities: false, trimValues: false, preserveOrder: true });
}

function findFirst(node, name) {
  if (Array.isArray(node)) {
    for (const item of node) {
      const found = findFirst(item, name);
      if (found !== undefined) return found;
    }
    return undefined;
  }
  if (!node || typeof node !== "object") return undefined;
  if (Object.hasOwn(node, name)) return node[name];
  for (const [key, value] of Object.entries(node)) {
    if (key !== ":@") {
      const found = findFirst(value, name);
      if (found !== undefined) return found;
    }
  }
  return undefined;
}

function odsRows(files) {
  const mime = files.mimetype ? new TextDecoder().decode(files.mimetype) : "";
  if (mime !== "application/vnd.oasis.opendocument.spreadsheet" || !files["content.xml"]) {
    invalid("history_import_invalid_workbook", "ODS mimetype or content.xml is missing");
  }
  const source = new TextDecoder("utf-8", { fatal: true }).decode(files["content.xml"]);
  if (/<!DOCTYPE|<!ENTITY/i.test(source) || XMLValidator.validate(source) !== true) invalid("history_import_invalid_xml", "ODS content.xml is unsafe or malformed XML");
  const parsed = preserveOrderParser().parse(source);
  const tableChildren = findFirst(parsed, "table:table");
  if (!tableChildren) invalid("history_import_invalid_workbook", "ODS spreadsheet table is missing");
  const tableRows = list(tableChildren).filter((item) => item && Object.hasOwn(item, "table:table-row"));
  if (!tableRows.length) invalid("history_import_invalid_workbook", "ODS worksheet has no rows");
  const rows = [];
  let rowNumber = 0;
  for (const rowElement of tableRows) {
    const attrs = rowElement[":@"] ?? {};
    const repeats = Number(attrs["@_table:number-rows-repeated"] ?? 1);
    if (!Number.isInteger(repeats) || repeats < 1 || repeats > MAX_ROWS + 11) invalid("history_import_too_large", "ODS repeated row count exceeds the limit");
    const cells = new Map();
    let column = 0;
    for (const item of list(Object.values(rowElement).filter((value) => Array.isArray(value)).flat())) {
      const element = Object.keys(item).find((key) => key === "table:table-cell" || key === "table:covered-table-cell");
      if (!element) continue;
      const cellAttrs = item[":@"] ?? {};
      const repeated = Number(cellAttrs["@_table:number-columns-repeated"] ?? 1);
      if (!Number.isInteger(repeated) || repeated < 1 || repeated > 100 || column + repeated > 101) invalid("history_import_invalid_workbook", "ODS repeated cell count exceeds the limit");
      const value = item[element];
      const text = xmlText(findFirst(value, "text:p"));
      const dateText = cellAttrs["@_office:date-value"];
      const numericText = cellAttrs["@_office:value"] ?? dateText ?? text;
      for (let offset = 0; offset < repeated; offset += 1) {
        if (column + offset <= 100) cells.set(column + offset, { text: dateText ?? text, numeric: dateText ? null : numericText === "" ? null : Number(numericText) });
      }
      column += repeated;
    }
    for (let repeat = 0; repeat < repeats; repeat += 1) {
      rowNumber += 1;
      if (rowNumber > MAX_ROWS + 11) invalid("history_import_too_large", "ODS has more than 500 historical rows");
      if (rowNumber >= 11) rows.push({ rowNumber, cells });
    }
  }
  return rows;
}

function dateValue(cell) {
  const text = String(cell?.text ?? "").trim();
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (iso) return text;
  const local = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(text);
  if (local) return `${local[3]}-${local[2]}-${local[1]}`;
  if (cell?.numeric != null && Number.isFinite(cell.numeric)) {
    const serial = Math.floor(cell.numeric);
    const date = new Date(Date.UTC(1899, 11, 30) + serial * 86_400_000).toISOString().slice(0, 10);
    if (/^\d{4}-\d{2}-\d{2}$/.test(date)) return date;
  }
  return null;
}

function rowValue(row, index) {
  const cell = row.cells.get(index);
  const text = String(cell?.text ?? "").trim();
  return text || (cell?.numeric != null && Number.isFinite(cell.numeric) ? String(cell.numeric) : "");
}

function extractObservations(rows) {
  const header = rows.find((row) => row.rowNumber === 11);
  if (!header) invalid("history_import_header_invalid", "Expected legacy TMS header at row 11");
  for (const [column, label] of Object.entries(EXPECTED_HEADERS)) {
    if (rowValue(header, Number(column)).replace(/\s+/g, " ") !== label.replace(/\s+/g, " ")) {
      invalid("history_import_header_invalid", `Legacy TMS header in column ${Number(column) + 1} does not match`);
    }
  }
  const output = [];
  let reportDate = null;
  for (const row of rows) {
    if (row.rowNumber < 12) continue;
    const project = rowValue(row, 2);
    const dateCell = row.cells.get(3);
    const gt = rowValue(row, 5) || null;
    const inc = rowValue(row, 10) || null;
    const hoursText = rowValue(row, 7);
    if (!project && !dateCell?.text && !gt && !inc && !hoursText) continue;
    const workDate = dateValue(dateCell);
    const hours = Number(hoursText);
    if (!project || !workDate || !Number.isFinite(hours) || hours <= 0 || hours > 24) {
      invalid("history_import_row_invalid", `Historical TMS row ${row.rowNumber} has missing or invalid required values`);
    }
    if (reportDate && reportDate !== workDate) invalid("history_import_multiple_dates", "One workbook must contain a single report date");
    reportDate = workDate;
    output.push({
      source_row: row.rowNumber,
      project_code: project,
      activity_task_code: gt,
      client_task_code: inc,
      work_date: workDate,
      hours_hundredths: Math.round(hours * 100),
    });
    if (output.length > MAX_ROWS) invalid("history_import_too_large", "Workbook contains more than 500 historical rows");
  }
  if (!output.length || !reportDate) invalid("history_import_empty", "Workbook contains no historical TMS rows");
  return { reportDate, rows: output };
}

function safeSourceName(value) {
  if (typeof value !== "string" || !value.trim() || value.length > 255) invalid("history_import_source_name_invalid", "A bounded source filename is required");
  const basename = value.replace(/\\/g, "/").split("/").pop()
    .replace(/[\u0000-\u001f\u007f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "")
    .trim().slice(0, 150);
  if (!basename || basename === "." || basename === "..") invalid("history_import_source_name_invalid", "Source filename is invalid");
  return basename;
}

export async function parseHistoricalWorkbook(base64) {
  const bytes = archiveBytes(base64);
  const manifest = zipManifest(bytes);
  let files;
  try { files = unzipSync(bytes); } catch { invalid("history_import_invalid_archive", "ZIP entries could not be decompressed"); }
  for (const [name, entry] of manifest) {
    if (!files[name] || files[name].byteLength !== entry.uncompressedSize) invalid("history_import_invalid_archive", "ZIP entry size does not match its directory");
  }
  const names = new Set(manifest.keys());
  const parsedRows = names.has("xl/workbook.xml") ? xlsxRows(files) : odsRows(files);
  const extracted = extractObservations(parsedRows);
  return { fileSha256: await digestBytes(bytes), bytesLength: bytes.byteLength, ...extracted };
}

export async function previewHistoricalImport(db, ownerId, sourceName, archiveBase64) {
  const name = safeSourceName(sourceName);
  const parsed = await parseHistoricalWorkbook(archiveBase64);
  const nowText = new Date().toISOString();
  await db.prepare("DELETE FROM history_import_previews WHERE owner_id = ? AND (expires_at <= ? OR used_at IS NOT NULL)")
    .bind(ownerId, nowText).run();
  const existing = await db.prepare("SELECT id, report_date, status FROM historical_imports WHERE owner_id = ? AND file_sha256 = ?")
    .bind(ownerId, parsed.fileSha256).first();
  const revisions = await db.prepare(
    "SELECT id, file_sha256, source_name, row_count FROM historical_imports WHERE owner_id = ? AND report_date = ? AND status = 'current' ORDER BY created_at, id",
  ).bind(ownerId, parsed.reportDate).all();
  const conflicts = revisions.results ?? [];
  if (existing) {
    return {
      duplicate: true, imported_before: true, import_id: existing.id, file_sha256: parsed.fileSha256,
      work_date: parsed.reportDate, row_count: parsed.rows.length, rows: parsed.rows, revision_conflicts: conflicts,
      source_name: name, preview_id: null,
    };
  }
  const previewId = crypto.randomUUID();
  const now = new Date();
  const createdAt = now.toISOString();
  const expiresAt = new Date(now.getTime() + PREVIEW_TTL_MS).toISOString();
  await db.prepare(
    "INSERT INTO history_import_previews(id, owner_id, file_sha256, report_date, row_count, conflict_hashes_json, expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
  ).bind(previewId, ownerId, parsed.fileSha256, parsed.reportDate, parsed.rows.length, JSON.stringify(conflicts.map((item) => item.file_sha256)), expiresAt, createdAt).run();
  return {
    duplicate: false, imported_before: false, preview_id: previewId, file_sha256: parsed.fileSha256,
    work_date: parsed.reportDate, row_count: parsed.rows.length, rows: parsed.rows, source_name: name,
    revision_conflicts: conflicts, expires_at: expiresAt,
  };
}

export async function applyHistoricalImport(db, ownerId, sourceName, archiveBase64, previewId, revisionAction) {
  const name = safeSourceName(sourceName);
  if (typeof previewId !== "string" || previewId.length > 100) invalid("history_import_preview_required", "An unexpired preview is required before importing");
  const parsed = await parseHistoricalWorkbook(archiveBase64);
  const preview = await db.prepare(
    "SELECT * FROM history_import_previews WHERE id = ? AND owner_id = ? AND file_sha256 = ? AND report_date = ? AND used_at IS NULL AND expires_at > ?",
  ).bind(previewId, ownerId, parsed.fileSha256, parsed.reportDate, new Date().toISOString()).first();
  if (!preview) throw new TmsError("history_import_preview_expired", "Preview is missing, expired, used, or belongs to different workbook bytes");
  const current = await db.prepare(
    "SELECT id, file_sha256 FROM historical_imports WHERE owner_id = ? AND report_date = ? AND status = 'current' ORDER BY created_at, id",
  ).bind(ownerId, parsed.reportDate).all();
  const conflicts = current.results ?? [];
  if (JSON.stringify(conflicts.map((item) => item.file_sha256)) !== preview.conflict_hashes_json) {
    throw new TmsError("history_import_revision_changed", "Historical revisions changed after preview; review a new preview");
  }
  if (conflicts.length && !["keep_both", "supersede_prior"].includes(revisionAction)) {
    throw new TmsError("history_import_revision_choice_required", "Choose whether to keep both report revisions or supersede the current revision", { revision_conflicts: conflicts.map((item) => item.file_sha256) });
  }
  if (!conflicts.length && revisionAction && revisionAction !== "keep_both") {
    invalid("history_import_revision_choice_invalid", "There is no current report revision to supersede");
  }

  const now = new Date().toISOString();
  const importId = crypto.randomUUID();
  const operationId = crypto.randomUUID();
  const previewUse = db.prepare(
    "UPDATE history_import_previews SET used_at = ? WHERE id = ? AND owner_id = ? AND file_sha256 = ? AND used_at IS NULL AND expires_at > ?",
  ).bind(now, previewId, ownerId, parsed.fileSha256, now);
  const statements = [previewUse];
  appendMutationGuard(statements, db, `${operationId}-preview`);
  let supersedes = null;
  if (conflicts.length && revisionAction === "supersede_prior") {
    supersedes = conflicts[conflicts.length - 1].id;
    statements.push(db.prepare(
      "UPDATE historical_imports SET status = 'superseded' WHERE owner_id = ? AND report_date = ? AND status = 'current'",
    ).bind(ownerId, parsed.reportDate));
    statements.push(db.prepare(
      "UPDATE knowledge_observations SET active = 0 WHERE owner_id = ? AND source_sha256 IN (SELECT file_sha256 FROM historical_imports WHERE owner_id = ? AND report_date = ? AND status = 'superseded')",
    ).bind(ownerId, ownerId, parsed.reportDate));
  }
  statements.push(db.prepare(
    `INSERT INTO historical_imports(id, owner_id, file_sha256, report_date, source_name, row_count, status, supersedes_import_id, created_at)
     VALUES (?, ?, ?, ?, ?, ?, 'current', ?, ?)`,
  ).bind(importId, ownerId, parsed.fileSha256, parsed.reportDate, name, parsed.rows.length, supersedes, now));
  for (const row of parsed.rows) {
    statements.push(db.prepare(
      `INSERT INTO knowledge_observations(owner_id, source_sha256, source_row, work_date, project_code, activity_task_code, client_task_code, provenance, active, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)`,
    ).bind(ownerId, parsed.fileSha256, row.source_row, row.work_date, row.project_code, row.activity_task_code, row.client_task_code, name, now));
  }
  try { await db.batch(statements); } catch (error) {
    if (isMutationGuardFailure(error)) throw new TmsError("history_import_preview_used", "This preview has already been applied");
    if (error instanceof Error && /UNIQUE constraint failed: historical_imports.owner_id, historical_imports.file_sha256/.test(error.message)) {
      throw new TmsError("history_import_duplicate", "This workbook was imported while the request was in progress");
    }
    throw error;
  }
  return {
    import_id: importId, file_sha256: parsed.fileSha256, work_date: parsed.reportDate,
    row_count: parsed.rows.length, observations_added: parsed.rows.length,
    superseded_count: conflicts.length && revisionAction === "supersede_prior" ? conflicts.length : 0,
  };
}

