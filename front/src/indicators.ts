import type { Candle, Performance, Periods, Trade } from "./types";

export const RECENT_YEARS = 3;
const YEAR_MS = 365.25 * 86_400_000;

/** Moyenne mobile simple, NaN tant qu'il manque des valeurs. */
export function sma(values: number[], period: number): number[] {
  let sum = 0;
  return values.map((value, i) => {
    sum += value - (i >= period ? values[i - period] : 0);
    return i >= period - 1 ? sum / period : NaN;
  });
}

/** Bande de Bollinger haute : moyenne mobile plus `deviations` écarts-types. */
export function bollingerUpper(values: number[], period: number, deviations: number): number[] {
  return sma(values, period).map((mean, i) => {
    if (Number.isNaN(mean)) return NaN;
    let squares = 0;
    for (let k = i - period + 1; k <= i; k++) squares += (values[k] - mean) ** 2;
    return mean + deviations * Math.sqrt(squares / period);
  });
}

/** RSI avec lissage de Wilder. Vaut 50 quand le cours ne bouge pas. */
export function rsi(values: number[], period: number): number[] {
  let gain = 0;
  let loss = 0;
  return values.map((value, i) => {
    if (i === 0) return NaN;
    const delta = value - values[i - 1];
    const weight = i === 1 ? 1 : 1 / period;
    gain += (Math.max(delta, 0) - gain) * weight;
    loss += (Math.max(-delta, 0) - loss) * weight;
    if (i < period) return NaN;
    return gain + loss === 0 ? 50 : (100 * gain) / (gain + loss);
  });
}

/** Rendement annuel et perte maximale, depuis le début et sur les dernières années, à partir du gain de chaque bougie. */
export function periods(candles: Candle[], growth: number[], start: number): Periods {
  const end = candles[candles.length - 1].time;
  const measure = (since: number): Performance => {
    let equity = 1;
    let peak = 1;
    let maxLoss = 0;
    candles.forEach((candle, i) => {
      if (candle.time < since) return;
      equity *= growth[i];
      peak = Math.max(peak, equity);
      maxLoss = Math.min(maxLoss, equity / peak - 1);
    });
    return { annual: equity ** (YEAR_MS / (end - since)) - 1, maxLoss };
  };
  return { all: measure(start), recent: measure(end - RECENT_YEARS * YEAR_MS) };
}

/** Gain de chaque bougie en gardant le marché sans rien faire. */
export const holdGrowth = (candles: Candle[]) => candles.map((candle, i) => (i ? candle.adjusted / candles[i - 1].adjusted : 1));

/** Gain de chaque bougie en suivant une règle : 1 hors position. `open` : position encore ouverte. */
export function ruleGrowth(candles: Candle[], trades: Trade[], open: { entry: number; entryPrice: number } | null, buyFee: number, sellFee: number): number[] {
  const growth = candles.map(() => 1);
  const adjust = (i: number, value: number) => (value * candles[i].adjusted) / candles[i].close;
  for (const { entry, entryPrice, exit, exitPrice } of [...trades, ...(open ? [{ ...open, exit: candles.length, exitPrice: 0 }] : [])]) {
    for (let i = entry; i <= Math.min(exit, candles.length - 1); i++) {
      const from = i === entry ? adjust(i, entryPrice) * (1 + buyFee) : candles[i - 1].adjusted;
      const to = i === exit ? adjust(i, exitPrice) * (1 - sellFee) : candles[i].adjusted;
      growth[i] = to / from;
    }
  }
  return growth;
}
