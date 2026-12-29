import type { Candle, Feed, NewsItem, Quote } from "./types";

const RETRY_MS = 5_000;

async function get(url: string, source: string): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new Error(`${source} est injoignable`);
  }
  if (!response.ok) throw new Error(`${source} ne répond pas (erreur ${response.status})`);
  return response;
}

const getJson = async (url: string, source: string) => (await get(url, source)).json();

/** Flux de cours en direct, reconnecté en cas de coupure. Renvoie la fonction d'arrêt. */
function stream(url: string, hello: string | null, read: (data: string) => Quote | null, onQuote: (quote: Quote) => void): () => void {
  let socket: WebSocket;
  let retry: number | undefined;
  let stopped = false;
  const connect = () => {
    socket = new WebSocket(url);
    socket.onopen = () => hello && socket.send(hello);
    socket.onmessage = (event) => {
      const quote = stopped ? null : read(event.data);
      if (quote) onQuote(quote);
    };
    socket.onclose = () => {
      if (!stopped) retry = window.setTimeout(connect, RETRY_MS);
    };
  };
  connect();
  return () => {
    stopped = true;
    clearTimeout(retry);
    socket.close();
  };
}

// --- Yahoo Finance (API publique non officielle, sans clé) : relayé par Vite, car Yahoo refuse les navigateurs ---

/** Toutes les bougies journalières d'un symbole. */
export async function yahooDaily(symbol: string): Promise<Feed> {
  // range=max ne rend que des bougies mensuelles : tout l'historique se demande par dates
  const now = Math.floor(Date.now() / 1000);
  const data = await getJson(`/yahoo/v8/finance/chart/${symbol}?interval=1d&period1=0&period2=${now}`, "Yahoo Finance");
  const { timestamp, indicators, meta } = data.chart.result[0];
  const [{ open, high, low, close }] = indicators.quote;
  const [{ adjclose }] = indicators.adjclose;
  const candles: Candle[] = timestamp
    .map((time: number, i: number) => ({ time: time * 1000, open: open[i], high: high[i], low: low[i], close: close[i], adjusted: adjclose[i] }))
    .filter((candle: Candle) => candle.close !== null);
  const session = meta.currentTradingPeriod.regular;
  const last = candles[candles.length - 1];
  const dayOf = (seconds: number) => Math.floor((seconds + session.gmtoffset) / 86_400); // jour à l'heure de la place
  const today = dayOf(last.time / 1000) === dayOf(session.start);
  if (today) last.time = session.start * 1000; // la bougie du jour peut porter l'heure du dernier échange
  return { candles, quote: { price: last.close, time: meta.regularMarketTime * 1000 }, closesAt: today ? session.end * 1000 : 0 };
}

/** Derniers titres liés à une recherche (un symbole, par exemple), du plus récent au plus ancien. */
export async function yahooNews(query: string, count: number): Promise<NewsItem[]> {
  const data = await getJson(`/yahoo/v1/finance/search?q=${encodeURIComponent(query)}&newsCount=${count}&quotesCount=0`, "Yahoo Finance");
  const items: { title: string; publisher: string; link: string; providerPublishTime: number }[] = data.news ?? [];
  return items
    .filter((item) => item.link.startsWith("https://")) // le lien vient de l'extérieur : rien d'autre qu'une adresse web
    .map(({ title, publisher, link, providerPublishTime }) => ({ title, publisher, link, time: providerPublishTime * 1000 }))
    .sort((a, b) => b.time - a.time);
}

/** Cours des cinq dernières séances, un par demi-heure, à l'heure d'ouverture de la demi-heure. */
export async function yahooIntraday(symbol: string): Promise<Quote[]> {
  const data = await getJson(`/yahoo/v8/finance/chart/${symbol}?interval=30m&range=5d`, "Yahoo Finance");
  const { timestamp, indicators } = data.chart.result[0];
  const closes: (number | null)[] = indicators.quote[0].close;
  return closes.flatMap((price, i) => (price === null ? [] : [{ price, time: timestamp[i] * 1000 }]));
}

