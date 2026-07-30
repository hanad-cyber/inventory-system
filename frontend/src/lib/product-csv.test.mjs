import assert from "node:assert/strict";
import test from "node:test";

import { inspectProductCSV } from "./product-csv.ts";

test("counts quoted product rows", () => {
  const result = inspectProductCSV(
    'product_name,sku,category,selling_price,low_stock_alert\r\n"Mouse, Wireless",,Accessories,25.50,3\r\nKeyboard,KEY-1,Accessories,30,2\r\n',
  );
  assert.equal(result.productCount, 2);
});

test("rejects empty files and files without products", () => {
  assert.throws(() => inspectProductCSV(""), /empty/);
  assert.throws(
    () => inspectProductCSV("product_name,sku,category,selling_price\n"),
    /no products/,
  );
});

test("rejects missing required columns", () => {
  assert.throws(
    () => inspectProductCSV("product_name,sku\nMouse,MOU-1\n"),
    /Missing columns: category, selling_price/,
  );
});

test("rejects malformed quoted CSV", () => {
  assert.throws(
    () => inspectProductCSV('product_name,sku,category,selling_price\n"Mouse,MOU-1,Accessories,20\n'),
    /malformed/,
  );
});
