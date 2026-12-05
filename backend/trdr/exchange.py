"""Accès au marché : cours réels Kraken, ordres simulés."""

from dataclasses import dataclass
from typing import Protocol

import pandas as pd

CANDLE_COLUMNS = ["time", "open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class Fill:
    """Résultat d'un ordre au marché, frais déduits."""

    quantity: float  # quantité d'actif réellement reçue (achat) ou vendue (vente)
    price: float  # prix moyen d'exécution
    cost: float  # montant payé (achat) ou encaissé net (vente), en devise de cotation


class Exchange(Protocol):
    def fetch_candles(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame: ...

    def fetch_price(self, symbol: str) -> float: ...

    def limit_buy(self, symbol: str, quote_amount: float, limit_price: float) -> Fill | None:
        """Achat à `limit_price` si le cours l'atteint maintenant, sinon None."""
        ...

    def market_sell(self, symbol: str, quantity: float) -> Fill: ...


def candles_frame(raw: list[list]) -> pd.DataFrame:
    """Bougies ccxt -> DataFrame. `time` est l'heure d'ouverture, en UTC."""
    df = pd.DataFrame(raw, columns=CANDLE_COLUMNS)
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    return df


class KrakenPaper:
    """Cours réels de Kraken (API publique, sans clé) et ordres simulés au meilleur prix du carnet.

    Kraken n'a pas de compte virtuel spot : aucun ordre ne part chez Kraken, le robot ne
    connaît que le résultat simulé enregistré en base.
    """

    # Nombre maximal de bougies renvoyées par Kraken, les plus récentes seulement.
    MAX_CANDLES = 720

    def __init__(self, fee_pct: float, maker_fee_pct: float):
        import ccxt

        self._client = ccxt.kraken({"enableRateLimit": True})
        self.fee_pct = fee_pct  # ordres au marché
        self.maker_fee_pct = maker_fee_pct  # ordres limites qui attendent dans le carnet

    def fetch_candles(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
        return candles_frame(self._client.fetch_ohlcv(symbol, timeframe, limit=min(limit, self.MAX_CANDLES)))

    def fetch_price(self, symbol: str) -> float:
        return float(self._client.fetch_ticker(symbol)["last"])

    def limit_buy(self, symbol: str, quote_amount: float, limit_price: float) -> Fill | None:
        # L'ordre attend dans le carnet : il est exécuté à son prix dès que le prix vendeur
        # le rejoint. Les frais sont prélevés sur le montant.
        if float(self._client.fetch_ticker(symbol)["ask"]) > limit_price:
            return None
        return Fill(quantity=quote_amount * (1 - self.maker_fee_pct) / limit_price, price=limit_price, cost=quote_amount)

    def market_sell(self, symbol: str, quantity: float) -> Fill:
        price = float(self._client.fetch_ticker(symbol)["bid"])
        return Fill(quantity=quantity, price=price, cost=quantity * price * (1 - self.fee_pct))
