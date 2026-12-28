"""Backtest de la stratégie sur un historique de bougies.

    python -m trdr.backtest --days 365                    # premier marché de MARKETS, historique public
    python -m trdr.backtest --symbol EUR/USD --days 1500  # autre marché, avec ses propres réglages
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
from .strategy import StrategyParams, add_indicators, entry_price, format_price, is_entry, levels, timeframe_delta

# Les backtests ne comptent qu'à partir de 2021.
HISTORY_START = datetime(2021, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Trade:
    entry_time: datetime
    entry_price: float
    exit_time: datetime
    exit_price: float
    reason: str
    return_pct: float  # frais inclus


@dataclass(frozen=True)
class Pending:
    """Ce qui est encore en cours à la fin de l'historique : ordre limite en attente ou position ouverte."""

    signal_time: datetime  # ouverture de la bougie du signal
    limit: float  # prix de l'ordre limite
    entry_time: datetime | None = None  # None : ordre pas encore exécuté
    entry_price: float | None = None


@dataclass(frozen=True)
class Bars:
    """Colonnes d'un DataFrame de bougies en listes Python : boucles rapides sur des milliers de bougies."""

    time: list[float]  # ouverture, en secondes
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]

    @classmethod
    def of(cls, df: pd.DataFrame) -> "Bars":
        return cls(
            time=[t.timestamp() for t in df["time"]],
            **{col: df[col].astype(float).tolist() for col in ("open", "high", "low", "close")},
        )


def net_return(buy_price: float, exit_price: float, buy_fee: float, sell_fee: float) -> float:
    """Rendement d'un aller-retour, frais inclus."""
    return exit_price * (1 - sell_fee) / (buy_price * (1 + buy_fee)) - 1


def find_exit(bars: Bars, start: int, buy_price: float, opened_at: float, p: StrategyParams, tf: timedelta, max_hold: timedelta):
    """Sortie d'une position achetée à `buy_price` à l'instant `opened_at` (secondes), surveillée
    à partir de la bougie `start` : (index de la bougie, prix de sortie, motif), ou None si
    l'historique s'arrête avant. Stop-loss et take-profit dans la même bougie : stop-loss.
    """
    stop_loss, take_profit = levels(buy_price, p)
    step, hold = tf.total_seconds(), max_hold.total_seconds()
    for j in range(start, len(bars.close)):
        if bars.low[j] <= stop_loss:
            return j, min(stop_loss, bars.open[j]), "stop_loss"
        if bars.high[j] >= take_profit:
            return j, max(take_profit, bars.open[j]), "take_profit"
        if bars.time[j] + step - opened_at >= hold:
            return j, bars.close[j], "time_stop"
    return None


def simulate(
    df: pd.DataFrame,
    p: StrategyParams,
    *,
    tf: timedelta,
    max_hold: timedelta,
    order_ttl: timedelta,
    fee_pct: float = 0.004,
    maker_fee_pct: float = 0.0025,
) -> tuple[list[Trade], Pending | None]:
    """Trades clôturés, puis ce qui reste en cours à la fin de `df` (à l'appelant de juger si l'ordre a expiré).

    Un seul signal actif ou une seule position à la fois, comme le robot.
    """
    ind = add_indicators(df, p).reset_index(drop=True)
    bars = Bars.of(ind)
    entries = [is_entry(row, p) for row in ind.itertuples()]
    validity = (tf + order_ttl).total_seconds()  # le signal naît à la clôture de sa bougie
    trades: list[Trade] = []
    pending = None
    n = len(ind)
    i = 0
    while i < n:
        if not entries[i]:
            i += 1
            continue

        limit = entry_price(bars.close[i], p)
        deadline = bars.time[i] + validity
        k = i + 1
        while k < n and bars.time[k] < deadline and bars.low[k] > limit:
            k += 1
        if k >= n:
            pending = Pending(ind.at[i, "time"], limit)
            break
        if bars.time[k] >= deadline:  # ordre expiré sans exécution
            i = k
            continue

        buy_price = min(bars.open[k], limit)  # ouverture déjà sous la limite : exécuté à l'ouverture
        closed = find_exit(bars, k, buy_price, bars.time[k], p, tf, max_hold)
        if closed is None:
            pending = Pending(ind.at[i, "time"], limit, ind.at[k, "time"], buy_price)
            break

        j, exit_price, reason = closed
        net = net_return(buy_price, exit_price, maker_fee_pct, fee_pct)
        trades.append(Trade(ind.at[k, "time"], buy_price, ind.at[j, "time"] + tf, exit_price, reason, net))
        i = j + 1
    return trades, pending


def run_backtest(df: pd.DataFrame, p: StrategyParams, **options) -> list[Trade]:
    """Trades clôturés de `simulate`. Une position encore ouverte à la fin est ignorée."""
    return simulate(df, p, **options)[0]


