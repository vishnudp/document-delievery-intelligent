/** Numbers for people. */
export const number = (n: number) => Math.round(n).toLocaleString("en-US");
export const count = (n: number) => (n < 10_000 ? number(n) : new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n));
/** Small amounts keep enough digits to be compared. */
export const money = (usd: number) => usd.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: usd > 0 && usd < 0.1 ? 4 : 2 });
export function duration(s: number): string {
  if (s < 60) return `${s < 10 ? Number(s.toFixed(1)) : Math.round(s)} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}
