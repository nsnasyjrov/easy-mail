import { sha256, TmsError } from "./repository.mjs";

const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const MAX_EXPORT_ENTRIES = 500;
const MAX_EXPORT_BYTES = 2_000_000;

export async function exportConfirmedDate(db, ownerId, employeeId, workDate) {
  const [sheetResult, entryResult, settingsResult] = await db.batch([
    db.prepare("SELECT * FROM daily_timesheets WHERE owner_id = ? AND employee_id = ? AND work_date = ?").bind(ownerId, employeeId, workDate),
    db.prepare(
      `SELECT e.project_code, e.activity_task_code, e.client_task_code, e.task_name, e.work_description, e.duration_hundredths, e.version, e.confirmation_digest,
              p.project_code AS known_project_code
       FROM timesheet_entries e JOIN daily_timesheets s ON s.id = e.timesheet_id
       LEFT JOIN projects p ON p.owner_id = e.owner_id AND p.project_code = e.project_code
       WHERE e.owner_id = ? AND s.owner_id = ? AND s.employee_id = ? AND s.work_date = ? AND e.state = 'confirmed'
       ORDER BY e.created_at, e.id LIMIT ?`,
    ).bind(ownerId, ownerId, employeeId, workDate, MAX_EXPORT_ENTRIES + 1),
    db.prepare("SELECT nickname FROM tms_user_settings WHERE owner_id = ?").bind(ownerId),
  ]);
  const sheet = sheetResult.results?.[0] ?? null;
  const selectedRows = sheet ? (entryResult.results ?? []) : [];
  if (selectedRows.some((row) => !row.project_code || !row.known_project_code)) {
    throw new TmsError("unresolved_required_field", "A confirmed entry has a missing or unknown required project code");
  }
  const entries = selectedRows.map(({ known_project_code: _knownProjectCode, ...entry }) => entry);
  const nickname = settingsResult.results?.[0]?.nickname?.trim() || "User";
  if (entries.length > MAX_EXPORT_ENTRIES) throw new Error("Timesheet has too many confirmed entries for one XLSX export");
  const bytes = createLegacyTmsXlsx(workDate, entries, nickname);
  if (bytes.byteLength > MAX_EXPORT_BYTES) throw new Error("XLSX export exceeds the 2 MB limit");
  const outputDigest = await digestBytes(bytes);
  if (sheet) {
    await db.prepare(
      "INSERT INTO xlsx_exports(id, owner_id, timesheet_id, timesheet_version, payload_digest, output_sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
    ).bind(crypto.randomUUID(), ownerId, sheet.id, sheet.version, await sha256(entries), outputDigest, new Date().toISOString()).run();
  }
  const safeNickname = nickname.replace(/[^\p{L}\p{N} _.-]/gu, "").trim().slice(0, 100) || "User";
  return { bytes, outputDigest, count: entries.length, workDate, filename: `TMS ${safeNickname} ${displayDate(workDate)}.xlsx` };
}

export async function digestBytes(bytes) {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function xml(value) {
  const valid = Array.from(String(value)).filter((character) => {
    const code = character.codePointAt(0);
    return code === 0x9 || code === 0xa || code === 0xd ||
      (code >= 0x20 && code <= 0xd7ff) || (code >= 0xe000 && code <= 0xfffd) ||
      (code >= 0x10000 && code <= 0x10ffff);
  }).join("");
  return valid.replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[character]);
}

function columnName(index) {
  let name = "";
  for (let number = index; number > 0; number = Math.floor((number - 1) / 26)) {
    name = String.fromCharCode(65 + (number - 1) % 26) + name;
  }
  return name;
}

const LEGACY_HEADERS = [
  "Код проекта", "Дата", "Описание работы", "Номер задачи (вид деятельности)",
  "Код причины статуса 3              (не заполняем)", "Часы", "Ник",
  "Корректировать прогноз", "Задача клиента",
];

function createLegacyTmsXlsx(workDate, entries, nickname) {
  const rows = Array.from({ length: 11 }, () => []);
  rows[2][2] = "РЕГИСТРАЦИЯ ВРЕМЕНИ ПО ПРОЕКТУ";
  rows[6][2] = "Проект";
  rows[7][2] = "Исполнитель";
  rows[9][6] = "Сумма часов";
  rows[9][7] = entries.reduce((sum, entry) => sum + entry.duration_hundredths, 0) / 100;
  rows[10] = ["", "", ...LEGACY_HEADERS];
  for (const entry of entries) {
    rows.push(["", "", entry.project_code ?? "", displayDate(workDate), entry.work_description,
      entry.activity_task_code ?? "", "", entry.duration_hundredths / 100, nickname, "", entry.client_task_code ?? ""]);
  }
  return zipStored(legacyWorkbookFiles(rows, entries.length));
}

function displayDate(value) {
  return `${value.slice(8, 10)}.${value.slice(5, 7)}.${value.slice(0, 4)}`;
}

