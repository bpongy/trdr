import { useEffect, useState } from "react";

import { api, errorMessage } from "./api";
import Chart, { type Level } from "./Chart";
import { date, EXIT_REASON, percent, price, rsi, signedPercent, time } from "./format";
import type { Stats, WatchChecks, WatchMarket, WatchModel, WatchQuote, WatchRules, WatchSide } from "./types";
import { streamQuotes } from "./yahoo";

const MARKET_MS = 60_000; // bougies, conditions et simulation
const QUOTE_MS = 30_000; // cours de secours (un par minute chez Yahoo), quand le flux en direct se tait
const STALE_MS = 5 * 60_000; // au-delà, le cours est figé : marché fermé (week-end) ou Yahoo muet

type SideKey = "buy" | "sell";

/** Le cours le plus récent des deux : celui de secours ne remplace pas un cours en direct plus frais. */
const newest = (next: WatchQuote) => (previous: WatchQuote | null) =>
  previous && new Date(previous.time) > new Date(next.time) ? previous : next;

const SIDES: Record<SideKey, { title: string; trend: string; breakout: string; momentum: string }> = {
  buy: { title: "Achat", trend: "cours au-dessus de la SMA", breakout: "cours au-dessus de la bande haute", momentum: "RSI au-dessus de" },
  sell: { title: "Vente à découvert", trend: "cours sous la SMA", breakout: "cours sous la bande basse", momentum: "RSI sous" },
};

/** Seuil de prix et écart du cours à ce seuil. */
const versus = (name: string, value: number, threshold: number | null) =>
  threshold === null ? "–" : `${name} à ${price(threshold)}, cours à ${signedPercent(value / threshold - 1, 2)}`;

function conditions(key: SideKey, rules: WatchRules) {
  const side = SIDES[key];
  return [
    { key: "trend", label: `Tendance : ${side.trend} ${rules.sma_slow}`, detail: (c: WatchChecks) => versus("SMA", c.close, c.sma) },
    { key: "breakout", label: `Cassure : ${side.breakout}`, detail: (c: WatchChecks) => versus("bande", c.close, c.band) },
    { key: "momentum", label: `Élan : ${side.momentum} ${rules.rsi_min}`, detail: (c: WatchChecks) => (c.rsi === null ? "–" : `RSI à ${rsi(c.rsi)}`) },
  ] as const;
}

