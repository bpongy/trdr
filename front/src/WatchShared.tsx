import { date, EXIT_REASON, percent, price, signedPercent } from "./format";
import type { Stats, WatchTrade } from "./types";

export const SIDE_TITLE = { buy: "Achat", sell: "Vente à découvert" };

export function WinRate({ stats }: { stats: Stats }) {
  if (stats.count === 0) return <p className="muted">Aucun trade clôturé pour l'instant.</p>;
  return (
    <div className="meter-row">
      <div className="meter" role="img" aria-label={`${percent(stats.win_rate)} de trades gagnants`}>
        <span style={{ width: `${stats.win_rate * 100}%` }} />
      </div>
      <strong>{percent(stats.win_rate)}</strong>
      <small>
        {stats.count} trades, résultat moyen {signedPercent(stats.avg_return, 2)}
        {stats.count < 30 && " · peu de cas"}
      </small>
    </div>
  );
}

export function TradesTable({ trades }: { trades: WatchTrade[] }) {
  return (
    <section className="history">
      <h2>Derniers signaux exécutés</h2>
      {trades.length === 0 ? (
        <p className="muted">Aucun signal sur la période.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Sens</th>
                <th>Entrée</th>
                <th>Prix</th>
                <th>Sortie</th>
                <th>Prix</th>
                <th>Motif</th>
                <th>Résultat</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((trade) => (
                <tr key={`${trade.rule} ${trade.model} ${trade.side} ${trade.entry_time}`}>
                  <td>
                    {SIDE_TITLE[trade.side]}
                    {trade.model && " (modèle)"}
                    {trade.rule && ` (${trade.rule})`}
                  </td>
                  <td>{date(trade.entry_time)}</td>
                  <td>{price(trade.entry_price)}</td>
                  <td>{date(trade.exit_time)}</td>
                  <td>{price(trade.exit_price)}</td>
                  <td>{EXIT_REASON[trade.reason] ?? trade.reason}</td>
                  <td className={trade.return_pct < 0 ? "loss" : "gain"}>{signedPercent(trade.return_pct, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
