/**
 * Client-side Bank Statement CSV Parser supporting HDFC, ICICI, SBI, Axis, Kotak,
 * and standard CSV exports. Normalizes dates to YYYY-MM-DD and amounts/types.
 */

function splitCsvLine(line) {
  const result = [];
  let current = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      result.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  result.push(current.trim());
  return result;
}

function normalizeDate(raw) {
  const text = String(raw || "").trim();
  if (!text) return new Date().toISOString().split("T")[0];

  // YYYY-MM-DD
  if (/^\d{4}-\d{2}-\d{2}/.test(text)) {
    return text.slice(0, 10);
  }
  // DD/MM/YYYY or DD-MM-YYYY or DD/MM/YY
  const dmy = text.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})/);
  if (dmy) {
    const day = dmy[1].padStart(2, "0");
    const month = dmy[2].padStart(2, "0");
    let year = dmy[3];
    if (year.length === 2) year = `20${year}`;
    return `${year}-${month}-${day}`;
  }
  const parsed = new Date(text);
  if (!Number.isNaN(parsed.getTime())) {
    return parsed.toISOString().split("T")[0];
  }
  return new Date().toISOString().split("T")[0];
}

function parseAmount(raw) {
  if (raw === null || raw === undefined) return 0;
  const cleaned = String(raw).replace(/[₹,\s]/g, "").replace(/^\((.*)\)$/, "-$1");
  const num = parseFloat(cleaned);
  return Number.isFinite(num) ? num : 0;
}

function findColumnIndex(headers, candidates) {
  const lowered = headers.map((h) => h.toLowerCase().replace(/[^a-z0-9]/g, ""));
  for (const cand of candidates) {
    const idx = lowered.findIndex((h) => h === cand || h.includes(cand));
    if (idx !== -1) return idx;
  }
  return -1;
}

export function parseBankStatementCsv(csvText) {
  const lines = String(csvText || "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

  if (lines.length < 2) {
    throw new Error("CSV file must include a header row and at least one transaction row.");
  }

  // Locate header row (some bank statements have 1-3 metadata rows before the actual headers)
  let headerIndex = 0;
  for (let i = 0; i < Math.min(lines.length, 8); i++) {
    const cols = splitCsvLine(lines[i]).map((c) => c.toLowerCase());
    const hasDate = cols.some((c) => c.includes("date"));
    const hasDescOrAmt = cols.some((c) =>
      ["narration", "description", "particulars", "remarks", "amount", "debit", "withdrawal"].some((k) => c.includes(k))
    );
    if (hasDate && hasDescOrAmt) {
      headerIndex = i;
      break;
    }
  }

  const headers = splitCsvLine(lines[headerIndex]);
  const dateIdx = findColumnIndex(headers, ["transactiondate", "txndate", "valuedate", "date", "postingdate"]);
  const descIdx = findColumnIndex(headers, ["narration", "description", "particulars", "transactionremarks", "remarks", "details", "memo"]);
  const debitIdx = findColumnIndex(headers, ["withdrawalamt", "withdrawal", "debit", "dramount", "dr", "paidout"]);
  const creditIdx = findColumnIndex(headers, ["depositamt", "deposit", "credit", "cramount", "cr", "paidin"]);
  const amountIdx = findColumnIndex(headers, ["amount", "txnamount", "value"]);
  const typeIdx = findColumnIndex(headers, ["type", "txntype", "drcr"]);
  const vendorIdx = findColumnIndex(headers, ["vendor", "merchant", "payee", "party"]);

  if (descIdx === -1 && amountIdx === -1 && debitIdx === -1) {
    throw new Error("Could not detect Date, Description, or Amount/Debit columns in this CSV.");
  }

  const rows = [];
  for (let i = headerIndex + 1; i < lines.length; i++) {
    const cols = splitCsvLine(lines[i]);
    if (cols.length < 2) continue;

    const description = (descIdx !== -1 ? cols[descIdx] : cols[1] || "").trim();
    if (!description) continue;

    let amount = 0;
    let type = "EXPENSE";

    if (debitIdx !== -1 || creditIdx !== -1) {
      const debitVal = debitIdx !== -1 ? Math.abs(parseAmount(cols[debitIdx])) : 0;
      const creditVal = creditIdx !== -1 ? Math.abs(parseAmount(cols[creditIdx])) : 0;
      if (creditVal > 0 && debitVal === 0) {
        amount = creditVal;
        type = "INCOME";
      } else if (debitVal > 0) {
        amount = debitVal;
        type = "EXPENSE";
      }
    }

    if (amount === 0 && amountIdx !== -1) {
      const rawAmt = parseAmount(cols[amountIdx]);
      const rawType = typeIdx !== -1 ? String(cols[typeIdx] || "").toUpperCase() : "";
      if (rawType.includes("CR") || rawType.includes("INC") || rawType.includes("DEP")) {
        type = "INCOME";
        amount = Math.abs(rawAmt);
      } else if (rawType.includes("DR") || rawType.includes("EXP") || rawType.includes("DEB")) {
        type = "EXPENSE";
        amount = Math.abs(rawAmt);
      } else {
        type = rawAmt > 0 && String(cols[amountIdx]).trim().startsWith("+") ? "INCOME" : rawAmt < 0 ? "EXPENSE" : "EXPENSE";
        amount = Math.abs(rawAmt);
      }
    }

    if (amount <= 0) continue;

    rows.push({
      transactionDate: normalizeDate(dateIdx !== -1 ? cols[dateIdx] : ""),
      description,
      amount,
      type,
      vendor: vendorIdx !== -1 ? cols[vendorIdx] : "",
    });
  }

  if (!rows.length) {
    throw new Error("No valid non-zero transactions were found in this CSV.");
  }

  return rows;
}

export const SAMPLE_BANK_CSV = `Date,Narration,Debit,Credit
10/12/2026,NEFT/AWS INDIA CLOUD SERVICES/INV-8821,24500,
09/12/2026,UPI/HPCL FLEET FUEL STATION PUNE,8450,
08/12/2026,RTGS CR/KALYANI TECH PARK INFRA LTD,171100,
06/12/2026,NEFT/SCHNEIDER ELECTRIC SWITCHGEAR,118000,
05/12/2026,IMPS/BANER INFRA COMMERCIAL RENT,68000,
03/12/2026,UPI/AIRTEL FIBER BUSINESS BROADBAND,3899,
01/12/2026,NEFT/INDIGO CORPORATE FLIGHT MUM-BLR,14200,`;