function WinRate({ stats }: { stats: Stats }) {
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

function ModelCard({ model, current }: { model: WatchModel; current: number }) {
  const { position, score } = model;
  const latent = position?.entry_price ? (current / position.entry_price - 1) * (position.side === "sell" ? -1 : 1) : null;
  const early = position?.entry_time && new Date(position.entry_time) < new Date(model.tracked_since);
  return (
    <article className="card side">
      <h3>
        Modèle combiné <span className={`badge${position ? " approved" : ""}`}>{position ? `${SIDES[position.side].title.toLowerCase()} à blanc` : "pas de signal"}</span>
      </h3>
      {position ? (
        <p>
          {position.entry_price
            ? `Position prise à ${price(position.entry_price)} le ${date(position.entry_time!)}, tenue encore ${position.candles_left} bougies.`
            : "Signal à la dernière clôture : entrée à l'ouverture de la bougie suivante."}
          {latent !== null && (
            <>
              {" "}
              Résultat latent <strong className={latent < 0 ? "loss" : "gain"}>{signedPercent(latent, 2)}</strong>.
            </>
          )}
          {early && " Ouverte avant le début du suivi, elle n'y comptera pas."}
        </p>
      ) : (
        <p>Tous les indicateurs réunis en une prévision, à chaque clôture de bougie.</p>
      )}

      {score !== null && (
        <div className="track-wrap">
          <div className="track" role="img" aria-label={`Prévision à ${Math.round(score * 100)} % du seuil, vente si négatif, achat si positif`}>
            {[25, 75].map((at) => (
              <span key={at} className="track-tick" style={{ left: `${at}%` }} />
            ))}
            <span className="track-dot" style={{ left: `${50 + Math.min(Math.max(score, -2), 2) * 25}%` }} />
          </div>
          <p className="track-labels">
            <span>Vente</span>
            <span>Prévision : {percent(score)} du seuil</span>
            <span>Achat</span>
          </p>
        </div>
      )}

      <h4>Suivi à blanc depuis le {new Date(model.tracked_since).toLocaleDateString("fr-FR")}</h4>
      <WinRate stats={model.tracked} />
      <h4>Backtest depuis {model.backtest_since}</h4>
      <WinRate stats={model.backtest} />
    </article>
  );
}

interface SideProps {
  name: SideKey;
  side: WatchSide;
  rules: WatchRules;
  current: number; // cours du moment
  nextClose: string | null;
  since: number; // première année de l'historique
}

function SideCard({ name, side, rules, current, nextClose, since }: SideProps) {
  const sell = name === "sell";
  const { pending, stats } = side;
  const now = side.live ?? side.closed; // marché fermé : la dernière clôture fait foi
  const rows = conditions(name, { ...rules, rsi_min: now.rsi_limit });
  const met = rows.filter((row) => now[row.key]).length;
  /** Gain d'une position prise à `entry` si elle sortait à `exit`. */
  const result = (entry: number, exit: number) => (sell ? entry / exit : exit / entry) - 1;

  let badge = "pas de signal";
  let intent = side.live
    ? `${met} condition${met > 1 ? "s" : ""} sur 3 ${met > 1 ? "réunies" : "réunie"} sur la bougie en cours` +
      (met === 3 ? ` : signal si elle clôture ainsi${nextClose ? ` à ${time(nextClose)}` : ""}.` : ".")
    : `Marché fermé : ${met} condition${met > 1 ? "s" : ""} sur 3 à la dernière clôture.`;
  if (pending?.entry_price) {
    badge = "position simulée";
    intent =
      `${sell ? "Vendu" : "Acheté"} à ${price(pending.entry_price)} le ${date(pending.entry_time!)}. Sortie si le cours touche ` +
      `${price(pending.stop_loss)} (stop) ou ${price(pending.take_profit)} (objectif), au plus tard le ${date(pending.until)}.`;
  } else if (pending) {
    badge = "ordre en attente";
    intent =
      `Signal à la clôture de la bougie du ${date(pending.signal_time)} : ${sell ? "vente" : "achat"} à ${price(pending.limit)} si le cours y revient ` +
      `(${signedPercent(pending.limit / current - 1, 2)} d'ici), jusqu'au ${date(pending.until)}.`;
  } else if (side.live && met === 3) {
    badge = "signal en formation";
  }

  // Position ouverte : place du cours entre le stop (à gauche) et l'objectif (à droite).
  const along = (value: number) => (pending ? Math.min(Math.max((value - pending.stop_loss) / (pending.take_profit - pending.stop_loss), 0), 1) * 100 : 0);
  const latent = pending?.entry_price ? result(pending.entry_price, current) : null;

  return (
    <article className="card side">
      <h3>
        {SIDES[name].title} <span className={`badge${pending ? " approved" : ""}`}>{badge}</span>
      </h3>
      <p>{intent}</p>

      {pending?.entry_price && latent !== null && (
        <div className="track-wrap">
          <div className="track" role="img" aria-label={`Cours à ${Math.round(along(current))} % du chemin entre le stop et l'objectif`}>
            <span
              className={`track-fill ${latent < 0 ? "loss" : "gain"}`}
              style={{ left: `${Math.min(along(pending.entry_price), along(current))}%`, width: `${Math.abs(along(current) - along(pending.entry_price))}%` }}
            />
            <span className="track-tick" style={{ left: `${along(pending.entry_price)}%` }} />
            <span className="track-dot" style={{ left: `${along(current)}%` }} />
          </div>
          <p className="track-labels">
            <span>Stop {price(pending.stop_loss)}</span>
            <span>
              Résultat latent <strong className={latent < 0 ? "loss" : "gain"}>{signedPercent(latent, 2)}</strong>
            </span>
            <span>Objectif {price(pending.take_profit)}</span>
          </p>
        </div>
      )}

      <ul className="checks">
        {rows.map((row) => (
          <li key={row.key}>
            <span className={now[row.key] ? "gain" : "loss"}>{now[row.key] ? "✓" : "✗"}</span>
            <span>
              {row.label}
              <small>{row.detail(now)}</small>
            </span>
          </li>
        ))}
      </ul>

      <h4>Taux de réussite depuis {since}</h4>
      <WinRate stats={stats} />
    </article>
  );
}

export default function Watch() {
  const [symbol, setSymbol] = useState<string | null>(null);
  const [view, setView] = useState<WatchMarket | null>(null);
  const [quote, setQuote] = useState<WatchQuote | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const query = symbol ? `?symbol=${encodeURIComponent(symbol)}` : "";
    let stopped = false;
    function load<T>(path: string, set: (value: T) => void) {
      if (document.hidden) return; // onglet en arrière-plan : on n'interroge pas Yahoo pour rien
      api<T>(path + query)
        .then((value) => {
          if (stopped) return;
          set(value);
          setError(null);
        })
        .catch((err) => !stopped && setError(errorMessage(err)));
    }
    const loadQuote = () => load<WatchQuote>("/watch/quote", (value) => setQuote(newest(value)));
    const refresh = () => {
      load<WatchMarket>("/watch/market", setView);
      loadQuote();
    };
    refresh();
    const timers = [setInterval(() => load<WatchMarket>("/watch/market", setView), MARKET_MS), setInterval(loadQuote, QUOTE_MS)];
    document.addEventListener("visibilitychange", refresh);
    return () => {
      stopped = true;
      timers.forEach(clearInterval);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [symbol]);

  const yahoo = view?.yahoo;
  useEffect(() => (yahoo ? streamQuotes(yahoo, (value) => setQuote(newest(value))) : undefined), [yahoo]);

  if (!view) {
    return (
      <main className="watch">
        <p className={error ? "error" : "muted"}>{error ? `${error}. L'outil de signaux tourne-t-il (python -m trdr.watch) ?` : "Chargement…"}</p>
      </main>
    );
  }

  const { rules, sides } = view;
  const last = view.candles[view.candles.length - 1];
  const current = quote?.price ?? last.close;
  const stale = quote !== null && Date.now() - new Date(quote.time).getTime() > STALE_MS;
  const change = view.day_ago ? current / view.day_ago - 1 : null;
  // La bougie en cours suit le cours du moment.
  const candles = view.in_progress ? [...view.candles.slice(0, -1), { ...last, close: current }] : view.candles;

  const levels: Level[] = (["buy", "sell"] as SideKey[]).flatMap((key) => {
    const pending = sides[key].pending;
    const prefix = SIDES[key].title;
    if (!pending) return [];
    if (!pending.entry_price) return [{ label: `${prefix} : ordre`, value: pending.limit }];
    return [
      { label: `${prefix} : entrée`, value: pending.entry_price },
      { label: `${prefix} : stop`, value: pending.stop_loss },
      { label: `${prefix} : objectif`, value: pending.take_profit },
    ];
  });

  return (
    <main className="watch">
      <header>
        <h1>
          trdr signaux <span className="muted">{view.symbol} · {rules.timeframe}</span>
        </h1>
        {view.markets.length > 1 && (
          <nav className="segmented" aria-label="Marché">
            {view.markets.map((name) => (
              <button key={name} type="button" aria-pressed={name === view.symbol} onClick={() => { setQuote(null); setSymbol(name); }}>
                {name}
              </button>
            ))}
          </nav>
        )}
      </header>

      {error && <p className="error" role="alert">{error}</p>}

      <section className="card hero">
        <p className="hero-price">
          <span key={current}>{price(current)}</span>
        </p>
        <p>
          {change !== null && <strong className={change < 0 ? "loss" : "gain"}>{signedPercent(change, 2)} sur 24 h</strong>}
          <span className="muted">
            {quote && (stale ? ` · cours figé depuis le ${date(quote.time)} (marché fermé ?)` : ` · cours de ${new Date(quote.time).toLocaleTimeString("fr-FR")}`)}
            {view.next_close && ` · prochaine clôture de bougie à ${time(view.next_close)}`}
          </span>
        </p>
      </section>

      <div className="board">
        <section className="card">
          <Chart symbol={view.symbol} candles={candles} inProgress={view.in_progress} rules={rules} levels={levels} />
        </section>

        <section className="sides">
          {(["buy", "sell"] as SideKey[]).map((key) => (
            <SideCard key={key} name={key} side={sides[key]} rules={rules} current={current} nextClose={view.next_close} since={new Date(view.history_since).getUTCFullYear()} />
          ))}
          <ModelCard model={view.model} current={current} />
        </section>

        <section className="history">
          <h2>Derniers signaux exécutés</h2>
          {view.trades.length === 0 ? (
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
                  {view.trades.map((trade) => (
                    <tr key={`${trade.model} ${trade.side} ${trade.entry_time}`}>
                      <td>
                        {SIDES[trade.side].title}
                        {trade.model && " (modèle)"}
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

      </div>

      <p className="muted note">
        Stratégie du robot simulée dans les deux sens depuis {new Date(view.history_since).getUTCFullYear()} (cours Dukascopy, puis Yahoo Finance). Signal à la
        clôture d'une bougie de {rules.timeframe} ; ordre à {signedPercent(rules.entry_offset_pct, 1).replace("+", "")} du cours de clôture, valable{" "}
        {rules.signal_ttl_hours} h ; sortie au stop ({signedPercent(-rules.stop_loss_pct, 1)}), à l'objectif ({signedPercent(rules.take_profit_pct, 1)}) ou après{" "}
        {rules.max_hold_days} jours. Modèle combiné : position tenue{" "}
        {view.model.hold} bougies, sans stop. Résultats nets d'un coût de 1 pip (0,01 %) par aller-retour, hors frais de portage. Aucun ordre n'est passé : une indication, pas une prédiction.
      </p>
    </main>
  );
}
