import { binanceCandles, binanceStream } from "./feeds";
import { date, price, signedPercent } from "./format";
import { bollingerUpper, holdGrowth, periods, rsi, ruleGrowth, sma } from "./indicators";
import type { Candle, Feed, Level, Market, MarketView, RuleView, Trade } from "./types";

/*
 * Achat des cassures d'ETH dans une tendance haussière (bougies de 4 h).
 * Signal à la clôture, ordre limite un peu plus bas, puis stop, objectif ou durée maximale.
 */
const SYMBOL = "ETHUSDT";
const HOUR = 3_600_000;
const STEP = 4 * HOUR;
const SMA_PERIOD = 200;
const RSI_PERIOD = 14;
const RSI_MIN = 70;
const BAND_PERIOD = 20;
const BAND_DEVIATIONS = 1;
const ENTRY_OFFSET = 0.005; // ordre limite sous la clôture du signal
const ORDER_TTL = 12 * HOUR;
const STOP_LOSS = 0.04;
const TAKE_PROFIT = 0.3;
const MAX_HOLD = 7 * 24 * HOUR;
const BUY_FEE = 0.0025; // frais courants d'une plateforme d'échange : ordre limite à l'achat, au marché à la vente
const SELL_FEE = 0.004;
const START = Date.UTC(2021, 0, 1); // les résultats ne comptent qu'à partir de 2021
const WARMUP = Date.UTC(2020, 10, 1); // de quoi calculer la moyenne 200 au départ
const CHART_CANDLES = 150;

interface Pending {
  limit: number;
  deadline: number;
  entry: number | null; // bougie d'entrée, nulle si l'ordre n'est pas exécuté
  entryPrice: number;
}

/** Trades clôturés, puis ordre ou position en cours. Un seul à la fois. `closed` : nombre de bougies clôturées. */
export function simulate(candles: Candle[], signals: boolean[], closed: number): { trades: Trade[]; pending: Pending | null } {
  const trades: Trade[] = [];
  let i = 0;
  while (i < closed) {
    if (!signals[i]) {
      i++;
      continue;
    }
    const limit = candles[i].close * (1 - ENTRY_OFFSET);
    const deadline = candles[i].time + STEP + ORDER_TTL;
    let entry = i + 1;
    while (entry < candles.length && candles[entry].time < deadline && candles[entry].low > limit) entry++;
    if (entry >= candles.length) return { trades, pending: { limit, deadline, entry: null, entryPrice: limit } };
    if (candles[entry].time >= deadline) {
      i = entry; // ordre expiré sans exécution
      continue;
    }

    const entryPrice = Math.min(candles[entry].open, limit); // ouverture déjà sous la limite : exécuté à l'ouverture
    const exit = findExit(candles, entry, entryPrice, closed);
    if (!exit) return { trades, pending: { limit, deadline, entry, entryPrice } };
    trades.push({
      entry,
      exit: exit.at,
      entryTime: candles[entry].time,
      entryPrice,
      exitTime: candles[exit.at].time + STEP,
      exitPrice: exit.price,
      reason: exit.reason,
      result: (exit.price * (1 - SELL_FEE)) / (entryPrice * (1 + BUY_FEE)) - 1,
    });
    i = exit.at + 1;
  }
  return { trades, pending: null };
}

/** Stop et objectif touchés dans la même bougie : on retient le stop. */
function findExit(candles: Candle[], entry: number, entryPrice: number, closed: number) {
  const stop = entryPrice * (1 - STOP_LOSS);
  const target = entryPrice * (1 + TAKE_PROFIT);
  for (let at = entry; at < candles.length; at++) {
    const { time, open, high, low, close } = candles[at];
    if (low <= stop) return { at, price: Math.min(stop, open), reason: "stop" };
    if (high >= target) return { at, price: Math.max(target, open), reason: "objectif" };
    if (at < closed && time + STEP - candles[entry].time >= MAX_HOLD) return { at, price: close, reason: "durée max" };
  }
  return null;
}