function legacyWorkbookFiles(rows, dataCount) {
  const rowHeights = [13.8, 13.8, 15.6, 15.6, 15.6, 14.4, 13.8, 15.6, 15.6, 15.6, 41.4];
  const hiddenRows = new Set([4, 6, 7]);
  const cells = rows.map((row, rowIndex) => {
    const rowNo = rowIndex + 1;
    let markup = "";
    for (let columnIndex = 0; columnIndex < 11; columnIndex += 1) {
      const value = row[columnIndex];
      const address = `${columnName(columnIndex + 1)}${rowNo}`;
      if (rowNo === 10 && columnIndex === 7) {
        markup += `<c r="${address}" s="2"><f>SUM(H12:H${Math.max(12, 11 + dataCount)})</f><v>${Number(rows[9][7] ?? 0)}</v></c>`;
      } else if (value !== undefined && value !== "") {
        const style = rowNo === 3 && columnIndex === 2 ? 1 : rowNo === 10 && columnIndex === 6 ? 3 : rowNo === 11 && columnIndex >= 2 ? 4 : rowNo >= 12 && columnIndex === 7 ? 2 : 0;
        if (typeof value === "number") markup += `<c r="${address}" s="${style}"><v>${value}</v></c>`;
        else markup += `<c r="${address}" s="${style}" t="inlineStr"><is><t xml:space="preserve">${xml(value)}</t></is></c>`;
      }
    }
    return `<row r="${rowNo}" ht="${rowHeights[rowIndex] ?? 15.6}" customHeight="1"${hiddenRows.has(rowNo) ? ' hidden="1"' : ""}>${markup}</row>`;
  }).join("");
  const widths = [0, 0, 110, 110, 550, 130, 115, 80, 90, 120, 90];
  const cols = widths.map((width, index) => `<col min="${index + 1}" max="${index + 1}" width="${width === 0 ? 0 : (width / 7).toFixed(2)}"${index < 2 ? ' hidden="1"' : ""} customWidth="1"/>`).join("");
  const files = legacyBaseFiles("TMS");
  files[4][1] = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols>${cols}</cols><sheetData>${cells}</sheetData></worksheet>`;
  files.push(["xl/styles.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="4"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="12"/><name val="Calibri"/></font><font><sz val="10"/><name val="Calibri"/></font><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFCCFFCC"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="medium"><color auto="1"/></left><right style="medium"><color auto="1"/></right><top style="medium"><color auto="1"/></top><bottom style="medium"><color auto="1"/></bottom><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"/><xf numFmtId="2" fontId="2" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top"/></xf><xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`]);
  files[0][1] = files[0][1].replace("</Types>", '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>');
  return files;
}

function legacyBaseFiles(sheetName) {
  const base = [
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="${xml(sheetName)}" sheetId="1" r:id="rId1"/></sheets><calcPr calcMode="auto"/></workbook>`],
    ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
    ["xl/worksheets/sheet1.xml", ""],
  ];
  return base;
}

function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function zipStored(files) {
  const encoder = new TextEncoder();
  const localRecords = [];
  const centralRecords = [];
  let localOffset = 0;
  for (const [filename, content] of files) {
    const name = encoder.encode(filename);
    const data = encoder.encode(content);
    const crc = crc32(data);
    const local = new Uint8Array(30 + name.length + data.length);
    const localView = new DataView(local.buffer);
    localView.setUint32(0, 0x04034b50, true);
    localView.setUint16(4, 20, true);
    localView.setUint16(6, 0x0800, true);
    localView.setUint16(8, 0, true);
    localView.setUint32(14, crc, true);
    localView.setUint32(18, data.length, true);
    localView.setUint32(22, data.length, true);
    localView.setUint16(26, name.length, true);
    local.set(name, 30);
    local.set(data, 30 + name.length);
    localRecords.push(local);

    const central = new Uint8Array(46 + name.length);
    const centralView = new DataView(central.buffer);
    centralView.setUint32(0, 0x02014b50, true);
    centralView.setUint16(4, 20, true);
    centralView.setUint16(6, 20, true);
    centralView.setUint16(8, 0x0800, true);
    centralView.setUint16(10, 0, true);
    centralView.setUint32(16, crc, true);
    centralView.setUint32(20, data.length, true);
    centralView.setUint32(24, data.length, true);
    centralView.setUint16(28, name.length, true);
    centralView.setUint32(42, localOffset, true);
    central.set(name, 46);
    centralRecords.push(central);
    localOffset += local.length;
  }
  const centralSize = centralRecords.reduce((sum, record) => sum + record.length, 0);
  const end = new Uint8Array(22);
  const endView = new DataView(end.buffer);
  endView.setUint32(0, 0x06054b50, true);
  endView.setUint16(8, files.length, true);
  endView.setUint16(10, files.length, true);
  endView.setUint32(12, centralSize, true);
  endView.setUint32(16, localOffset, true);
  const output = new Uint8Array(localOffset + centralSize + end.length);
  let offset = 0;
  for (const record of [...localRecords, ...centralRecords, end]) {
    output.set(record, offset);
    offset += record.length;
  }
  return output;
}

export { XLSX_TYPE };
