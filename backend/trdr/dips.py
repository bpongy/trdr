"""Achat des replis sur le Nasdaq 100 (ETF QQQ, bougies journalières) : deux règles suivies à blanc.

Achat seul, sans stop ni objectif. Le signal se lit à la clôture, l'ordre s'exécute à l'ouverture suivante.
Règles figées le 28 déc. 2026, retenues parmi 28 386 réglages : les changer annule le suivi.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import numpy as np
import pandas as pd

from .backtest import Trade, stats
from .indicators import rsi, sma

YAHOO = "QQQ"
COST = 0.0002  # aller-retour : écart de cours et commission
RSI_PERIOD, RSI_MAX = 3, 30
SMA_EXIT = 5
CLOSE_LOW, CLOSE_HIGH = 0.2, 0.5  # place de la clôture dans l'amplitude du jour, de 0 (plus bas) à 1 (plus haut)
CHART_CANDLES = 150
LAST_TRADES = 12
RECENT_YEARS = 3
# Début du suivi à blanc : seuls les trades ouverts depuis comptent, les précédents sont un backtest.
TRACKED_SINCE = datetime(2026, 12, 28, 21, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Rule:
    key: str
    title: str
    enter: Callable[[pd.DataFrame], pd.Series]
    leave: Callable[[pd.DataFrame], pd.Series]


RULES = [
    Rule("close_low", "Clôture basse", lambda d: d["place"] < CLOSE_LOW, lambda d: d["place"] > CLOSE_HIGH),
    Rule("rsi", "RSI court", lambda d: d["rsi"] < RSI_MAX, lambda d: d["adj"] > d["sma"]),
]


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Indicateurs calculés sur le cours dividendes réinvestis (`adj`), comme le backtest."""
    place = (df["close"] - df["low"]) / (df["high"] - df["low"]).replace(0, np.nan)
    return df.assign(place=place, rsi=rsi(df["adj"], RSI_PERIOD), sma=sma(df["adj"], SMA_EXIT))


def simulate(df: pd.DataFrame, closed: int, rule: Rule) -> tuple[list[Trade], int | None, str | None, np.ndarray]:
    """Trades clôturés, bougie d'entrée de la position ouverte, ordre pour la prochaine ouverture, rendements quotidiens.

    `closed` : nombre de bougies clôturées. La bougie en cours ne donne pas de signal, mais son ouverture exécute
    celui de la veille.
    """
    enter, leave = rule.enter(df).to_numpy(), rule.leave(df).to_numpy()
    close, raw_open, times = df["adj"].to_numpy(), df["open"].to_numpy(), df["time"]
    opening = raw_open * close / df["close"].to_numpy()
    daily = np.zeros(len(df))
    trades: list[Trade] = []
    entry = None
    for i in range(len(df)):
        # Ordre décidé à la clôture précédente, exécuté à cette ouverture
        if i and entry is None and enter[i - 1]:
            entry = i
            daily[i] = close[i] / opening[i] - 1 - COST / 2
        elif i and entry is not None and leave[i - 1] and not enter[i - 1]:
            daily[i] = opening[i] / close[i - 1] - 1 - COST / 2
            result = opening[i] / opening[entry] - 1 - COST
            trades.append(Trade(times.iloc[entry], float(raw_open[entry]), times.iloc[i], float(raw_open[i]), "signal", float(result)))
            entry = None
        elif entry is not None:
            daily[i] = close[i] / close[i - 1] - 1
    order = None
    if closed == len(df):  # séance terminée : l'ordre attend la prochaine ouverture
        if entry is None and enter[-1]:
            order = "buy"
        elif entry is not None and leave[-1] and not enter[-1]:
            order = "sell"
    return trades, entry, order, daily


def performance(daily: np.ndarray, times: pd.Series, since: pd.Timestamp) -> dict:
    """Rendement annuel et perte maximale depuis `since`, tout le capital étant réinvesti, sans levier."""
    kept = (times >= since).to_numpy()
    equity = np.cumprod(1 + daily[kept])
    years = (times.iloc[-1] - since).days / 365.25
    peak = np.maximum.accumulate(np.maximum(equity, 1))
    return {"annual": float(equity[-1] ** (1 / years) - 1), "max_loss": float((equity / peak - 1).min())}


