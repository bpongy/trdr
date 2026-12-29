/** Toutes les heures sont en millisecondes (UTC). */

export interface Candle {
  time: number; // ouverture
  open: number;
  high: number;
  low: number;
  close: number;
  adjusted: number; // clôture dividendes réinvestis (égale à la clôture pour ETH)
}

export interface Quote {
  price: number;
  time: number;
}

/** Ce que renvoie une source de cours. */
export interface Feed {
  candles: Candle[]; // la dernière est en cours si `closesAt` est dans l'avenir
  quote: Quote;
  closesAt: number; // clôture de la dernière bougie
  intraday?: Quote[]; // cours plus fins que les bougies, pour la vue d'une semaine
}

export interface NewsItem {
  title: string;
  publisher: string;
  link: string;
  time: number;
}

export interface Trade {
  entry: number; // indices des bougies d'entrée et de sortie
  exit: number;
  entryTime: number;
  entryPrice: number;
  exitTime: number;
  exitPrice: number;
  reason: string;
  result: number; // frais inclus
}

/** Rendement annuel et perte maximale, capital réinvesti, sans levier. */
export interface Performance {
  annual: number;
  maxLoss: number;
}

export interface Periods {
  all: Performance; // tout l'historique
  recent: Performance; // RECENT_YEARS dernières années
}

export interface RuleView {
  title: string;
  /** Rien, signal si la bougie en cours finit ainsi, achat à exécuter, achat en cours. */
  state: "none" | "forming" | "order" | "position";
  text: string; // ce que la règle attend
  entry: { time: number; price: number } | null;
  trades: Trade[];
  performance: Periods;
}

export interface ChartCandle {
  time: number;
  close: number;
  sma: number | null;
  band: number | null; // bande de Bollinger haute
  rsi: number | null;
  buy: boolean; // signal d'achat à la clôture
}

/** Niveau de prix à repérer sur le graphique : ordre, entrée, stop, objectif. */
export interface Level {
  label: string;
  value: number;
}

export interface MarketView {
  inProgress: boolean;
  before: number; // cours de référence de la variation affichée
  candles: ChartCandle[];
  levels: Level[];
  rules: RuleView[];
  hold: Periods; // achat-conservation
  since: number; // début de l'historique
  /** Vue d'une semaine plus fine que les bougies, quand celles-ci sont trop espacées pour la dessiner. */
  week?: { timeframe: string; candles: ChartCandle[]; note: string };
}

export interface Market {
  name: string;
  timeframe: string;
  changeLabel: string; // « sur 24 h »
  trackedSince: number; // début du suivi à blanc : les trades antérieurs sont un backtest
  chart: { sma: number; band: number | null; rsiThreshold: { label: string; value: number; dy: number } }; // band : écarts-types
  note: string;
  load: () => Promise<Feed>;
  stream: (onQuote: (quote: Quote) => void) => () => void;
  /** Le cours en direct continue hors séance (QQQ) : à ignorer marché fermé. */
  sessionOnly: boolean;
  view: (feed: Feed, now: number) => MarketView;
  news?: { title: string; load: () => Promise<NewsItem[]> };
}
