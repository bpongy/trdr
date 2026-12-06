import { date, price, remaining, rsi, SIGNAL_STATUS } from "./format";
import type { Signal, Status } from "./types";

interface Props {
  signals: Signal[];
  status: Status;
  busy: boolean;
  onDecide: (id: number, decision: "approve" | "reject") => void;
}

export default function Signals({ signals, status, busy, onDecide }: Props) {
  const expiresAt = (signal: Signal) => new Date(signal.created_at).getTime() + status.signal_ttl_hours * 3_600_000;
  const pending = signals.filter((s) => s.status === "pending");
  const history = signals.filter((s) => s.status !== "pending");

  return (
    <section>
      <h2>Signaux</h2>

      {pending.length === 0 && <p className="muted">Aucun signal à valider.</p>}
      {pending.map((signal) => (
        <article key={signal.id} className="card signal">
          <h3>
            Signal #{signal.id} <span className="muted">bougie du {date(signal.candle_time)}</span>
          </h3>
          <dl>
            <div>
              <dt>Clôture</dt>
              <dd>{price(signal.price)}</dd>
            </div>
            <div>
              <dt>Ordre limite</dt>
              <dd>{price(signal.price * (1 - status.entry_offset_pct))}</dd>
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
              <dd>{remaining(expiresAt(signal))}</dd>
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
                  <td>{date(signal.created_at)}</td>
                  <td>{price(signal.price)}</td>
                  <td>{price(signal.stop_loss)}</td>
                  <td>{price(signal.take_profit)}</td>
                  <td>{rsi(signal.rsi)}</td>
                  <td>
                    <span className={`badge ${signal.status}`}>{SIGNAL_STATUS[signal.status] ?? signal.status}</span>
                    {signal.status === "approved" && <small> expire dans {remaining(expiresAt(signal))}</small>}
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
