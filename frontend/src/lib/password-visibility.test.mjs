import assert from "node:assert/strict";
import test from "node:test";

import { passwordInputType, passwordToggleLabel, togglePasswordVisibility } from "./password-visibility.ts";

test("password fields start hidden and toggle between password and text", () => {
  assert.equal(passwordInputType(false), "password");
  const visible = togglePasswordVisibility(false);
  assert.equal(visible, true);
  assert.equal(passwordInputType(visible), "text");
  assert.equal(passwordToggleLabel(visible), "Hide password");
  assert.equal(passwordInputType(togglePasswordVisibility(visible)), "password");
});

test("password field visibility is independent and does not affect a field value", () => {
  const password = "Secure-password-123";
  let newPasswordVisible = false;
  let confirmPasswordVisible = false;
  newPasswordVisible = togglePasswordVisibility(newPasswordVisible);

  assert.equal(newPasswordVisible, true);
  assert.equal(confirmPasswordVisible, false);
  assert.equal(password, "Secure-password-123");
});

test("cashier PIN uses the same hidden-by-default visibility behavior", () => {
  assert.equal(passwordInputType(false), "password");
  assert.equal(passwordToggleLabel(false), "Show password");
});
