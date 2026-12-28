"""Stratégie : acheter les cassures dans une tendance haussière.

- Tendance : clôture au-dessus de la moyenne mobile lente.
- Cassure : clôture au-dessus de la bande de Bollinger haute.
- Force : RSI au-dessus du seuil.
- Achat : ordre limite légèrement sous la clôture du signal.

Les fonctions ne reçoivent que des bougies clôturées.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

from .indicators import bollinger_upper, rsi, sma

_UNITS = {"m": 60, "h": 3600, "d": 86400}


def timeframe_delta(timeframe: str) -> timedelta:
    """'4h' -> 4 heures. Minutes, heures et jours uniquement."""
    try:
        return timedelta(seconds=int(timeframe[:-1]) * _UNITS[timeframe[-1]])
    except (KeyError, ValueError):
        raise ValueError(f"unité de temps non gérée : {timeframe!r} (ex. 15m, 4h, 1d)") from None


def format_price(price: float) -> str:
    """Cours avec 6 chiffres significatifs et 2 décimales au moins : 2950.12, 1.06811, 150.123."""
    decimals = min(max(5 - math.floor(math.log10(price)), 2), 8) if price > 0 else 2
    return f"{price:.{decimals}f}"


def last_closed_candle_open(now: datetime, tf: timedelta) -> datetime:
    """Heure d'ouverture de la dernière bougie clôturée à l'instant `now`."""
    step = int(tf.total_seconds())
    current_open = int(now.timestamp()) // step * step
    return datetime.fromtimestamp(current_open - step, tz=timezone.utc)


@dataclass(frozen=True)
class StrategyParams:
    sma_fast: int = 50  # indicative : enregistrée avec le signal, hors règle d'entrée
    sma_slow: int = 200
    rsi_period: int = 14
    rsi_min: float = 70.0
    bb_period: int = 20
    bb_std: float = 1.0
    entry_offset_pct: float = 0.005
    stop_loss_pct: float = 0.04
    take_profit_pct: float = 0.30

    @classmethod
    def from_settings(cls, settings) -> "StrategyParams":
        return cls(
            sma_fast=settings.sma_fast,
            sma_slow=settings.sma_slow,
            rsi_period=settings.rsi_period,
            rsi_min=settings.rsi_min,
            bb_period=settings.bb_period,
            bb_std=settings.bb_std,
            entry_offset_pct=settings.entry_offset_pct,
            stop_loss_pct=settings.stop_loss_pct,
            take_profit_pct=settings.take_profit_pct,
        )

    @property
    def warmup(self) -> int:
        """Nombre de bougies à charger pour que les indicateurs soient stables."""
        return self.sma_slow + 150


@dataclass(frozen=True)
class Proposal:
    candle_time: datetime
    price: float  # clôture de la bougie du signal ; l'ordre limite est placé à entry_price()
    stop_loss: float
    take_profit: float
    rsi: float
    sma_fast: float
    sma_slow: float


def entry_price(signal_close: float, p: StrategyParams) -> float:
    """Prix de l'ordre limite d'achat."""
    return signal_close * (1 - p.entry_offset_pct)


def levels(price: float, p: StrategyParams) -> tuple[float, float]:
    """(stop-loss, take-profit) pour un prix d'entrée."""
    return price * (1 - p.stop_loss_pct), price * (1 + p.take_profit_pct)


def add_indicators(df: pd.DataFrame, p: StrategyParams) -> pd.DataFrame:
    out = df.copy()
    out["sma_fast"] = sma(out["close"], p.sma_fast)
    out["sma_slow"] = sma(out["close"], p.sma_slow)
    out["rsi"] = rsi(out["close"], p.rsi_period)
    out["bb_upper"] = bollinger_upper(out["close"], p.bb_period, p.bb_std)
    return out


def conditions(row, p: StrategyParams) -> dict[str, bool]:
    """Conditions d'achat à la clôture de la bougie `row` (ligne de add_indicators).

    Un indicateur pas encore calculable (NaN) rend sa condition fausse.
    """
    return {
        "trend": bool(row.close > row.sma_slow),
        "breakout": bool(row.close > row.bb_upper),
        "momentum": bool(row.rsi > p.rsi_min),
    }


def is_entry(row, p: StrategyParams) -> bool:
    """Signal d'achat à la clôture de la bougie `row` (ligne de add_indicators)."""
    return all(conditions(row, p).values())


def candle_state(row, p: StrategyParams) -> dict:
    """Indicateurs et conditions d'achat d'une bougie, pour l'interface (JSON)."""

    def number(value) -> float | None:
        return None if pd.isna(value) else float(value)

    return {
        "time": pd.Timestamp(row.time).isoformat(),
        "close": float(row.close),
        "sma_slow": number(row.sma_slow),
        "bb_upper": number(row.bb_upper),
        "rsi": number(row.rsi),
        **conditions(row, p),
    }


def evaluate(df: pd.DataFrame, p: StrategyParams) -> Proposal | None:
    """Signal d'achat sur la dernière bougie clôturée de `df`, s'il y en a un."""
    if df.empty:
        return None
    cur = add_indicators(df, p).iloc[-1]
    if not is_entry(cur, p):
        return None
    price = float(cur.close)
    stop_loss, take_profit = levels(entry_price(price, p), p)  # niveaux prévus si l'ordre limite est exécuté
    return Proposal(
        candle_time=pd.Timestamp(cur.time).to_pydatetime(),
        price=price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        rsi=float(cur.rsi),
        sma_fast=float(cur.sma_fast),
        sma_slow=float(cur.sma_slow),
    )
