import { date, EXIT_REASON, price, quantity, signedUsdt, usdt } from "./format";
import type { Position } from "./types";

interface Props {
  positions: Position[];
  busy: boolean;
  onClose: (id: number) => void;
}

export default function Positions({ positions, busy, onClose }: Props) {
  const open = positions.filter((p) => p.status === "open");
  const closed = positions.filter((p) => p.status === "closed");
  const total = closed.reduce((sum, p) => sum + (p.pnl ?? 0), 0);

  return (
    <>
      <section>
        <h2>Positions ouvertes</h2>
        {open.length === 0 && <p className="muted">Aucune position ouverte.</p>}
        {open.map((position) => (
          <article key={position.id} className="card">
            <h3>
              Position #{position.id} <span className="muted">ouverte le {date(position.opened_at)}</span>
            </h3>
            <dl>
              <div>
                <dt>Entrée</dt>
                <dd>{price(position.entry_price)}</dd>
              </div>
              <div>
                <dt>Quantité</dt>
                <dd>{quantity(position.quantity)}</dd>
              </div>
              <div>
                <dt>Coût</dt>
                <dd>{usdt(position.cost)}</dd>
              </div>
              <div>
                <dt>Stop-loss</dt>
                <dd>{price(position.stop_loss)}</dd>
              </div>
              <div>
                <dt>Take-profit</dt>
                <dd>{price(position.take_profit)}</dd>
              </div>
            </dl>
            <div className="actions">
              {position.close_requested ? (
                <p className="muted">Clôture demandée, le robot vend à son prochain passage.</p>
              ) : (
                <button type="button" className="danger" disabled={busy} onClick={() => onClose(position.id)}>
                  Clôturer maintenant
                </button>
              )}
            </div>
          </article>
        ))}
      </section>

      <section>
        <h2>
          Positions clôturées
          {closed.length > 0 && <span className={`total ${total < 0 ? "loss" : "gain"}`}>{signedUsdt(total)}</span>}
        </h2>
        {closed.length === 0 ? (
          <p className="muted">Aucune position clôturée.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Ouverte</th>
                  <th>Clôturée</th>
                  <th>Entrée</th>
                  <th>Sortie</th>
                  <th>Motif</th>
                  <th>Résultat</th>
                </tr>
              </thead>
              <tbody>
                {closed.map((position) => (
                  <tr key={position.id}>
                    <td>{position.id}</td>
                    <td>{date(position.opened_at)}</td>
                    <td>{position.closed_at && date(position.closed_at)}</td>
                    <td>{price(position.entry_price)}</td>
                    <td>{position.exit_price !== null && price(position.exit_price)}</td>
                    <td>{position.exit_reason && (EXIT_REASON[position.exit_reason] ?? position.exit_reason)}</td>
                    <td className={(position.pnl ?? 0) < 0 ? "loss" : "gain"}>{position.pnl !== null && signedUsdt(position.pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
