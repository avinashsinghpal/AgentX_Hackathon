/**
 * Shared INR & Indian date formatting helpers for SellerResolve UI.
 */

export function formatINR(amountMajor: number | null | undefined, currency = "INR"): string {
  const num = Number(amountMajor ?? 0);
  const safe = Number.isFinite(num) ? num : 0;
  const cur = (currency || "INR").toUpperCase();
  const hasDecimals = Math.round(safe * 100) % 100 !== 0;

  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: cur,
      minimumFractionDigits: hasDecimals ? 2 : 0,
      maximumFractionDigits: hasDecimals ? 2 : 0,
    }).format(safe);
  } catch {
    const formatted = safe.toLocaleString("en-IN", {
      minimumFractionDigits: hasDecimals ? 2 : 0,
      maximumFractionDigits: hasDecimals ? 2 : 0,
    });
    return cur === "INR" ? `\u20B9${formatted}` : `${cur} ${formatted}`;
  }
}

export function formatINRMinor(amountMinor: number | null | undefined, currency = "INR"): string {
  const minor = Number(amountMinor ?? 0);
  const safeMinor = Number.isFinite(minor) ? minor : 0;
  return formatINR(safeMinor / 100, currency);
}

export function formatDateIN(value: string | null | undefined): string {
  if (!value) return "-";
  try {
    return new Date(value).toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  } catch {
    return value;
  }
}

