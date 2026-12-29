import { yahooDaily, yahooNews, yahooStream } from "./feeds";
import { percent, price, rsi as formatRsi } from "./format";
import { holdGrowth, periods, rsi, ruleGrowth, sma } from "./indicators";
import type { Candle, Feed, Market, MarketView, RuleView, Trade } from "./types";

/*
 * Achat des replis sur le Nasdaq 100 (ETF QQQ, bougies journalières), sans stop ni objectif.
 * Signal à la clôture, ordre à l'ouverture suivante.
 * Règles figées le 28 déc. 2026, retenues parmi 28 386 réglages : les changer annule le suivi à blanc.
 */
const YAHOO = "QQQ";
const COST = 0.0002; // aller-retour : écart de cours et commission
const RSI_PERIOD = 3;
const RSI_MAX = 30;
const SMA_EXIT = 5;
const CLOSE_LOW = 0.2; // place de la clôture dans l'amplitude du jour, de 0 (plus bas) à 1 (plus haut)
const CLOSE_HIGH = 0.5;
const CHART_CANDLES = 150;
const NEWS_COUNT = 8;

interface Rule {
  title: string;
  enter: boolean[];
  leave: boolean[];
  waiting: string;
  holding: string;
}

/** Trades clôturés, position ouverte et ordre pour la prochaine ouverture. Seules les `closed` premières bougies donnent un signal. */
export function simulate(candles: Candle[], closed: number, { enter, leave }: Pick<Rule, "enter" | "leave">) {
  const opening = (i: number) => (candles[i].open * candles[i].adjusted) / candles[i].close;
  const trades: Trade[] = [];
  let entry: number | null = null;
  for (let i = 1; i < candles.length; i++) {
    if (entry === null) {
      if (enter[i - 1]) entry = i;
    } else if (leave[i - 1] && !enter[i - 1]) {
      trades.push({
        entry,
        exit: i,
        entryTime: candles[entry].time,
        entryPrice: candles[entry].open,
        exitTime: candles[i].time,
        exitPrice: candles[i].open,
        reason: "signal",
        result: opening(i) / opening(entry) - 1 - COST,
      });
      entry = null;
    }
  }
  const last = closed - 1;
  let order: "buy" | "sell" | null = null;
  if (closed === candles.length) {
    if (entry === null && enter[last]) order = "buy";
    else if (entry !== null && leave[last] && !enter[last]) order = "sell";
  }
  return { trades, entry, order };
}

export function rules(candles: Candle[]): Rule[] {
  const adjusted = candles.map((candle) => candle.adjusted);
  const strength = rsi(adjusted, RSI_PERIOD);
  const mean = sma(adjusted, SMA_EXIT);
  const place = candles.map(({ high, low, close }) => (close - low) / (high - low)); // NaN si le cours n'a pas bougé : aucun signal
  const last = candles.length - 1;
  return [
    {
      title: "Clôture basse",
      enter: place.map((value) => value < CLOSE_LOW),
      leave: place.map((value) => value > CLOSE_HIGH),
      waiting:
        `Achète quand la journée finit près de son plus bas (dans les ${percent(CLOSE_LOW)} du bas).` +
        (Number.isNaN(place[last]) ? "" : ` Dernière séance : à ${percent(place[last])} (0 % = plus bas du jour, 100 % = plus haut).`),
      holding: "Vend quand la journée finit dans sa moitié haute.",
    },
    {
      title: "RSI court",
      enter: strength.map((value) => value < RSI_MAX),
      leave: adjusted.map((value, i) => value > mean[i]),
      waiting: `Achète après une forte baisse de quelques jours (RSI sous ${RSI_MAX}). RSI actuel : ${formatRsi(strength[last])}.`,
      holding: `Vend quand le cours repasse au-dessus de sa moyenne ${SMA_EXIT} jours (${price(mean[last])}).`,
    },
  ];
}

function view({ candles, closesAt }: Feed, now: number): MarketView {
  const inProgress = now < closesAt;
  const last = candles.length - 1;
  const all = rules(candles);
  const start = candles[0].time;

  const views = all.map((rule): RuleView => {
    const { trades, entry, order } = simulate(candles, candles.length - Number(inProgress), rule);
    const open = entry === null ? null : { entry, entryPrice: candles[entry].open };
    return {
      title: rule.title,
      state: open ? "position" : order ? "order" : inProgress && rule.enter[last] ? "forming" : "none",
      text: order ? `${order === "buy" ? "Achat" : "Vente"} à la prochaine ouverture.` : open ? rule.holding : rule.waiting,
      entry: open && { time: candles[open.entry].time, price: open.entryPrice },
      trades,
      performance: periods(candles, ruleGrowth(candles, trades, open, COST / 2, COST / 2), start),
    };
  });

  const adjusted = candles.map((candle) => candle.adjusted);
  const mean = sma(adjusted, SMA_EXIT);
  const strength = rsi(adjusted, RSI_PERIOD);
  return {
    inProgress,
    before: candles[last - 1].close,
    candles: candles
      .map((candle, i) => ({
        time: candle.time,
        close: candle.close,
        sma: (mean[i] * candle.close) / candle.adjusted, // ramenée au cours affiché
        band: null,
        rsi: strength[i],
        buy: all.some((rule) => rule.enter[i]),
      }))
      .slice(-CHART_CANDLES),
    levels: views.flatMap(({ title, entry }) => (entry ? [{ label: `${title} : entrée`, value: entry.price }] : [])),
    rules: views,
    hold: periods(candles, holdGrowth(candles), start),
    since: start,
  };
}

export const nasdaq: Market = {
  name: "Nasdaq 100",
  timeframe: "1 jour",
  changeLabel: "sur la séance",
  trackedSince: Date.UTC(2026, 11, 28, 21),
  chart: { sma: SMA_EXIT, band: null, rsiThreshold: { label: `Achat sous ${RSI_MAX}`, value: RSI_MAX, dy: 12 } },
  note:
    "Cours de l'ETF QQQ, qui suit le Nasdaq 100 (Yahoo Finance). Signal à la clôture de la séance, achat ou vente à l'ouverture suivante, sans stop ni objectif. " +
    "Résultats dividendes compris, nets d'un coût de 0,02 % par aller-retour.",
  load: () => yahooDaily(YAHOO),
  stream: (onQuote) => yahooStream(YAHOO, onQuote),
  sessionOnly: true,
  view,
  news: { title: "Actualités du Nasdaq", load: () => yahooNews("^NDX", NEWS_COUNT) },
};
