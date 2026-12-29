export type Mode = "manual" | "auto";
export type AccountName = "test" | "real";

export interface Account {
  account: AccountName;
  label: string;
  enabled: boolean;
  mode: Mode;
  pending_signals: number;
}

/** Réglages d'un marché : chacun a les siens. */
export interface MarketRules {
  symbol: string;
  timeframe: string;
  signal_ttl_hours: number;
  entry_offset_pct: number;
  rsi_min: number;
  sma_slow: number;
  stop_loss_pct: number;
  take_profit_pct: number;
  max_hold_days: number;
  max_open_positions: number;
}

export interface Status {
  markets: MarketRules[];
  accounts: Account[];
}

export interface CandleState {
  time: string;
  close: number;
  sma_slow: number | null;
  bb_upper: number | null;
  rsi: number | null;
  trend: boolean;
  breakout: boolean;
  momentum: boolean;
}

export interface Stats {
  count: number;
  win_rate: number;
  avg_return: number;
}

export interface Market {
  symbol: string;
  live: {
    updated_at: string;
    price: number;
    change_24h: number | null;
    last_close: string;
    next_close: string;
    closed: CandleState;
    live: CandleState;
  } | null;
  odds: {
    computed_at: string;
    since: string;
    until: string;
    strategy: Stats;
    any_time: Stats;
    now: (Stats & { above_sma: boolean; rsi_from: number }) | null;
  } | null;
}

export type SignalStatus = "pending" | "approved" | "executing" | "executed" | "rejected" | "expired" | "failed";

export interface Signal {
  id: number;
  account: AccountName;
  created_at: string;
  symbol: string;
  timeframe: string;
  candle_time: string;
  price: number;
  stop_loss: number;
  take_profit: number;
  rsi: number;
  sma_fast: number;
  sma_slow: number;
  status: SignalStatus;
  decided_at: string | null;
  note: string | null;
}

export interface News {
  id: number;
  source: string;
  title: string;
  url: string;
  published_at: string;
  impact: number | null;
  direction: "up" | "down" | "neutral" | null;
  summary: string | null;
  notified: boolean;
}

export type ExitReason = "stop_loss" | "take_profit" | "time_stop" | "manual";

export interface Position {
  id: number;
  account: AccountName;
  signal_id: number | null;
  symbol: string;
  opened_at: string;
  entry_price: number;
  quantity: number;
  cost: number;
  stop_loss: number;
  take_profit: number;
  status: "open" | "closed";
  close_requested: boolean;
  closed_at: string | null;
  exit_price: number | null;
  exit_reason: ExitReason | null;
  pnl: number | null;
}

// --- Outil local de signaux (python -m trdr.watch), indépendant du robot ---

export interface WatchCandle {
  time: string;
  close: number;
  sma: number | null;
  band_high: number | null;
  band_low: number | null;
  rsi: number | null;
  buy: boolean; // conditions d'achat réunies à la clôture
  sell: boolean; // conditions de vente à découvert réunies
}

/** Conditions d'un sens sur une bougie : valeurs et seuils dans les prix du marché. */
export interface WatchChecks {
  trend: boolean;
  breakout: boolean;
  momentum: boolean;
  close: number;
  sma: number | null;
  band: number | null;
  rsi: number | null;
  rsi_limit: number;
}

/** Ordre limite en attente (entry_price nul) ou position simulée ouverte. */
export interface WatchPending {
  signal_time: string;
  limit: number;
  entry_time: string | null;
  entry_price: number | null;
  stop_loss: number;
  take_profit: number;
  until: string; // ordre : fin de validité ; position : durée maximale
}

export interface WatchSide {
  closed: WatchChecks;
  live: WatchChecks | null; // nul marché fermé
  pending: WatchPending | null;
  stats: Stats;
}

export interface WatchTrade {
  side: "buy" | "sell";
  entry_time: string;
  entry_price: number;
  exit_time: string;
  exit_price: number;
  reason: ExitReason | "signal";
  return_pct: number;
  rule?: string; // règle du Nasdaq
  model?: boolean; // trade du modèle combiné, suivi à blanc
}

/** Modèle combiné : prévision de la dernière clôture rapportée au seuil (achat dès 1, vente dès -1). */
export interface WatchModel {
  score: number | null;
  position: { side: "buy" | "sell"; entry_time: string | null; entry_price: number | null; candles_left: number } | null; // entrée nulle : à l'ouverture suivante
  hold: number; // durée d'une position, en bougies
  backtest_since: number; // année
  backtest: Stats;
  tracked_since: string;
  tracked: Stats;
}

export interface WatchRules {
  timeframe: string;
  sma_slow: number;
  rsi_min: number;
  bb_std: number;
  entry_offset_pct: number;
  stop_loss_pct: number;
  take_profit_pct: number;
  max_hold_days: number;
  signal_ttl_hours: number;
}

export interface WatchMarket {
  kind: "breakout";
  symbol: string;
  yahoo: string; // symbole Yahoo Finance
  markets: string[];
  rules: WatchRules;
  in_progress: boolean; // la dernière bougie est en cours
  next_close: string | null;
  day_ago: number | null; // cours 24 h plus tôt
  history_since: string;
  candles: WatchCandle[];
  sides: { buy: WatchSide; sell: WatchSide };
  trades: WatchTrade[];
  model: WatchModel;
}

/** Rendement annuel et perte maximale, capital réinvesti. */
export interface DipsPerformance {
  annual: number;
  max_loss: number;
}

export interface DipsPeriods {
  all: DipsPerformance; // tout l'historique
  recent: DipsPerformance; // `recent_years` dernières années
}

/** Règle d'achat des replis : conditions sur la dernière bougie, en cours ou clôturée. */
export interface DipsRule {
  key: "close_low" | "rsi";
  title: string;
  enter: boolean;
  leave: boolean;
  position: { entry_time: string; entry_price: number } | null;
  order: "buy" | "sell" | null; // à exécuter à la prochaine ouverture
  backtest: Stats;
  tracked: Stats;
  performance: DipsPeriods;
}

export interface DipsMarket {
  kind: "dips";
  symbol: string;
  yahoo: string;
  markets: string[];
  in_progress: boolean;
  next_close: string | null;
  previous_close: number;
  history_since: string;
  tracked_since: string;
  recent_years: number;
  settings: { rsi_max: number; sma: number; close_low: number; close_high: number; cost: number };
  now: { place: number | null; rsi: number; sma: number; close: number }; // place : clôture dans l'amplitude du jour, de 0 à 1
  candles: WatchCandle[];
  rules: DipsRule[];
  hold: DipsPeriods; // achat-conservation
  trades: WatchTrade[];
}

export interface WatchQuote {
  price: number;
  time: string;
}
