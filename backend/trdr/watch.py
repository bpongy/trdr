"""Outil local de signaux, indépendant du robot : aucun ordre, aucun compte, aucune base.

    python -m trdr.watch        # http://127.0.0.1:8010, page : http://localhost:5173/signaux.html (npm run dev)

Cours Yahoo Finance (API publique non officielle, sans clé, un cours par minute environ). La stratégie du robot y est simulée
dans les deux sens : l'achat, et la vente à découvert, qui est la même stratégie appliquée au
cours inversé (USD/EUR pour EUR/USD). Pour chaque sens : conditions du moment, ordre ou position
simulés en cours, et taux de réussite des signaux passés depuis 2010. S'y ajoute un modèle qui combine
tous les indicateurs (model.py), suivi à blanc depuis `TRACKED_SINCE`.

Le Nasdaq 100 a ses propres règles, à l'achat seul et en bougies journalières (dips.py).
"""

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
from fastapi import FastAPI, HTTPException

from . import dips, model
from .backtest import Trade, simulate, stats
from .config import MarketSettings
from .db import utcnow
from .strategy import StrategyParams, add_indicators, conditions, levels, timeframe_delta

YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
CHART_CANDLES = 150
LAST_TRADES = 12
PIP = 0.0001  # coût supposé d'un aller-retour chez un courtier en devises, compté dans tous les résultats
# Début du suivi à blanc : seuls les trades du modèle ouverts depuis comptent, les précédents sont un backtest.
TRACKED_SINCE = datetime(2026, 12, 28, 20, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Watched:
    yahoo: str  # symbole Yahoo Finance
    settings: MarketSettings
    history: Path  # bougies 4 h Dukascopy depuis 2010, prolongées par Yahoo


# Marchés suivis : réglages du robot, sorties à l'échelle de la volatilité du marché.
WATCHED = {
    "EUR/USD": Watched(
        "EURUSD=X",
        MarketSettings(entry_offset_pct=0.002, stop_loss_pct=0.008, take_profit_pct=0.02, max_hold_days=14, fee_pct=PIP / 2, maker_fee_pct=PIP / 2),
        Path(__file__).with_name("data") / "eurusd_4h.csv.gz",
    ),
}

NASDAQ = "Nasdaq 100"
MARKETS = [*WATCHED, NASDAQ]

_cache: dict[tuple, tuple[float, pd.DataFrame]] = {}
_past: dict[str, tuple[datetime, dict]] = {}


def fetch(symbol: str, interval: str, span: str, ttl: float) -> pd.DataFrame:
    """Bougies Yahoo (la dernière ligne est le cours du moment), gardées `ttl` secondes. `span` : « max » pour tout l'historique.

    Yahoo en panne : la dernière réponse connue sert encore, s'il y en a une.
    """
    key = (symbol, interval, span)
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    # range=max ne rend que des bougies mensuelles : tout l'historique se demande par dates
    period = {"period1": 0, "period2": int(time.time())} if span == "max" else {"range": span}
    try:
        response = httpx.get(YAHOO_URL.format(symbol=symbol), params={"interval": interval, **period}, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        if hit:
            return hit[1]
        raise HTTPException(502, f"Yahoo Finance ne répond pas ({type(exc).__name__})") from None
    quote = result["indicators"]["quote"][0]
    columns = {name: quote[name] for name in ("open", "high", "low", "close", "volume")}
    if "adjclose" in result["indicators"]:
        columns["adj"] = result["indicators"]["adjclose"][0]["adjclose"]  # dividendes réinvestis
    df = pd.DataFrame({"time": pd.to_datetime(result["timestamp"], unit="s", utc=True), **columns}).dropna(subset=["close"])
    session = result["meta"]["currentTradingPeriod"]["regular"]
    df.attrs["session"] = tuple(pd.Timestamp(session[edge], unit="s", tz="UTC") for edge in ("start", "end"))
    _cache[key] = (time.monotonic() + ttl, df)
    return df


def candles(symbol: str, span: str, ttl: float, tf: timedelta) -> pd.DataFrame:
    """Bougies horaires Yahoo regroupées à l'unité de temps de la stratégie, calées comme celles du robot."""
    hourly = fetch(symbol, "1h", span, ttl)
    grouped = hourly.resample(tf, on="time", origin="epoch").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return grouped.dropna(subset=["close"]).reset_index()


def inverse(df: pd.DataFrame) -> pd.DataFrame:
    """Cours inversé : y acheter, c'est vendre à découvert le marché d'origine."""
    return df.assign(open=1 / df["open"], close=1 / df["close"], high=1 / df["low"], low=1 / df["high"])


def trade_view(t: Trade, side: str, entry_price: float, exit_price: float) -> dict:
    return {
        "side": side,
        "entry_time": t.entry_time.isoformat(),
        "entry_price": entry_price,
        "exit_time": t.exit_time.isoformat(),
        "exit_price": exit_price,
        "reason": t.reason,
        "return_pct": t.return_pct,
    }


class Side:
    """Un sens de la stratégie (achat, ou vente à découvert sur le cours inversé), prix rendus dans ceux du marché."""

    def __init__(self, df: pd.DataFrame, cfg: MarketSettings, sell: bool):
        self.cfg, self.sell = cfg, sell
        self.params = StrategyParams.from_settings(cfg)
        self.tf = timeframe_delta(cfg.timeframe)
        self.series = inverse(df) if sell else df
        self.ind = add_indicators(self.series, self.params)

    def price(self, value: float) -> float | None:
        return None if pd.isna(value) else float(1 / value if self.sell else value)

    def simulate(self) -> tuple[list[Trade], object]:
        return simulate(
            self.series,
            self.params,
            tf=self.tf,
            max_hold=timedelta(days=self.cfg.max_hold_days),
            order_ttl=timedelta(hours=self.cfg.signal_ttl_hours),
            fee_pct=self.cfg.fee_pct,
            maker_fee_pct=self.cfg.maker_fee_pct,
        )

    def checks(self, row) -> dict:
        """Conditions d'une bougie, avec la valeur et le seuil de chacune dans les prix du marché."""
        rsi = None if pd.isna(row.rsi) else float(100 - row.rsi if self.sell else row.rsi)
        rsi_limit = 100 - self.params.rsi_min if self.sell else self.params.rsi_min
        return conditions(row, self.params) | {"close": self.price(row.close), "sma": self.price(row.sma_slow), "band": self.price(row.bb_upper), "rsi": rsi, "rsi_limit": rsi_limit}

    def trade(self, t: Trade) -> dict:
        return trade_view(t, "sell" if self.sell else "buy", self.price(t.entry_price), self.price(t.exit_price))

    def pending(self, now: datetime, live_time) -> dict | None:
        """Ordre limite en attente ou position ouverte à l'instant `now`, niveaux compris."""
        current = self.simulate()[1]
        if current is None or current.signal_time == live_time:  # la bougie en cours n'a pas encore signalé
            return None
        expires = current.signal_time + self.tf + timedelta(hours=self.cfg.signal_ttl_hours)
        if current.entry_price is None and now >= expires:
            return None
        stop_loss, take_profit = levels(current.entry_price or current.limit, self.params)
        return {
            "signal_time": current.signal_time.isoformat(),
            "limit": self.price(current.limit),
            "entry_time": current.entry_time and current.entry_time.isoformat(),
            "entry_price": current.entry_price and self.price(current.entry_price),
            "stop_loss": self.price(stop_loss),
            "take_profit": self.price(take_profit),
            # Ordre : fin de validité. Position : durée maximale.
            "until": (current.entry_time + timedelta(days=self.cfg.max_hold_days) if current.entry_time else expires).isoformat(),
        }


def past_view(name: str, now: datetime) -> dict:
    """Simulations sur les bougies clôturées depuis 2010, refaites une fois par bougie."""
    watched = WATCHED[name]
    tf = timeframe_delta(watched.settings.timeframe)
    recent = candles(watched.yahoo, "730d", 3600, tf)  # le plus long historique horaire de Yahoo
    recent = recent[recent["time"] + tf <= now]
    last = recent["time"].iloc[-1]
    hit = _past.get(name)
    if hit and hit[0] == last:
        return hit[1]

    df = pd.read_csv(watched.history, parse_dates=["time"])
    df = pd.concat([df, recent[recent["time"] > df["time"].iloc[-1]]], ignore_index=True)
    stats_by_side, trades = {}, []
    for key, sell in (("buy", False), ("sell", True)):
        side = Side(df, watched.settings, sell)
        closed = side.simulate()[0]
        stats_by_side[key] = stats([t.return_pct for t in closed])
        trades += [side.trade(t) for t in closed]

    combined = model.run(df, tf, PIP)
    tracked = [(side, t) for side, t in combined["trades"] if t.entry_time >= TRACKED_SINCE]
    trades += [trade_view(t, side, t.entry_price, t.exit_price) | {"model": True} for side, t in tracked]
    view = {
        "history_since": df["time"].iloc[0].isoformat(),
        "stats": stats_by_side,
        "trades": sorted(trades, key=lambda t: t["entry_time"], reverse=True)[:LAST_TRADES],
        "model": {
            "score": combined["score"],
            "position": combined["position"],
            "hold": model.HOLD,
            "backtest_since": model.FIRST_YEAR,
            "backtest": stats([t.return_pct for _, t in combined["trades"] if t.entry_time < TRACKED_SINCE]),
            "tracked_since": TRACKED_SINCE.isoformat(),
            "tracked": stats([t.return_pct for _, t in tracked]),
        },
    }
    _past[name] = (last, view)
    return view


def market_view(name: str) -> dict:
    watched = WATCHED[name]
    cfg = watched.settings
    tf = timeframe_delta(cfg.timeframe)
    now = utcnow()
    recent = candles(watched.yahoo, "3mo", 60, tf)  # assez pour la moyenne lente, la dernière bougie étant en cours
    past = past_view(name, now)

    in_progress = recent["time"].iloc[-1] + tf > now  # faux marché fermé : la dernière bougie est clôturée
    live_time = recent["time"].iloc[-1] if in_progress else None
    closed_at = -2 if in_progress else -1
    day_ago = recent[recent["time"] <= now - timedelta(days=1)]

    sides = {}
    for key, sell in (("buy", False), ("sell", True)):
        side = Side(recent, cfg, sell)
        sides[key] = {
            "closed": side.checks(side.ind.iloc[closed_at]),
            "live": side.checks(side.ind.iloc[-1]) if in_progress else None,
            "pending": side.pending(now, live_time),
            "stats": past["stats"][key],
            "ind": side.ind,
            "side": side,
        }

    buy, sell = sides["buy"], sides["sell"]
    chart = [
        {
            "time": row.time.isoformat(),
            "close": float(row.close),
            "sma": buy["side"].price(row.sma_slow),
            "band_high": buy["side"].price(row.bb_upper),
            "band_low": sell["side"].price(low.bb_upper),
            "rsi": None if pd.isna(row.rsi) else float(row.rsi),
            "buy": all(conditions(row, buy["side"].params).values()),
            "sell": all(conditions(low, sell["side"].params).values()),
        }
        for row, low in zip(buy["ind"].tail(CHART_CANDLES).itertuples(), sell["ind"].tail(CHART_CANDLES).itertuples())
    ]
    return {
        "kind": "breakout",
        "symbol": name,
        "yahoo": watched.yahoo,  # la page s'abonne elle-même au flux en direct de Yahoo
        "rules": cfg.model_dump(include={"timeframe", "sma_slow", "rsi_min", "bb_std", "entry_offset_pct", "stop_loss_pct", "take_profit_pct", "max_hold_days", "signal_ttl_hours"}),
        "in_progress": bool(in_progress),
        "next_close": (recent["time"].iloc[-1] + tf).isoformat() if in_progress else None,
        "day_ago": float(day_ago["close"].iloc[-1]) if not day_ago.empty else None,
        "history_since": past["history_since"],
        "candles": chart,
        "sides": {key: {k: v for k, v in value.items() if k not in ("ind", "side")} for key, value in sides.items()},
        "trades": past["trades"],
        "model": past["model"],
    }


def create_app() -> FastAPI:
    app = FastAPI(title="trdr signaux", docs_url=None, redoc_url=None)

    def known(symbol: str | None) -> str:
        if symbol is None:
            return MARKETS[0]
        if symbol not in MARKETS:
            raise HTTPException(404, "Marché non suivi")
        return symbol

    @app.get("/watch/market")
    def market(symbol: str | None = None) -> dict:
        name = known(symbol)
        view = dips.market_view(name, fetch(dips.YAHOO, "1d", "max", 60), utcnow()) if name == NASDAQ else market_view(name)
        return view | {"markets": MARKETS}

    @app.get("/watch/quote")
    def quote(symbol: str | None = None) -> dict:
        """Dernier cours connu de Yahoo et son heure (mis à jour environ une fois par minute, figé marché fermé)."""
        name = known(symbol)
        last = fetch(dips.YAHOO if name == NASDAQ else WATCHED[name].yahoo, "1m", "1d", 8).iloc[-1]
        return {"price": float(last.close), "time": last.time.isoformat()}

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8010)  # local uniquement : aucune authentification


if __name__ == "__main__":
    main()