// --- Flux RSS publics : lus directement, quand le site accepte les appels venant d'un navigateur ---

/** Derniers titres d'un flux RSS, du plus récent au plus ancien. */
export async function rssNews(url: string, publisher: string, count: number): Promise<NewsItem[]> {
  const feed = new DOMParser().parseFromString(await (await get(url, publisher)).text(), "text/xml");
  const text = (item: Element, tag: string) => item.querySelector(tag)?.textContent?.trim() ?? "";
  return [...feed.querySelectorAll("item")]
    .map((item) => ({ title: text(item, "title"), publisher, link: text(item, "link"), time: Date.parse(text(item, "pubDate")) }))
    .filter((item) => item.title && item.time && item.link.startsWith("https://")) // même garde que pour Yahoo
    .sort((a, b) => b.time - a.time)
    .slice(0, count);
}

/** Message du flux Yahoo : protobuf en base64, champs 1 (symbole), 2 (prix, float) et 3 (heure en ms, zigzag). */
function decodeYahoo(message: string): Quote | null {
  const bytes = Uint8Array.from(atob(message), (c) => c.charCodeAt(0));
  let at = 2 + bytes[1]; // après le symbole
  if (bytes[0] !== 0x0a || bytes[at] !== 0x15 || bytes[at + 5] !== 0x18) return null;
  const price = new DataView(bytes.buffer).getFloat32(at + 1, true);
  let value = 0;
  let scale = 1;
  at += 6;
  do {
    value += (bytes[at] & 0x7f) * scale; // pas de décalage de bits : l'heure dépasse 32 bits
    scale *= 128;
  } while (bytes[at++] & 0x80);
  return { price, time: value / 2 };
}

export const yahooStream = (symbol: string, onQuote: (quote: Quote) => void) =>
  stream(
    "wss://streamer.finance.yahoo.com/?version=2",
    JSON.stringify({ subscribe: [symbol] }),
    (data) => {
      const { message } = JSON.parse(data);
      return message ? decodeYahoo(message) : null;
    },
    onQuote,
  );

// --- Binance (API publique, sans compte ni clé), lue directement par le navigateur ---

const PAGE = 1000; // bougies par requête, le maximum de Binance

type Kline = [number, string, string, string, string, ...unknown[]];

async function klines(symbol: string, interval: string, start: number): Promise<Candle[]> {
  const rows: Kline[] = await getJson(`https://api.binance.com/api/v3/klines?symbol=${symbol}&interval=${interval}&startTime=${start}&limit=${PAGE}`, "Binance");
  return rows.map(([time, open, high, low, close]) => ({ time, open: +open, high: +high, low: +low, close: +close, adjusted: +close }));
}

/** Lecteur des bougies depuis `since` : tout l'historique au premier appel, puis seulement les dernières. */
export function binanceCandles(symbol: string, interval: string, step: number, since: number): () => Promise<Feed> {
  let history: Candle[] = [];
  return async () => {
    if (history.length) {
      const last = history[history.length - 1].time;
      history = [...history.slice(0, -1), ...(await klines(symbol, interval, last))];
    } else {
      const starts: number[] = [];
      for (let start = since; start < Date.now(); start += PAGE * step) starts.push(start);
      const unique = new Map((await Promise.all(starts.map((start) => klines(symbol, interval, start)))).flat().map((candle) => [candle.time, candle]));
      history = [...unique.values()].sort((a, b) => a.time - b.time);
    }
    const last = history[history.length - 1];
    return { candles: history, quote: { price: last.close, time: Date.now() }, closesAt: last.time + step };
  };
}

export const binanceStream = (symbol: string, onQuote: (quote: Quote) => void) =>
  stream(
    `wss://stream.binance.com:9443/ws/${symbol.toLowerCase()}@miniTicker`,
    null,
    (data) => {
      const { c, E } = JSON.parse(data);
      return { price: +c, time: E };
    },
    onQuote,
  );
