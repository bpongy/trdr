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
