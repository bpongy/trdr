from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from trdr.backtest import Trade, run_backtest, summarize
from trdr.indicators import rsi, sma
from trdr.strategy import StrategyParams, add_indicators, evaluate, is_entry, last_closed_candle_open, timeframe_delta

TF = timedelta(hours=4)
PARAMS = StrategyParams()


def candles(closes: list[float]) -> pd.DataFrame:
    """Bougies dont l'ouverture est la clôture précédente."""
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    opens = [closes[0]] + closes[:-1]
    return pd.DataFrame(
        {
            "time": pd.to_datetime([start + TF * i for i in range(len(closes))], utc=True),
            "open": opens,
            "high": [max(o, c) for o, c in zip(opens, closes)],
            "low": [min(o, c) for o, c in zip(opens, closes)],
            "close": closes,
            "volume": 1.0,
        }
    )


def range_then_breakout() -> tuple[list[float], int]:
    """Lente montée en zigzag au-dessus de la moyenne 200, puis deux bougies de +1,5 %.
    Renvoie les clôtures et l'indice de la bougie de signal (la seconde hausse)."""
    closes = [100 + 0.02 * i + (0.2 if i % 2 else -0.2) for i in range(300)]
    for _ in range(2):
        closes.append(closes[-1] * 1.015)
    return closes, len(closes) - 1


def entries(df: pd.DataFrame) -> list[int]:
    ind = add_indicators(df, PARAMS)
    return [i for i in range(len(ind)) if is_entry(ind.iloc[i], PARAMS)]


def after_signal(path: list[float]) -> tuple[pd.DataFrame, float]:
    """Bougies jusqu'au signal, puis `path`. Renvoie aussi le prix de l'ordre limite."""
    closes, index = range_then_breakout()
    return candles(closes + path), closes[index] * (1 - PARAMS.entry_offset_pct)


def test_sma():
    assert sma(pd.Series([1.0, 2.0, 3.0, 4.0]), 2).tolist()[1:] == [1.5, 2.5, 3.5]


def test_rsi_bounds():
    assert rsi(pd.Series(range(1, 60), dtype=float)).iloc[-1] == 100
    assert rsi(pd.Series(range(60, 1, -1), dtype=float)).iloc[-1] == 0
    assert rsi(pd.Series([5.0] * 60)).iloc[-1] == 50


def test_timeframe_helpers():
    assert timeframe_delta("4h") == timedelta(hours=4)
    assert timeframe_delta("1d") == timedelta(days=1)
    with pytest.raises(ValueError):
        timeframe_delta("1w")
    now = datetime(2026, 1, 10, 12, 30, tzinfo=timezone.utc)
    assert last_closed_candle_open(now, TF) == datetime(2026, 1, 10, 8, 0, tzinfo=timezone.utc)


def test_entry_on_breakout_above_trend():
    closes, index = range_then_breakout()
    assert entries(candles(closes)) == [index]


def test_no_entry_in_flat_or_falling_market():
    assert entries(candles([100 + (0.2 if i % 2 else -0.2) for i in range(400)])) == []
    assert entries(candles([400 - i * 0.5 for i in range(400)])) == []


def test_evaluate_returns_levels_from_limit_price():
    closes, index = range_then_breakout()
    df = candles(closes)
    assert evaluate(df.iloc[:index], PARAMS) is None
    proposal = evaluate(df, PARAMS)
    limit = closes[index] * 0.995
    assert proposal.candle_time == df["time"].iloc[index].to_pydatetime()
    assert proposal.price == closes[index]
    assert proposal.stop_loss == pytest.approx(limit * 0.96)
    assert proposal.take_profit == pytest.approx(limit * 1.30)


def backtest(df):
    return run_backtest(df, PARAMS, tf=TF, max_hold=timedelta(days=7), order_ttl=timedelta(hours=12))


def test_backtest_limit_fill_and_take_profit():
    closes, index = range_then_breakout()
    df, limit = after_signal([closes[index] * 0.99] + [closes[index] * 0.99 * 1.02**k for k in range(1, 20)])
    trade = backtest(df)[0]
    assert trade.entry_time == df["time"].iloc[index + 1]  # la bougie suivante descend sous la limite
    assert trade.entry_price == pytest.approx(limit)
    assert trade.reason == "take_profit"
    assert trade.exit_price == pytest.approx(limit * 1.30)
    assert trade.return_pct == pytest.approx(1.30 * 0.996 / 1.0025 - 1)  # frais : 0,25 % à l'achat, 0,4 % à la vente


def test_backtest_no_fill_when_price_keeps_rising():
    closes, index = range_then_breakout()
    df, _ = after_signal([closes[index] * 1.003**k for k in range(1, 10)])
    assert backtest(df) == []


def test_backtest_stop_loss_and_time_stop():
    closes, index = range_then_breakout()
    dip = closes[index] * 0.99

    df, limit = after_signal([dip * 0.98**k for k in range(10)])
    trade = backtest(df)[0]
    assert trade.reason == "stop_loss"
    assert trade.exit_price == pytest.approx(limit * 0.96)

    df, _ = after_signal([dip] * 60)
    trade = backtest(df)[0]
    assert trade.reason == "time_stop"
    assert trade.exit_time - trade.entry_time == timedelta(days=7)


def test_summarize():
    t0 = datetime(2025, 1, 1, tzinfo=timezone.utc)
    trades = [Trade(t0, 100, t0, 110, "take_profit", 0.10), Trade(t0, 100, t0, 95, "stop_loss", -0.05)]
    stats = summarize(trades)
    assert stats["trades"] == 2
    assert stats["win_rate"] == 0.5
    assert stats["total_return"] == pytest.approx(1.10 * 0.95 - 1)
    assert stats["max_drawdown"] == pytest.approx(0.05)
    assert summarize([])["trades"] == 0
