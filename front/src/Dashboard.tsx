import { useCallback, useEffect, useState } from "react";

import { api, ApiError, errorMessage } from "./api";
import Market from "./Market";
import News from "./News";
import Positions from "./Positions";
import Signals from "./Signals";
import type { AccountName, Market as MarketData, Mode, News as NewsItem, Position, Signal, Status } from "./types";

const REFRESH_MS = 30_000; // le robot passe toutes les 60 s
const ACCOUNT_KEY = "trdr.account";
const MARKET_KEY = "trdr.market";

interface Data {
  status: Status;
  markets: MarketData[];
  signals: Signal[];
  positions: Position[];
  news: NewsItem[];
}

function storedAccount(): AccountName {
  return localStorage.getItem(ACCOUNT_KEY) === "real" ? "real" : "test";
}

export default function Dashboard({ onLogout }: { onLogout: () => void }) {
  const [account, setAccount] = useState<AccountName>(storedAccount);
  const [symbol, setSymbol] = useState(() => localStorage.getItem(MARKET_KEY));
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [status, markets, signals, positions, news] = await Promise.all([
        api<Status>("/api/status"),
        api<MarketData[]>("/api/market"),
        api<Signal[]>(`/api/signals?account=${account}`),
        api<Position[]>(`/api/positions?account=${account}`),
        api<NewsItem[]>("/api/news"),
      ]);
      setData({ status, markets, signals, positions, news });
      setUpdatedAt(new Date());
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return onLogout();
      setError(errorMessage(err));
    }
  }, [account, onLogout]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    const onVisible = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refresh]);

  function selectAccount(next: AccountName) {
    localStorage.setItem(ACCOUNT_KEY, next);
    setAccount(next);
  }

  function selectMarket(next: string) {
    localStorage.setItem(MARKET_KEY, next);
    setSymbol(next);
  }

  /** Exécute une action puis recharge, que l'action ait réussi ou non (un 409 change l'état côté serveur). */
  async function act(path: string, body?: unknown) {
    setBusy(true);
    try {
      await api(path, { method: body === undefined ? "POST" : "PUT", body });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return onLogout();
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
    await refresh();
  }

  if (!data) {
    return (
      <main className="dashboard">
        <p className="muted">{error ?? "Chargement…"}</p>
      </main>
    );
  }

  const { status, markets, signals, positions, news } = data;
  const current = status.accounts.find((a) => a.account === account) ?? status.accounts[0];
  // Marché affiché : le dernier choisi s'il est toujours suivi, sinon le premier.
  const rules = status.markets.find((m) => m.symbol === symbol) ?? status.markets[0];
  const market = markets.find((m) => m.symbol === rules.symbol);
  const real = account === "real";
  return (
    <main className={`dashboard${real ? " real" : ""}`}>
      <header>
        <h1>
          trdr <span className="muted">{rules.symbol} · {rules.timeframe}</span>
        </h1>
        <button type="button" onClick={onLogout}>
          Déconnexion
        </button>
      </header>

      <nav className="segmented accounts" aria-label="Compte">
        {status.accounts.map((a) => (
          <button
            key={a.account}
            type="button"
            aria-pressed={a.account === account}
            disabled={!a.enabled}
            title={a.enabled ? undefined : "Compte réel non configuré (REAL_ENABLED et clés Kraken dans le .env)"}
            onClick={() => selectAccount(a.account)}
          >
            {a.label}
            {a.pending_signals > 0 && <span className="count">{a.pending_signals}</span>}
          </button>
        ))}
      </nav>
      {real && <p className="warning">Compte réel : les ordres sont passés sur Kraken avec de l'argent réel.</p>}

      {error && <p className="error" role="alert">{error}</p>}

      {status.markets.length > 1 && (
        <nav className="segmented markets" aria-label="Marché">
          {status.markets.map((m) => (
            <button key={m.symbol} type="button" aria-pressed={m.symbol === rules.symbol} onClick={() => selectMarket(m.symbol)}>
              {m.symbol}
            </button>
          ))}
        </nav>
      )}
      {market && (
        <Market
          market={market}
          rules={rules}
          signals={signals.filter((s) => s.symbol === rules.symbol)}
          openPositions={positions.filter((p) => p.symbol === rules.symbol && p.status === "open").length}
        />
      )}

      {/* Le compte test est toujours automatique : le choix du mode ne concerne que le compte réel. */}
      {real && (
        <section className="card mode">
          <h2>Mode</h2>
          <div className="segmented" role="group" aria-label="Mode du robot">
            {(["manual", "auto"] as Mode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={current.mode === mode}
                disabled={busy || current.mode === mode}
                onClick={() => act("/api/settings/mode", { account, mode })}
              >
                {mode === "manual" ? "Manuel" : "Automatique"}
              </button>
            ))}
          </div>
          <p className="muted">
            {current.mode === "manual"
              ? "Chaque signal attend ta validation ci-dessous."
              : "Le robot place les ordres sans validation."}
          </p>
        </section>
      )}

      <Signals signals={signals} status={status} manual={current.mode === "manual"} busy={busy} onDecide={(id, decision) => act(`/api/signals/${id}/${decision}`)} />
      <Positions positions={positions} busy={busy} onClose={(id) => act(`/api/positions/${id}/close`)} />
      <News news={news} />

      {updatedAt && (
        <p className="muted footer">
          Actualisé à {updatedAt.toLocaleTimeString("fr-FR")} · <button type="button" className="link" onClick={refresh}>actualiser</button>
        </p>
      )}
    </main>
  );
}
