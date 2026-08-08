export function passwordInputType(isVisible: boolean): "password" | "text" {
  return isVisible ? "text" : "password";
}

export function passwordToggleLabel(isVisible: boolean): "Show password" | "Hide password" {
  return isVisible ? "Hide password" : "Show password";
}

export function togglePasswordVisibility(isVisible: boolean): boolean {
  return !isVisible;
}