def rsi_bucket(value: float) -> int:
    """Tranche de 10 points de RSI : 57,3 -> 50."""
    return int(value // 10 * 10)


def stats(returns: list[float]) -> dict:
    n = len(returns)
    return {
        "count": n,
        "win_rate": sum(r > 0 for r in returns) / n if n else 0.0,
        "avg_return": sum(returns) / n if n else 0.0,
    }


def odds(
    df: pd.DataFrame,
    p: StrategyParams,
    *,
    tf: timedelta,
    max_hold: timedelta,
    order_ttl: timedelta,
    fee_pct: float,
    maker_fee_pct: float,
) -> dict:
    """Fréquences de gain sur l'historique `df`, avec les sorties du robot, frais inclus.

    - strategy : achats sur signal, comme le robot (backtest) ;
    - any_time : achat au cours (ordre au marché) à la clôture de chaque bougie ;
    - buckets : ces mêmes achats regroupés par position du cours face à la moyenne lente et par
      tranche de RSI, pour juger d'un achat dans la situation du moment.
    Les achats au cours se chevauchent : ce sont des fréquences, pas des trades indépendants.
    """
    trades = run_backtest(df, p, tf=tf, max_hold=max_hold, order_ttl=order_ttl, fee_pct=fee_pct, maker_fee_pct=maker_fee_pct)
    ind = add_indicators(df, p).reset_index(drop=True)
    bars = Bars.of(ind)
    step = tf.total_seconds()
    groups: dict[tuple[bool, int], list[float]] = {}
    for i, row in enumerate(ind.itertuples()):
        if pd.isna(row.sma_slow) or pd.isna(row.rsi):
            continue
        closed = find_exit(bars, i + 1, bars.close[i], bars.time[i] + step, p, tf, max_hold)
        if closed is None:
            continue
        key = (bool(row.close > row.sma_slow), rsi_bucket(row.rsi))
        groups.setdefault(key, []).append(net_return(bars.close[i], closed[1], fee_pct, fee_pct))

    return {
        "strategy": stats([t.return_pct for t in trades]),
        "any_time": stats([r for returns in groups.values() for r in returns]),
        "buckets": [{"above_sma": above, "rsi_from": low, **stats(returns)} for (above, low), returns in sorted(groups.items())],
    }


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


def cap_wicks(df: pd.DataFrame, pct: float) -> pd.DataFrame:
    """Borne les mèches à `pct` du corps de la bougie (0 : bougies telles quelles).

    Sur un carnet mince, une transaction isolée loin du cours laisse une mèche que le robot,
    qui vend au prix acheteur et achète au prix vendeur, n'aurait jamais pu saisir ni subir.
    """
    if not pct:
        return df
    body = df[["open", "close"]]
    return df.assign(high=df["high"].clip(upper=body.max(axis=1) * (1 + pct)), low=df["low"].clip(lower=body.min(axis=1) * (1 - pct)))


def fetch_history(symbol: str, timeframe: str, days: int, source: str = "bybit") -> pd.DataFrame:
    """Bougies clôturées du marché réel (données publiques, sans clé).

    Kraken ne fournit que ses 720 dernières bougies : l'historique vient d'une autre plateforme
    (HISTORY_SOURCE). Bybit pour ETH/USDT : depuis mi-2021, à 0,04 % des cours Kraken en moyenne.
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
    parser.add_argument("--symbol", default=next(iter(settings.markets)), help="marché, avec ses réglages de MARKETS (le premier par défaut)")
    parser.add_argument("--source", help="plateforme ccxt d'où vient l'historique, HISTORY_SOURCE du marché par défaut")
    parser.add_argument("--fee", type=float, help="frais des ventes au marché (0.004 = 0,4 %%), FEE_PCT du marché par défaut")
    parser.add_argument("--maker-fee", type=float, help="frais des achats à cours limité, MAKER_FEE_PCT du marché par défaut")
    args = parser.parse_args()
    market = settings.market(args.symbol)

    if args.csv:
        df = pd.read_csv(args.csv)
        df["time"] = pd.to_datetime(df["time"], utc=True)
    else:
        df = fetch_history(args.symbol, market.timeframe, args.days, args.source or market.history_source)
    df = cap_wicks(df, market.wick_cap_pct)

    params = StrategyParams.from_settings(market)
    trades = run_backtest(
        df,
        params,
        tf=timeframe_delta(market.timeframe),
        max_hold=timedelta(days=market.max_hold_days),
        order_ttl=timedelta(hours=market.signal_ttl_hours),
        fee_pct=market.fee_pct if args.fee is None else args.fee,
        maker_fee_pct=market.maker_fee_pct if args.maker_fee is None else args.maker_fee,
    )
    stats = summarize(trades)

    print(f"{args.symbol} {market.timeframe} — {len(df)} bougies, du {df['time'].iloc[0]:%Y-%m-%d} au {df['time'].iloc[-1]:%Y-%m-%d}")
    for t in trades:
        print(
            f"  {t.entry_time:%Y-%m-%d %H:%M} {format_price(t.entry_price):>10} -> {t.exit_time:%Y-%m-%d %H:%M} {format_price(t.exit_price):>10}"
            f"  {t.return_pct:+7.2%}  {t.reason}"
        )
    print(
        f"Trades : {stats['trades']} | gagnants : {stats['win_rate']:.0%} | "
        f"rendement cumulé : {stats['total_return']:+.2%} | moyen : {stats['avg_return']:+.2%} | "
        f"perte maximale : {stats['max_drawdown']:.2%}"
    )


if __name__ == "__main__":
    main()
