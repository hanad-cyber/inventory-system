export function stripDigits(value: string): string {
  return value.replace(/\d+/g, "");
}

export function sanitizePhoneInput(value: string): string {
  return value.replace(/[^\d+\-()\s]/g, "");
}

export function sanitizeNumericInput(
  value: string,
  options: { allowDecimal?: boolean; allowNegative?: boolean } = {},
): string {
  const { allowDecimal = true, allowNegative = false } = options;
  const cleaned = value.replace(/[^\d.-]/g, "");
  const hasLeadingMinus = allowNegative && cleaned.startsWith("-");
  const withoutMinus = cleaned.replace(/-/g, "");
  const normalized = hasLeadingMinus ? `-${withoutMinus}` : withoutMinus;

  if (!allowDecimal) {
    return normalized.replace(/\./g, "");
  }

  const firstDotIndex = normalized.indexOf(".");
  if (firstDotIndex === -1) {
    return normalized;
  }

  const whole = normalized.slice(0, firstDotIndex);
  const fraction = normalized.slice(firstDotIndex + 1).replace(/\./g, "");
  return `${whole}.${fraction}`;
}