export function indicators(candles: Candle[]) {
  const closes = candles.map((candle) => candle.close);
  const mean = sma(closes, SMA_PERIOD);
  const band = bollingerUpper(closes, BAND_PERIOD, BAND_DEVIATIONS);
  const strength = rsi(closes, RSI_PERIOD);
  const met = candles.map(({ close }, i) => Number(close > mean[i]) + Number(close > band[i]) + Number(strength[i] > RSI_MIN));
  return { mean, band, strength, met, signals: met.map((count, i) => count === 3 && candles[i].time >= START) };
}

function view({ candles, closesAt }: Feed, now: number): MarketView {
  const inProgress = now < closesAt;
  const last = candles.length - 1;
  const { mean, band, strength, met, signals } = indicators(candles);
  const { trades, pending } = simulate(candles, signals, candles.length - Number(inProgress));
  const open = pending && pending.entry !== null ? { entry: pending.entry, entryPrice: pending.entryPrice } : null;

  let state: RuleView["state"] = inProgress && signals[last] ? "forming" : "none";
  let text =
    `Achète quand le cours accélère à la hausse : au-dessus de sa moyenne ${SMA_PERIOD}, au-dessus de sa bande haute, et RSI au-dessus de ${RSI_MIN}. ` +
    `En ce moment : ${met[last]} condition${met[last] > 1 ? "s" : ""} sur 3.`;
  const levels: Level[] = [];
  if (open) {
    const stop = open.entryPrice * (1 - STOP_LOSS);
    const target = open.entryPrice * (1 + TAKE_PROFIT);
    state = "position";
    text = `Vend si le cours touche ${price(stop)} (stop) ou ${price(target)} (objectif), au plus tard le ${date(candles[open.entry].time + MAX_HOLD)}.`;
    levels.push({ label: "Entrée", value: open.entryPrice }, { label: "Stop", value: stop }, { label: "Objectif", value: target });
  } else if (pending && now < pending.deadline) {
    state = "order";
    text = `Signal donné : achat si le cours descend à ${price(pending.limit)} avant le ${date(pending.deadline)}.`;
    levels.push({ label: "Ordre d'achat", value: pending.limit });
  }

  const number = (value: number) => (Number.isNaN(value) ? null : value);
  return {
    inProgress,
    before: candles[Math.max(last - (24 * HOUR) / STEP, 0)].close,
    candles: candles
      .map((candle, i) => ({ time: candle.time, close: candle.close, sma: number(mean[i]), band: number(band[i]), rsi: number(strength[i]), buy: signals[i] }))
      .slice(-CHART_CANDLES),
    levels,
    rules: [
      {
        title: "Cassure",
        state,
        text,
        entry: open && { time: candles[open.entry].time, price: open.entryPrice },
        trades,
        performance: periods(candles, ruleGrowth(candles, trades, open, BUY_FEE, SELL_FEE), START),
      },
    ],
    hold: periods(candles, holdGrowth(candles), START),
    since: START,
  };
}

export const eth: Market = {
  name: "ETH",
  timeframe: "4 h",
  changeLabel: "sur 24 h",
  trackedSince: Date.UTC(2026, 11, 29),
  chart: { sma: SMA_PERIOD, band: BAND_DEVIATIONS, rsiThreshold: { label: `Achat au-dessus de ${RSI_MIN}`, value: RSI_MIN, dy: -4 } },
  note:
    `Cours ETH/USDT de Binance. Signal à la clôture d'une bougie de 4 h, achat ${signedPercent(ENTRY_OFFSET).replace("+", "")} plus bas s'il est atteint dans les 12 h, ` +
    `vente au stop (${signedPercent(-STOP_LOSS, 0)}), à l'objectif (${signedPercent(TAKE_PROFIT, 0)}) ou après 7 jours. ` +
    "Résultats nets de frais (0,25 % à l'achat, 0,4 % à la vente).",
  load: binanceCandles(SYMBOL, "4h", STEP, WARMUP),
  stream: (onQuote) => binanceStream(SYMBOL, onQuote),
  sessionOnly: false,
  view,
};
