export type Mode = "manual" | "auto";
export type AccountName = "test" | "real";

export interface Account {
  account: AccountName;
  label: string;
  enabled: boolean;
  mode: Mode;
  open_positions: number;
  pending_signals: number;
}

export interface Status {
  symbol: string;
  timeframe: string;
  signal_ttl_hours: number;
  entry_offset_pct: number;
  accounts: Account[];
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