def market_view(name: str, daily_candles: pd.DataFrame, now: datetime) -> dict:
    """Vue de la page à partir des bougies journalières Yahoo, dont `attrs["session"]` donne la séance (début, fin)."""
    start, end = daily_candles.attrs["session"]
    local = daily_candles["time"].dt.tz_convert("America/New_York").dt.normalize()
    # La bougie du jour porte l'heure du dernier échange : toutes sont ramenées à l'ouverture, 9 h 30 à New York
    df = add_indicators(daily_candles.assign(time=(local + pd.DateOffset(hours=9, minutes=30)).dt.tz_convert("UTC")))
    in_progress = local.iloc[-1].date() == start.tz_convert("America/New_York").date() and now < end
    closed = len(df) - in_progress
    times, last = df["time"], df.iloc[-1]
    windows = {"all": times.iloc[0], "recent": times.iloc[-1] - pd.DateOffset(years=RECENT_YEARS)}

    rules, trades, signals = [], [], np.zeros(len(df), bool)
    for rule in RULES:
        done, entry, order, daily = simulate(df, closed, rule)
        signals |= rule.enter(df).to_numpy()
        tracked = [t for t in done if t.entry_time >= TRACKED_SINCE]
        trades += [
            {
                "side": "buy",
                "rule": rule.title,
                "entry_time": t.entry_time.isoformat(),
                "entry_price": t.entry_price,
                "exit_time": t.exit_time.isoformat(),
                "exit_price": t.exit_price,
                "reason": t.reason,
                "return_pct": t.return_pct,
            }
            for t in done[-LAST_TRADES:]
        ]
        rules.append(
            {
                "key": rule.key,
                "title": rule.title,
                "enter": bool(rule.enter(df).iloc[-1]),
                "leave": bool(rule.leave(df).iloc[-1] and not rule.enter(df).iloc[-1]),
                "position": None if entry is None else {"entry_time": times.iloc[entry].isoformat(), "entry_price": float(df["open"].iloc[entry])},
                "order": order,
                "backtest": stats([t.return_pct for t in done if t.entry_time < TRACKED_SINCE]),
                "tracked": stats([t.return_pct for t in tracked]),
                "performance": {key: performance(daily, times, since) for key, since in windows.items()},
            }
        )

    hold = df["adj"].pct_change().fillna(0).to_numpy()
    return {
        "kind": "dips",
        "symbol": name,
        "yahoo": YAHOO,
        "in_progress": bool(in_progress),
        "next_close": end.isoformat() if in_progress else None,
        "previous_close": float(df["close"].iloc[-2]),
        "history_since": times.iloc[0].isoformat(),
        "tracked_since": TRACKED_SINCE.isoformat(),
        "recent_years": RECENT_YEARS,
        "settings": {"rsi_max": RSI_MAX, "sma": SMA_EXIT, "close_low": CLOSE_LOW, "close_high": CLOSE_HIGH, "cost": COST},
        "now": {"place": None if pd.isna(last.place) else float(last.place), "rsi": float(last.rsi), "sma": float(last.sma), "close": float(last.close)},
        "candles": [
            {
                "time": row.time.isoformat(),
                "close": float(row.close),
                "sma": float(row.sma * row.close / row.adj),  # ramenée au cours affiché
                "band_high": None,
                "band_low": None,
                "rsi": float(row.rsi),
                "buy": bool(signal),
                "sell": False,
            }
            for row, signal in zip(df.tail(CHART_CANDLES).itertuples(), signals[-CHART_CANDLES:])
        ],
        "rules": rules,
        "hold": {key: performance(hold, times, since) for key, since in windows.items()},
        "trades": sorted(trades, key=lambda t: t["entry_time"], reverse=True)[:LAST_TRADES],
    }
