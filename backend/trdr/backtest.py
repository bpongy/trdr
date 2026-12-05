"""Backtest de la stratégie sur un historique de bougies.

    python -m trdr.backtest --days 365                    # historique public Bybit
    python -m trdr.backtest --days 1500 --source binance  # autre plateforme ccxt
    python -m trdr.backtest --csv bougies.csv # colonnes : time,open,high,low,close,volume

Le signal est calculé à la clôture d'une bougie. L'achat est un ordre limite sous
cette clôture, exécuté si le plus bas d'une bougie suivante l'atteint avant
l'expiration du signal. Si le stop-loss et le take-profit sont touchés dans la même
bougie, on retient le stop-loss.
"""

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

from .config import get_settings
from .exchange import candles_frame
from .strategy import StrategyParams, add_indicators, entry_price, is_entry, levels, timeframe_delta


@dataclass(frozen=True)
class Trade:
    entry_time: datetime
    entry_price: float
    exit_time: datetime
    exit_price: float
    reason: str
    return_pct: float  # frais inclus


def run_backtest(
    df: pd.DataFrame,
    p: StrategyParams,
    *,
    tf: timedelta,
    max_hold: timedelta,
    order_ttl: timedelta,
    fee_pct: float = 0.004,
    maker_fee_pct: float = 0.0025,
) -> list[Trade]:
    """Un seul signal actif ou une seule position à la fois, comme le robot.

    Une position encore ouverte à la fin est ignorée.
    """
    ind = add_indicators(df, p).reset_index(drop=True)
    trades: list[Trade] = []
    n = len(ind)
    i = 0
    while i < n - 1:
        sig = ind.iloc[i]
        if not is_entry(sig, p):
            i += 1
            continue

        limit = entry_price(float(sig.close), p)
        deadline = sig.time + tf + order_ttl  # le signal naît à la clôture de sa bougie
        k = i + 1
        while k < n and ind.at[k, "time"] < deadline and ind.at[k, "low"] > limit:
            k += 1
        if k >= n:
            break
        if ind.at[k, "time"] >= deadline:  # ordre expiré sans exécution
            i = k
            continue

        entry = ind.iloc[k]
        buy_price = min(float(entry.open), limit)  # ouverture déjà sous la limite : exécuté à l'ouverture
        stop_loss, take_profit = levels(buy_price, p)
        closed = None
        for j in range(k, n):
            row = ind.iloc[j]
            if row.low <= stop_loss:
                closed = (min(stop_loss, float(row.open)), "stop_loss")
            elif row.high >= take_profit:
                closed = (max(take_profit, float(row.open)), "take_profit")
            elif row.time + tf - entry.time >= max_hold:
                closed = (float(row.close), "time_stop")
            if closed:
                break
        if closed is None:
            break

        exit_price, reason = closed
        net = exit_price * (1 - fee_pct) / (buy_price * (1 + maker_fee_pct)) - 1
        trades.append(Trade(entry.time, buy_price, row.time + tf, exit_price, reason, net))
        i = j + 1
    return trades


def summarize(trades: list[Trade]) -> dict:
    if not trades:
        return {"trades": 0, "win_rate": 0.0, "total_return": 0.0, "avg_return": 0.0, "max_drawdown": 0.0}
    equity, peak, max_drawdown = 1.0, 1.0, 0.0
    for trade in trades:
        equity *= 1 + trade.return_pct
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, 1 - equity / peak)
    returns = [t.return_pct for t in trades]
    return {
        "trades": len(trades),
        "win_rate": sum(r > 0 for r in returns) / len(returns),
        "total_return": equity - 1,
        "avg_return": sum(returns) / len(returns),
        "max_drawdown": max_drawdown,
    }


def fetch_history(symbol: str, timeframe: str, days: int, source: str = "bybit") -> pd.DataFrame:
    """Bougies clôturées du marché réel (données publiques, sans clé).

    Kraken ne fournit que ses 720 dernières bougies : l'historique vient par défaut de Bybit
    (ETH/USDT depuis mi-2021), dont les cours s'écartent de ceux de Kraken de 0,04 % en moyenne.
    """
    import ccxt

    exchange = getattr(ccxt, source)({"enableRateLimit": True})
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    tf = timeframe_delta(timeframe)
    since = int(start.timestamp() * 1000)
    rows: list[list] = []
    while True:
        batch = exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not batch:
            break
        rows += batch
        if batch[-1][0] / 1000 + tf.total_seconds() > now.timestamp():  # bougie en cours atteinte
            break
        since = batch[-1][0] + 1
    df = candles_frame(rows).drop_duplicates("time")
    df = df[(df["time"] >= start) & (df["time"] + tf <= now)]
    if df["time"].iloc[0] > start + tf:
        print(f"{source} ne fournit l'historique qu'à partir du {df['time'].iloc[0]:%Y-%m-%d}.")
    return df.reset_index(drop=True)


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Backtest de la stratégie trdr")
    data = parser.add_mutually_exclusive_group()
    data.add_argument("--csv", help="fichier de bougies (time,open,high,low,close,volume)")
    data.add_argument("--days", type=int, default=365, help="jours d'historique à télécharger")
    parser.add_argument("--source", default="bybit", help="plateforme ccxt d'où vient l'historique (bybit par défaut)")
    parser.add_argument("--fee", type=float, default=settings.fee_pct, help="frais des ventes au marché (0.004 = 0,4 %%), FEE_PCT par défaut")
    parser.add_argument("--maker-fee", type=float, default=settings.maker_fee_pct, help="frais des achats à cours limité, MAKER_FEE_PCT par défaut")
    args = parser.parse_args()

    if args.csv:
        df = pd.read_csv(args.csv)
        df["time"] = pd.to_datetime(df["time"], utc=True)
    else:
        df = fetch_history(settings.symbol, settings.timeframe, args.days, args.source)

    params = StrategyParams.from_settings(settings)
    trades = run_backtest(
        df,
        params,
        tf=timeframe_delta(settings.timeframe),
        max_hold=timedelta(days=settings.max_hold_days),
        order_ttl=timedelta(hours=settings.signal_ttl_hours),
        fee_pct=args.fee,
        maker_fee_pct=args.maker_fee,
    )
    stats = summarize(trades)

    print(f"{settings.symbol} {settings.timeframe} — {len(df)} bougies, du {df['time'].iloc[0]:%Y-%m-%d} au {df['time'].iloc[-1]:%Y-%m-%d}")
    for t in trades:
        print(f"  {t.entry_time:%Y-%m-%d %H:%M} {t.entry_price:>10.2f} -> {t.exit_time:%Y-%m-%d %H:%M} {t.exit_price:>10.2f}  {t.return_pct:+7.2%}  {t.reason}")
    print(
        f"Trades : {stats['trades']} | gagnants : {stats['win_rate']:.0%} | "
        f"rendement cumulé : {stats['total_return']:+.2%} | moyen : {stats['avg_return']:+.2%} | "
        f"perte maximale : {stats['max_drawdown']:.2%}"
    )


if __name__ == "__main__":
    main()
