import { date, percent, price, remaining, rsi, signedPercent, time } from "./format";
import type { CandleState, Market as MarketData, MarketRules, Signal, Stats } from "./types";

const STALE_MS = 5 * 60_000; // le robot publie à chaque passage (60 s)

type Condition = "trend" | "breakout" | "momentum";

interface Props {
  market: MarketData;
  rules: MarketRules;
  /** Signaux et nombre de positions ouvertes du compte affiché, sur ce marché. */
  signals: Signal[];
  openPositions: number;
}

/** Valeur face au seuil, avec l'écart en pourcentage. */
function versus(value: number, threshold: number | null): string {
  return threshold === null ? price(value) : `${price(value)} / ${price(threshold)} (${signedPercent(value / threshold - 1)})`;
}

function joined(items: string[]): string {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} et ${items[items.length - 1]}`;
}

export default function Market({ market, rules, signals, openPositions }: Props) {
  const { live, odds } = market;

  const conditions: { key: Condition; label: string; missing: string; detail: (c: CandleState) => string }[] = [
    {
      key: "trend",
      label: `Tendance : cours au-dessus de la SMA ${rules.sma_slow}`,
      missing: `un cours au-dessus de la SMA ${rules.sma_slow}`,
      detail: (c) => versus(c.close, c.sma_slow),
    },
    {
      key: "breakout",
      label: "Cassure : cours au-dessus de la bande de Bollinger haute",
      missing: "une cassure de la bande haute",
      detail: (c) => versus(c.close, c.bb_upper),
    },
    {
      key: "momentum",
      label: `Élan : RSI au-dessus de ${rules.rsi_min}`,
      missing: `un RSI au-dessus de ${rules.rsi_min}`,
      detail: (c) => (c.rsi === null ? "–" : `${rsi(c.rsi)} / ${rules.rsi_min}`),
    },
  ];
  const missing = (c: CandleState) => conditions.filter((x) => !c[x.key]).map((x) => x.missing);

  function whyNoBuy(closed: CandleState): string {
    const active = signals.find((s) => s.status === "pending" || s.status === "approved" || s.status === "executing");
    if (openPositions >= rules.max_open_positions) {
      return "Une position est déjà ouverte sur ce marché : le robot n'en ouvre pas d'autre avant de l'avoir clôturée.";
    }
    if (active?.status === "pending") return `Le signal #${active.id} attend ta validation.`;
    if (active) {
      return `Signal #${active.id} : ordre limite à ${price(active.price * (1 - rules.entry_offset_pct))}, en attente que le cours l'atteigne.`;
    }
    const lacking = missing(closed);
    return lacking.length === 0
      ? "Toutes les conditions étaient réunies : voir le signal ci-dessous."
      : `Pas de signal : il manquait ${joined(lacking)}.`;
  }

  if (!live) {
    return (
      <section>
        <h2>Marché</h2>
        <p className="muted">En attente du premier passage du robot.</p>
      </section>
    );
  }

  const stale = Date.now() - new Date(live.updated_at).getTime() > STALE_MS;
  const liveMissing = missing(live.live);
  const exits =
    `stop-loss ${signedPercent(-rules.stop_loss_pct)}, take-profit ${signedPercent(rules.take_profit_pct)}, ` +
    `${rules.max_hold_days} jours max`;

  const oddsRow = (label: string, detail: string | null, stats: Stats | null) => (
    <tr>
      <td>
        {label}
        {detail && <small>{detail}</small>}
      </td>
      {stats && stats.count > 0 ? (
        <>
          <td>{percent(stats.win_rate)}</td>
          <td className={stats.avg_return < 0 ? "loss" : "gain"}>{signedPercent(stats.avg_return)}</td>
          <td>
            {stats.count}
            {stats.count < 30 && <small>peu de cas</small>}
          </td>
        </>
      ) : (
        <td colSpan={3} className="muted">pas de cas comparable</td>
      )}
    </tr>
  );

  return (
    <>
      <section>
        <h2>
          Marché <span className="muted">mis à jour à {time(live.updated_at)}</span>
        </h2>
        {stale && <p className="warning">Le robot n'a rien publié depuis {date(live.updated_at)} : vérifier qu'il tourne.</p>}
        <article className="card market">
          <p className="price-now">
            {price(live.price)}
            {live.change_24h !== null && (
              <span className={live.change_24h < 0 ? "loss" : "gain"}> {signedPercent(live.change_24h)} sur 24 h</span>
            )}
          </p>
          <p>
            <strong>Analyse de {time(live.last_close)}</strong> : {whyNoBuy(live.closed)}
          </p>
          <p>
            <strong>Si la bougie en cours clôturait maintenant</strong> :{" "}
            {liveMissing.length === 0 ? "signal d'achat." : `toujours pas de signal, il manquerait ${joined(liveMissing)}.`}
          </p>
          <p className="muted">
            Prochaine analyse à {time(live.next_close)} (dans {remaining(new Date(live.next_close).getTime())}).
          </p>
        </article>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Condition d'achat</th>
                <th>Clôture de {time(live.last_close)}</th>
                <th>En ce moment</th>
              </tr>
            </thead>
            <tbody>
              {conditions.map((c) => (
                <tr key={c.key}>
                  <td>{c.label}</td>
                  {[live.closed, live.live].map((candle, i) => (
                    <td key={i} className={candle[c.key] ? "gain" : "loss"}>
                      {candle[c.key] ? "✓" : "✗"} {c.detail(candle)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2>Probabilité de gain</h2>
        {odds ? (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Achat</th>
                    <th>Gagnants</th>
                    <th>Résultat moyen</th>
                    <th>Cas</th>
                  </tr>
                </thead>
                <tbody>
                  {oddsRow(
                    "Maintenant, au cours",
                    odds.now &&
                      `situation comparable : cours ${odds.now.above_sma ? "au-dessus" : "en dessous"} de la SMA ${rules.sma_slow}, ` +
                        `RSI entre ${odds.now.rsi_from} et ${odds.now.rsi_from + 10}`,
                    odds.now,
                  )}
                  {oddsRow("À n'importe quel moment, au cours", null, odds.any_time)}
                  {oddsRow("Sur signal du robot", "ordre limite, comme le robot", odds.strategy)}
                </tbody>
              </table>
            </div>
            <p className="muted note">
              Sorties du robot ({exits}), frais inclus. Fréquences observées sur {rules.symbol} {rules.timeframe} du{" "}
              {new Date(odds.since).toLocaleDateString("fr-FR")} au {new Date(odds.until).toLocaleDateString("fr-FR")} :
              une indication, pas une prédiction.
            </p>
          </>
        ) : (
          <p className="muted">Calcul en cours (une fois par jour, au démarrage du robot puis toutes les 24 h).</p>
        )}
      </section>
    </>
  );
}
