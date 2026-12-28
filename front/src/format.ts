const number = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dateTime = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });

/** Cours avec 6 chiffres significatifs et 2 décimales au moins : 2 950,12 (ETH/USDT), 1,06811 (EUR/USD). */
export function price(n: number): string {
  const decimals = n > 0 ? Math.min(Math.max(5 - Math.floor(Math.log10(n)), 2), 8) : 2;
  return n.toLocaleString("fr-FR", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

/** Devise de cotation d'un marché, celle des montants et des résultats : « EUR/USD » -> « USD ». */
export const quote = (symbol: string) => symbol.split("/")[1] ?? "";
export const money = (n: number, currency: string) => `${number.format(n)} ${currency}`;
export const signedMoney = (n: number, currency: string) => `${n > 0 ? "+" : ""}${money(n, currency)}`;
export const quantity = (n: number) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 5 }).format(n);
export const rsi = (n: number) => new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(n);
export const date = (iso: string) => dateTime.format(new Date(iso));
export const time = (iso: string) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
export const percent = (n: number) => new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 0 }).format(n);
export const signedPercent = (n: number, digits = 1) =>
  new Intl.NumberFormat("fr-FR", { style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: "exceptZero" }).format(n);

/** Temps restant avant une échéance, par exemple « 3 h 05 » ou « 12 min ». */
export function remaining(until: number): string {
  const minutes = Math.ceil((until - Date.now()) / 60_000);
  if (minutes <= 0) return "expiré";
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${String(minutes % 60).padStart(2, "0")}` : `${minutes} min`;
}

export const SIGNAL_STATUS: Record<string, string> = {
  pending: "à valider",
  approved: "ordre limite en attente",
  executing: "achat en cours",
  executed: "exécuté",
  rejected: "ignoré",
  expired: "expiré",
  failed: "échec",
};

export const EXIT_REASON: Record<string, string> = {
  stop_loss: "stop-loss",
  take_profit: "take-profit",
  time_stop: "durée max",
  manual: "manuel",
};
