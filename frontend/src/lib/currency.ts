// Static currency formatter for US Dollar (USD)
// This ensures consistent formatting across the app

const CURRENCY_SYMBOL = "$";
const CURRENCY_LOCALE = "en-US";

/**
 * Format a number as US Dollar currency
 * This is STATIC - it will always use USD regardless of browser settings
 */
export function formatCurrency(amount: number | string | undefined): string {
  const num = typeof amount === "string" ? parseFloat(amount) : (amount ?? 0);

  if (isNaN(num)) return `${CURRENCY_SYMBOL}0.00`;

  // Always use the same format: $1,234.56
  const formatted = num.toLocaleString(CURRENCY_LOCALE, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  return `${CURRENCY_SYMBOL}${formatted}`;
}

/**
 * Format currency without decimals for whole numbers
 */
export function formatCurrencyWhole(amount: number | string | undefined): string {
  const num = typeof amount === "string" ? parseFloat(amount) : (amount ?? 0);

  if (isNaN(num)) return `${CURRENCY_SYMBOL}0`;

  // Check if it's a whole number
  if (Number.isInteger(num)) {
    return `${CURRENCY_SYMBOL}${num.toLocaleString(CURRENCY_LOCALE)}`;
  }

  return formatCurrency(num);
}

/**
 * Parse currency string back to number
 */
export function parseCurrency(value: string): number {
  // Remove currency symbol and whitespace
  const clean = value.replace(/\$\s?/g, "").replace(/,/g, "").trim();
  const num = parseFloat(clean);
  return isNaN(num) ? 0 : num;
}
