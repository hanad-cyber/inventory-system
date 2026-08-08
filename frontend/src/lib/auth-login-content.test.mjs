import assert from "node:assert/strict";
import test from "node:test";

import { AUTH_LOGIN_CONTENT } from "./auth-login-content.ts";

test("workspace login uses the concise workspace copy without marketing badges", () => {
  const content = AUTH_LOGIN_CONTENT.workspace;
  assert.equal(content.formHeading, "Welcome back");
  assert.equal(content.formSubtitle, "Sign in to continue");
  assert.equal(content.alternateAction, "Go to cashier portal");
  assert.equal(content.description.includes("Real-time"), false);
});

test("cashier login uses the concise terminal copy without a capabilities card", () => {
  const content = AUTH_LOGIN_CONTENT.cashier;
  assert.equal(content.label, "Cashier terminal");
  assert.equal(content.formHeading, "Cashier Sign In");
  assert.equal(content.alternateAction, "Back to workspace login");
  assert.equal(content.description.includes("Dual verification"), false);
});
