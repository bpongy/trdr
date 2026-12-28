"""Accès au marché : cours réels Kraken, ordres simulés (compte test) ou réels (compte réel)."""

from dataclasses import dataclass
from typing import Protocol

import pandas as pd

from .config import Settings

CANDLE_COLUMNS = ["time", "open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class Fill:
    """Résultat d'un ordre exécuté, frais déduits."""

    quantity: float  # quantité d'actif réellement reçue (achat) ou vendue (vente)
    price: float  # prix moyen d'exécution
    cost: float  # montant payé (achat) ou encaissé net (vente), en devise de cotation


class Exchange(Protocol):
    def fetch_candles(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame: ...

    def fetch_price(self, symbol: str) -> float:
        """Prix auquel une vente au marché s'exécuterait maintenant."""
        ...

    def limit_buy(self, symbol: str, quote_amount: float, limit_price: float) -> Fill | None:
        """Achat à `limit_price` au plus si le cours l'atteint maintenant, sinon None."""
        ...

    def market_sell(self, symbol: str, quantity: float) -> Fill: ...


def candles_frame(raw: list[list]) -> pd.DataFrame:
    """Bougies ccxt -> DataFrame. `time` est l'heure d'ouverture, en UTC."""
    df = pd.DataFrame(raw, columns=CANDLE_COLUMNS)
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    return df


class KrakenMarket:
    """Cours Kraken (API publique). Les ordres sont laissés aux sous-classes."""

    # Nombre maximal de bougies renvoyées par Kraken, les plus récentes seulement.
    MAX_CANDLES = 720

    def __init__(self, api_key: str = "", api_secret: str = ""):
        import ccxt

        self._client = ccxt.kraken({"apiKey": api_key, "secret": api_secret, "enableRateLimit": True})

    def fetch_candles(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
        return candles_frame(self._client.fetch_ohlcv(symbol, timeframe, limit=min(limit, self.MAX_CANDLES)))

    def fetch_price(self, symbol: str) -> float:
        # Meilleur prix acheteur, pas le dernier prix échangé : sur un carnet mince (EUR/USD), une
        # transaction isolée loin du cours déclencherait un stop-loss ou un take-profit à tort.
        return float(self._client.fetch_ticker(symbol)["bid"])


class KrakenPaper(KrakenMarket):
    """Compte test : ordres simulés au meilleur prix du carnet, sans clé API.

    Kraken n'a pas de compte virtuel spot : aucun ordre ne part chez Kraken, le robot ne
    connaît que le résultat simulé enregistré en base.
    """

    def __init__(self, settings: Settings):
        super().__init__()
        self._settings = settings  # frais de chaque marché

    def limit_buy(self, symbol: str, quote_amount: float, limit_price: float) -> Fill | None:
        # L'ordre attend dans le carnet : il est exécuté à son prix dès que le prix vendeur
        # le rejoint. Les frais (ordre limite) sont prélevés sur le montant.
        if float(self._client.fetch_ticker(symbol)["ask"]) > limit_price:
            return None
        fee = self._settings.market(symbol).maker_fee_pct
        return Fill(quantity=quote_amount * (1 - fee) / limit_price, price=limit_price, cost=quote_amount)

    def market_sell(self, symbol: str, quantity: float) -> Fill:
        price = self.fetch_price(symbol)
        return Fill(quantity=quantity, price=price, cost=quantity * price * (1 - self._settings.market(symbol).fee_pct))


class KrakenLive(KrakenMarket):
    """Compte réel : vrais ordres Kraken.

    L'achat est un ordre limite « immediate or cancel » renvoyé à chaque passage du robot :
    il n'est exécuté (au prix limite au plus) que si le carnet le permet à cet instant, sinon
    Kraken l'annule aussitôt et rien ne reste en attente côté Kraken. Les frais Kraken sont
    prélevés en devise de cotation.
    """

    def __init__(self, api_key: str, api_secret: str):
        if not (api_key and api_secret):
            raise ValueError("clés API Kraken manquantes")
        super().__init__(api_key, api_secret)

    def _fill(self, order_id: str, symbol: str) -> dict:
        order = self._client.fetch_order(order_id, symbol)
        if order["status"] == "open":
            raise RuntimeError(f"ordre {order_id} encore ouvert chez Kraken")
        return order

    def limit_buy(self, symbol: str, quote_amount: float, limit_price: float) -> Fill | None:
        amount = float(self._client.amount_to_precision(symbol, quote_amount / limit_price))
        price = float(self._client.price_to_precision(symbol, limit_price))
        order = self._client.create_order(symbol, "limit", "buy", amount, price, {"timeInForce": "IOC"})
        order = self._fill(order["id"], symbol)
        if not order["filled"]:
            return None
        fee = (order.get("fee") or {}).get("cost") or 0.0
        return Fill(quantity=float(order["filled"]), price=float(order["average"]), cost=float(order["cost"]) + fee)

    def market_sell(self, symbol: str, quantity: float) -> Fill:
        amount = float(self._client.amount_to_precision(symbol, quantity))
        order = self._client.create_order(symbol, "market", "sell", amount)
        order = self._fill(order["id"], symbol)
        fee = (order.get("fee") or {}).get("cost") or 0.0
        return Fill(quantity=float(order["filled"]), price=float(order["average"]), cost=float(order["cost"]) - fee)
