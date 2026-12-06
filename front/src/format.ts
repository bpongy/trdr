const number = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dateTime = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });

export const price = (n: number) => number.format(n);
export const usdt = (n: number) => `${number.format(n)} USDT`;
export const signedUsdt = (n: number) => `${n > 0 ? "+" : ""}${number.format(n)} USDT`;
export const quantity = (n: number) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 5 }).format(n);
export const rsi = (n: number) => new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(n);
export const date = (iso: string) => dateTime.format(new Date(iso));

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
