import Chart from "./Chart";
import { date, percent, price, rsi, signedPercent } from "./format";
import type { DipsMarket, DipsPeriods, DipsRule, WatchCandle } from "./types";
import { TradesTable, WinRate } from "./WatchShared";

/** Ce que la règle attend ou fait, en une phrase. */
function status(rule: DipsRule, view: DipsMarket, current: number) {
  const { settings, now } = view;
  const texts = {
    close_low: {
      enter: `Achète quand la journée finit près de son plus bas (dans les ${percent(settings.close_low)} du bas).`,
      leave: "Vend quand la journée finit dans sa moitié haute.",
      detail: now.place === null ? null : `Aujourd'hui : à ${percent(now.place)} (0 % = plus bas du jour, 100 % = plus haut).`,
    },
    rsi: {
      enter: `Achète après une forte baisse de quelques jours (RSI sous ${settings.rsi_max}).`,
      leave: `Vend quand le cours repasse au-dessus de sa moyenne ${settings.sma} jours (${price(now.sma)}).`,
      detail: `RSI actuel : ${rsi(now.rsi)}.`,
    },
  }[rule.key];
  if (rule.order) return `${rule.order === "buy" ? "Achat" : "Vente"} à la prochaine ouverture.`;
  if (!rule.position) return [texts.enter, texts.detail].filter(Boolean).join(" ");
  const latent = current / rule.position.entry_price - 1;
  return `Acheté à ${price(rule.position.entry_price)} le ${date(rule.position.entry_time)}, ${signedPercent(latent, 2)} depuis. ${texts.leave}`;
}

function SignalCard({ view, current }: { view: DipsMarket; current: number }) {
  const buying = view.rules.some((rule) => rule.order === "buy");
  const forming = view.in_progress && view.rules.some((rule) => !rule.position && rule.enter);
  const holding = view.rules.some((rule) => rule.position);
  const tracked = view.rules.reduce((sum, rule) => sum + rule.tracked.count, 0);
  const won = view.rules.reduce((sum, rule) => sum + Math.round(rule.tracked.count * rule.tracked.win_rate), 0);

  return (
    <article className="card side">
      <h3>
        Signal d'achat{" "}
        <span className={`badge${buying || holding ? " approved" : ""}`}>
          {buying ? "oui, à l'ouverture" : forming ? "possible ce soir" : holding ? "achat en cours" : "aucun"}
        </span>
      </h3>
      <p className="muted">Probabilité de gain d'un achat fait sur signal, d'après le passé depuis {new Date(view.history_since).getFullYear()} :</p>
      {view.rules.map((rule) => (
        <section key={rule.key}>
          <h4>{rule.title}</h4>
          <WinRate stats={rule.backtest} />
          <p>{status(rule, view, current)}</p>
        </section>
      ))}
      <p className="muted">
        Depuis le {new Date(view.tracked_since).toLocaleDateString("fr-FR")}, en conditions réelles sans argent :{" "}
        {tracked === 0 ? "aucun trade terminé." : `${won} trade${won > 1 ? "s" : ""} gagnant${won > 1 ? "s" : ""} sur ${tracked}.`}
      </p>
    </article>
  );
}

/** Nasdaq 100 : achat des replis, en bougies journalières. */
export default function Dips({ view, candles, current }: { view: DipsMarket; candles: WatchCandle[]; current: number }) {
  const { settings } = view;
  const performances = (period: keyof DipsPeriods) =>
    [...view.rules.map((rule) => ({ title: rule.title, ...rule.performance[period] })), { title: "garder QQQ sans rien faire", ...view.hold[period] }]
      .map((row) => `${row.title} ${signedPercent(row.annual)} (perte max ${signedPercent(row.max_loss, 0)})`)
      .join(", ");
  return (
    <>
      <div className="board">
        <section className="card">
          <Chart
            symbol={view.symbol}
            candles={candles}
            inProgress={view.in_progress}
            timeframe="1 jour"
            sma={settings.sma}
            bands={null}
            sell={false}
            thresholds={[{ label: `Achat sous ${settings.rsi_max}`, value: settings.rsi_max, dy: 12 }]}
            levels={view.rules.flatMap((rule) => (rule.position ? [{ label: `${rule.title} : entrée`, value: rule.position.entry_price }] : []))}
          />
        </section>
        <section className="sides">
          <SignalCard view={view} current={current} />
        </section>
        <TradesTable trades={view.trades} />
      </div>
      <p className="muted note">
        Rendement par an sur {view.recent_years} ans : {performances("recent")}. Depuis {new Date(view.history_since).getFullYear()} : {performances("all")}.
        <br />
        Cours de l'ETF QQQ, qui suit le Nasdaq 100 (Yahoo Finance). Achat seul : signal à la clôture de la séance, ordre à l'ouverture suivante, sans stop ni
        objectif. Résultats dividendes compris, nets d'un coût de {signedPercent(settings.cost, 2).replace("+", "")} par aller-retour, sans levier, hors impôts et
        frais de portage. Règles choisies en partie sur ces mêmes données : s'attendre à moins bien. Aucun ordre n'est passé : une indication, pas une prédiction.
      </p>
    </>
  );
}
