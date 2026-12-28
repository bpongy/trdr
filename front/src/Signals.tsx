import { date, price, remaining, rsi, SIGNAL_STATUS } from "./format";
import type { Signal, Status } from "./types";

interface Props {
  signals: Signal[];
  status: Status;
  manual: boolean;
  busy: boolean;
  onDecide: (id: number, decision: "approve" | "reject") => void;
}

export default function Signals({ signals, status, manual, busy, onDecide }: Props) {
  // Ordre limite et échéance dépendent des réglages du marché du signal (inconnus s'il n'est plus suivi).
  const rules = (signal: Signal) => status.markets.find((m) => m.symbol === signal.symbol);
  const limit = (signal: Signal) => {
    const own = rules(signal);
    return own ? price(signal.price * (1 - own.entry_offset_pct)) : "–";
  };
  const expiresIn = (signal: Signal) => {
    const own = rules(signal);
    return own ? remaining(new Date(signal.created_at).getTime() + own.signal_ttl_hours * 3_600_000) : "–";
  };
  const pending = signals.filter((s) => s.status === "pending");
  const history = signals.filter((s) => s.status !== "pending");

  return (
    <section>
      <h2>Signaux</h2>

      {manual && pending.length === 0 && <p className="muted">Aucun signal à valider.</p>}
      {!manual && signals.length === 0 && <p className="muted">Aucun signal pour l'instant.</p>}
      {pending.map((signal) => (
        <article key={signal.id} className="card signal">
          <h3>
            Signal #{signal.id} {signal.symbol} <span className="muted">bougie du {date(signal.candle_time)}</span>
          </h3>
          <dl>
            <div>
              <dt>Clôture</dt>
              <dd>{price(signal.price)}</dd>
            </div>
            <div>
              <dt>Ordre limite</dt>
              <dd>{limit(signal)}</dd>
            </div>
            <div>
              <dt>Stop-loss</dt>
              <dd>{price(signal.stop_loss)}</dd>
            </div>
            <div>
              <dt>Take-profit</dt>
              <dd>{price(signal.take_profit)}</dd>
            </div>
            <div>
              <dt>RSI</dt>
              <dd>{rsi(signal.rsi)}</dd>
            </div>
            <div>
              <dt>Expire dans</dt>
              <dd>{expiresIn(signal)}</dd>
            </div>
          </dl>
          <div className="actions">
            <button type="button" className="primary" disabled={busy} onClick={() => onDecide(signal.id, "approve")}>
              Valider l'achat
            </button>
            <button type="button" disabled={busy} onClick={() => onDecide(signal.id, "reject")}>
              Ignorer
            </button>
          </div>
        </article>
      ))}

      {history.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Marché</th>
                <th>Date</th>
                <th>Clôture</th>
                <th>Stop-loss</th>
                <th>Take-profit</th>
                <th>RSI</th>
                <th>Statut</th>
              </tr>
            </thead>
            <tbody>
              {history.map((signal) => (
                <tr key={signal.id}>
                  <td>{signal.id}</td>
                  <td>{signal.symbol}</td>
                  <td>{date(signal.created_at)}</td>
                  <td>{price(signal.price)}</td>
                  <td>{price(signal.stop_loss)}</td>
                  <td>{price(signal.take_profit)}</td>
                  <td>{rsi(signal.rsi)}</td>
                  <td>
                    <span className={`badge ${signal.status}`}>{SIGNAL_STATUS[signal.status] ?? signal.status}</span>
                    {signal.status === "approved" && <small> expire dans {expiresIn(signal)}</small>}
                    {signal.note && <small> {signal.note}</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
