export const PRODUCT_CSV_COLUMNS = [
  "product_name",
  "sku",
  "category",
  "selling_price",
  "low_stock_alert",
] as const;

const REQUIRED_COLUMNS = new Set(["product_name", "category", "selling_price"]);

function parseCSVRecords(text: string): string[][] {
  const records: string[][] = [];
  let row: string[] = [];
  let value = "";
  let quoted = false;

  for (let index = 0; index < text.length; index += 1) {
    const character = text[index];
    if (quoted) {
      if (character === '"' && text[index + 1] === '"') {
        value += '"';
        index += 1;
      } else if (character === '"') {
        quoted = false;
      } else {
        value += character;
      }
      continue;
    }

    if (character === '"') {
      quoted = true;
    } else if (character === ",") {
      row.push(value);
      value = "";
    } else if (character === "\n" || character === "\r") {
      if (character === "\r" && text[index + 1] === "\n") index += 1;
      row.push(value);
      if (row.some((cell) => cell.trim())) records.push(row);
      row = [];
      value = "";
    } else {
      value += character;
    }
  }

  if (quoted) throw new Error("CSV file is malformed.");
  row.push(value);
  if (row.some((cell) => cell.trim())) records.push(row);
  return records;
}

export function inspectProductCSV(text: string): { productCount: number } {
  if (!text.trim()) throw new Error("CSV file is empty.");

  const records = parseCSVRecords(text);
  if (records.length === 0) throw new Error("CSV file is empty.");

  const headers = records[0].map((header, index) =>
    (index === 0 ? header.replace(/^\uFEFF/, "") : header).trim().toLowerCase(),
  );
  if (new Set(headers).size !== headers.length) {
    throw new Error("CSV has duplicate columns.");
  }

  const missing = [...REQUIRED_COLUMNS].filter((column) => !headers.includes(column));
  if (missing.length > 0) {
    throw new Error(`Missing columns: ${missing.join(", ")}.`);
  }

  const productCount = records.slice(1).filter((record) =>
    record.some((cell) => cell.trim()),
  ).length;
  if (productCount === 0) throw new Error("CSV file has no products.");
  if (productCount > 1000) throw new Error("CSV file has too many products.");

  return { productCount };
}
