"""Modèle combiné de l'outil de signaux : une régression sur tous les indicateurs, suivie à blanc.

Au 1er janvier, le modèle est réentraîné sur tout l'historique antérieur, puis figé pour l'année : il
ne voit jamais l'avenir. Il prévoit la variation du cours sur `HOLD` bougies ; au-delà du seuil (les
10 % de prévisions les plus fortes de l'entraînement), une position est prise à l'ouverture suivante
et tenue `HOLD` bougies, sans stop. Réglages figés le 28 déc. 2026 : les changer annule le suivi.
"""

import numpy as np
import pandas as pd

from .backtest import Trade
from .indicators import rsi, sma

HOLD = 21  # bougies de 4 h, soit 3,5 jours de marché
FIRST_YEAR = 2014  # quatre ans d'entraînement au moins
RIDGE = 0.01
SIGNAL_QUANTILE = 0.9


def _wilder(series: pd.Series, period: int = 14) -> pd.Series:
    return series.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, min_periods=period, adjust=False).mean()


def _features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Indicateurs ramenés à des échelles comparables, et ATR (amplitude moyenne d'une bougie)."""
    high, low, close = df["high"], df["low"], df["close"]
    previous = close.shift()
    atr = _wilder(pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1).max(axis=1))
    up, down = high.diff(), -low.diff()
    di_up = 100 * _wilder(up.where((up > down) & (up > 0), 0.0)) / atr
    di_down = 100 * _wilder(down.where((down > up) & (down > 0), 0.0)) / atr
    adx = (_wilder(100 * (di_up - di_down).abs() / (di_up + di_down)) - 25) / 10
    lowest, highest = low.rolling(20).min(), high.rolling(20).max()
    angle = 2 * np.pi * df["time"].dt.hour / 24

    x = {f"r{n}": (close - close.shift(n)) / (atr * np.sqrt(n)) for n in (1, 3, 6, 12, 24, 48, 120)}
    x |= {f"rsi{n}": (rsi(close, n) - 50) / 25 for n in (2, 7, 14, 50)}
    x |= {f"bb{n}": (close - sma(close, n)) / close.rolling(n).std() for n in (20, 50, 200)}
    x |= {
        "macd": (_ema(close, 12) - _ema(close, 26)) / atr,
        "adx": adx,
        "di": (di_up - di_down) / 20,
        "volatility": np.log(atr / sma(atr, 500)),
        "range": (close - lowest) / (highest - lowest) - 0.5,
        "sin": np.sin(angle),
        "cos": np.cos(angle),
    }
    x |= {f"{name}*adx": x[name] * adx for name in ("r1", "r6", "r24", "rsi14", "bb20")}
    x |= {f"{name}*{hour}": x[name] * x[hour] for name in ("r1", "r6", "rsi14") for hour in ("sin", "cos")}
    return pd.DataFrame(x).clip(-5, 5), atr


def scores(df: pd.DataFrame) -> np.ndarray:
    """Prévision de chaque bougie rapportée au seuil : achat au-delà de 1, vente en deçà de -1, nan avant `FIRST_YEAR`."""
    frame, atr = _features(df)
    x = frame.to_numpy()
    target = ((df["close"].shift(-HOLD) - df["close"]) / atr).clip(-6, 6).to_numpy()
    year = df["time"].dt.year.to_numpy()
    complete = np.isfinite(x).all(axis=1)
    out = np.full(len(df), np.nan)
    for current in range(FIRST_YEAR, year[-1] + 1):
        end = int(np.argmax(year == current)) - HOLD  # résultats connus avant le 1er janvier
        train = np.flatnonzero(complete[:end] & np.isfinite(target[:end]))
        mean, std = x[train].mean(axis=0), x[train].std(axis=0)
        z, y = (x[train] - mean) / std, target[train]
        weights = np.linalg.solve(z.T @ z + RIDGE * len(train) * np.eye(z.shape[1]), z.T @ (y - y.mean()))
        rows = (year == current) & complete
        out[rows] = ((x[rows] - mean) / std) @ weights / np.quantile(np.abs(z @ weights), SIGNAL_QUANTILE)
    return out


def run(df: pd.DataFrame, tf: pd.Timedelta, cost_pct: float) -> dict:
    """Trades clôturés [(sens, Trade)], position en cours et dernière prévision, sur des bougies clôturées."""
    score = scores(df)
    trades: list[tuple[str, Trade]] = []
    position = None
    i, n = 0, len(df)
    while i < n:
        if not abs(score[i]) > 1:  # nan compris
            i += 1
            continue
        side = "buy" if score[i] > 0 else "sell"
        entry, last = i + 1, i + HOLD
        if last >= n:
            # Signal sur la dernière bougie : entrée à l'ouverture de la suivante, pas encore connue
            opened = entry < n
            position = {
                "side": side,
                "entry_time": df["time"].iloc[entry].isoformat() if opened else None,
                "entry_price": float(df["open"].iloc[entry]) if opened else None,
                "candles_left": last - n + 1,
            }
            break
        buy, sell = float(df["open"].iloc[entry]), float(df["close"].iloc[last])
        gross = (sell / buy - 1) * (1 if side == "buy" else -1)
        trades.append((side, Trade(df["time"].iloc[entry], buy, df["time"].iloc[last] + tf, sell, "time_stop", gross - cost_pct)))
        i = last
    return {"trades": trades, "position": position, "score": None if np.isnan(score[-1]) else float(score[-1])}
