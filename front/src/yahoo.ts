import type { WatchQuote } from "./types";

const STREAM_URL = "wss://streamer.finance.yahoo.com/?version=2";
const RETRY_MS = 5_000;

/** Prix et heure d'un message du flux : protobuf en base64, champs 1 (symbole), 2 (prix, float) et 3 (heure en ms, zigzag). */
function decode(message: string): WatchQuote | null {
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
  return { price, time: new Date(value / 2).toISOString() };
}

/** Cours en direct de Yahoo Finance (environ un par seconde), reconnecté en cas de coupure. Renvoie la fonction d'arrêt. */
export function streamQuotes(symbol: string, onQuote: (quote: WatchQuote) => void): () => void {
  let socket: WebSocket;
  let retry: number | undefined;
  let stopped = false;
  const connect = () => {
    socket = new WebSocket(STREAM_URL);
    socket.onopen = () => socket.send(JSON.stringify({ subscribe: [symbol] }));
    socket.onmessage = (event) => {
      const { message } = JSON.parse(event.data);
      const quote = message && !stopped ? decode(message) : null;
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
