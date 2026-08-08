import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const buttonSource = readFileSync(new URL("../components/ui/Button.tsx", import.meta.url), "utf8");
const modalSource = readFileSync(new URL("../components/ui/Modal.tsx", import.meta.url), "utf8");
const cashierSource = readFileSync(new URL("../app/(workspace)/cashier/page.tsx", import.meta.url), "utf8");

test("loading buttons are disabled and announced to assistive technology", () => {
  assert.match(buttonSource, /const isDisabled = disabled \|\| loading/);
  assert.match(buttonSource, /disabled=\{isDisabled\}/);
  assert.match(buttonSource, /aria-busy=\{loading \|\| undefined\}/);
});

test("checkout prevents rapid duplicate frontend submissions and clears only after success", () => {
  assert.match(cashierSource, /const saleSubmissionRef = useRef\(false\)/);
  assert.match(cashierSource, /if \(saleSubmissionRef\.current\) return false/);
  assert.match(cashierSource, /saleSubmissionRef\.current = true/);
  assert.match(cashierSource, /setItems\(\[\]\)/);
  assert.match(cashierSource, /saleSubmissionRef\.current = false/);
  const successClear = cashierSource.lastIndexOf("clearDiscountRequest();");
  const failureToast = cashierSource.indexOf("addToast(\n          \"error\"");
  assert.ok(successClear > 0 && successClear < failureToast);
});

test("confirmation modals focus their dialog panel and support Escape", () => {
  assert.match(modalSource, /if \(e\.key === "Escape"\) onClose\(\)/);
  assert.match(modalSource, /panelRef\.current\?\.focus\(\)/);
  assert.match(modalSource, /Focus once when the dialog opens/);
  assert.match(modalSource, /\}, \[open\]\);/);
});
