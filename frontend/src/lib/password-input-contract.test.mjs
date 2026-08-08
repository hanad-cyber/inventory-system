import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const inputSource = readFileSync(new URL("../components/ui/Input.tsx", import.meta.url), "utf8");

test("shared password input renders an accessible non-submit visibility button", () => {
  assert.match(inputSource, /type="button"/);
  assert.match(inputSource, /aria-label=\{passwordLabel\}/);
  assert.match(inputSource, /onMouseDown=\{\(event\) => event\.preventDefault\(\)\}/);
  assert.match(inputSource, /<Eye\b/);
  assert.match(inputSource, /<EyeOff\b/);
});

test("shared password input preserves password behavior and its value props", () => {
  assert.match(inputSource, /const isPasswordField = props\.type === "password"/);
  assert.match(inputSource, /type=\{isPasswordField \? passwordInputType\(isPasswordVisible\) : props\.type\}/);
  assert.match(inputSource, /\.\.\.props/);
});
