const french = (options: Intl.NumberFormatOptions) => new Intl.NumberFormat("fr-FR", options);
const dateTime = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });
const oneDecimal = french({ minimumFractionDigits: 1, maximumFractionDigits: 1 });
const twoDecimals = french({ minimumFractionDigits: 2, maximumFractionDigits: 2 });
const wholePercent = french({ style: "percent", maximumFractionDigits: 0 });

export const price = (n: number) => twoDecimals.format(n);
export const rsi = (n: number) => oneDecimal.format(n);
export const percent = (n: number) => wholePercent.format(n);
export const signedPercent = (n: number, digits = 1) =>
  french({ style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: "exceptZero" }).format(n);
export const date = (ms: number) => dateTime.format(ms);
export const day = (ms: number) => new Date(ms).toLocaleDateString("fr-FR");
/** Ancienneté : « il y a 12 min », « il y a 3 h », puis la date. */
export function ago(ms: number): string {
  const minutes = Math.max(Math.round((Date.now() - ms) / 60_000), 0);
  if (minutes < 60) return `il y a ${minutes} min`;
  if (minutes < 24 * 60) return `il y a ${Math.round(minutes / 60)} h`;
  return day(ms);
}

export const time = (ms: number) => new Date(ms).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
