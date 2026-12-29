import { useEffect, useMemo, useState } from "react";

import Chart from "./Chart";
import { eth } from "./eth";
import { ago, date, day, percent, price, signedPercent, time } from "./format";
import { RECENT_YEARS } from "./indicators";
import { nasdaq } from "./nasdaq";
import { tone } from "./sentiment";
import type { ChartCandle, Feed, Market, MarketView, NewsItem, Periods, Quote, RuleView, Trade } from "./types";

const MARKETS = [nasdaq, eth];
const REFRESH_MS = 60_000; // bougies, et cours de secours quand le flux en direct se tait
const NEWS_MS = 5 * 60_000;
const STALE_MS = 5 * 60_000; // au-delà, le cours est figé : marché fermé ou source muette
const LAST_TRADES = 12;

const BADGES: Record<RuleView["state"], string> = { order: "achat prévu", forming: "possible à la clôture", position: "achat en cours", none: "aucun" };

/** Le cours le plus récent des deux : celui de secours ne remplace pas un cours en direct plus frais. */
const newest = (next: Quote) => (previous: Quote | null) => (previous && previous.time > next.time ? previous : next);

const year = (ms: number) => new Date(ms).getFullYear();

function WinRate({ trades }: { trades: Trade[] }) {
  if (trades.length === 0) return <p className="muted">Aucun trade terminé pour l'instant.</p>;
  const rate = trades.filter((trade) => trade.result > 0).length / trades.length;
  const average = trades.reduce((sum, trade) => sum + trade.result, 0) / trades.length;
  return (
    <div className="meter-row">
      <div className="meter" role="img" aria-label={`${percent(rate)} de trades gagnants`}>
        <span style={{ width: `${rate * 100}%` }} />
      </div>
      <strong>{percent(rate)}</strong>
      <small>
        {trades.length} trades, résultat moyen {signedPercent(average, 2)}
        {trades.length < 30 && " · peu de cas"}
      </small>
    </div>
  );
}

function SignalCard({ market, view, current }: { market: Market; view: MarketView; current: number }) {
  const state = (["order", "forming", "position"] as const).find((key) => view.rules.some((rule) => rule.state === key)) ?? "none";
  const tracked = view.rules.flatMap((rule) => rule.trades).filter((trade) => trade.entryTime >= market.trackedSince);
  const won = tracked.filter((trade) => trade.result > 0).length;

  return (
    <article className="card side">
      <h3>
        Signal d'achat <span className={`badge${state === "none" ? "" : " active"}`}>{BADGES[state]}</span>
      </h3>
      <p className="muted">Probabilité de gain d'un achat fait sur signal, d'après le passé depuis {year(view.since)} :</p>
      {view.rules.map((rule) => (
        <section key={rule.title}>
          <h4>{rule.title}</h4>
          <WinRate trades={rule.trades.filter((trade) => trade.entryTime < market.trackedSince)} />
          <p>
            {rule.entry && `Acheté à ${price(rule.entry.price)} le ${date(rule.entry.time)}, ${signedPercent(current / rule.entry.price - 1, 2)} depuis. `}
            {rule.text}
          </p>
        </section>
      ))}
      <p className="muted">
        Depuis le {day(market.trackedSince)}, en conditions réelles sans argent :{" "}
        {tracked.length === 0 ? "aucun trade terminé." : `${won} trade${won > 1 ? "s" : ""} gagnant${won > 1 ? "s" : ""} sur ${tracked.length}.`}
      </p>
    </article>
  );
}

/** Pastilles du ton d'un titre : vertes s'il est plutôt bon pour le marché, rouges sinon, de 1 à 3 selon la force. */
function Tone({ title }: { title: string }) {
  const value = tone(title);
  const strength = ["", "", ", net", ", fort"][Math.abs(value)];
  return (
    <span role="img" aria-label={value === 0 ? "Neutre" : `Plutôt ${value > 0 ? "bon" : "mauvais"} pour le marché${strength}`}>
      {value === 0 ? "⚪" : (value > 0 ? "🟢" : "🔴").repeat(Math.abs(value))}
    </span>
  );
}

function News({ title, load }: NonNullable<Market["news"]>) {
  const [items, setItems] = useState<NewsItem[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let stopped = false;
    const refresh = () => {
      if (document.hidden) return;
      load()
        .then((value) => {
          if (stopped) return;
          setItems(value);
          setFailed(false);
        })
        .catch(() => !stopped && setFailed(true));
    };
    refresh();
    const timer = setInterval(refresh, NEWS_MS);
    document.addEventListener("visibilitychange", refresh); // page ouverte en arrière-plan : chargée dès qu'on y revient
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [load]);

  return (
    <article className="card side">
      <h3>{title}</h3>
      {!items && <p className="muted">{failed ? "Actualités indisponibles pour l'instant." : "Chargement…"}</p>}
      {items?.length === 0 && <p className="muted">Aucun titre récent.</p>}
      {items && items.length > 0 && (
        <>
          <p className="muted">
            Pour comprendre un mouvement avant d'acheter. 🟢 plutôt bon pour le marché, 🔴 plutôt mauvais, jusqu'à trois si le titre est fort, ⚪ neutre. Estimé
            d'après les mots du titre, sans IA : à lire comme un indice.
          </p>
          <ul className="news">
            {items.map((item) => (
              <li key={item.link}>
                <Tone title={item.title} />{" "}
                <a href={item.link} target="_blank" rel="noopener noreferrer" lang="en">
                  {item.title}
                </a>
                <small>
                  {item.publisher} · {ago(item.time)}
                </small>
              </li>
            ))}
          </ul>
        </>
      )}
    </article>
  );
}

function Trades({ view }: { view: MarketView }) {
  const several = view.rules.length > 1;
  const trades = view.rules
    .flatMap((rule) => rule.trades.map((trade) => ({ ...trade, rule: rule.title })))
    .sort((a, b) => b.entryTime - a.entryTime)
    .slice(0, LAST_TRADES);
  return (
    <section className="history">
      <h2>Derniers achats simulés</h2>
      {trades.length === 0 ? (
        <p className="muted">Aucun achat sur la période.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {several && <th>Règle</th>}
                <th>Achat</th>
                <th>Prix</th>
                <th>Vente</th>
                <th>Prix</th>
                <th>Motif</th>
                <th>Résultat</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((trade) => (
                <tr key={`${trade.rule} ${trade.entryTime}`}>
                  {several && <td>{trade.rule}</td>}
                  <td>{date(trade.entryTime)}</td>
                  <td>{price(trade.entryPrice)}</td>
                  <td>{date(trade.exitTime)}</td>
                  <td>{price(trade.exitPrice)}</td>
                  <td>{trade.reason}</td>
                  <td className={trade.result < 0 ? "loss" : "gain"}>{signedPercent(trade.result, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Rendement de chaque règle face au fait de garder le marché, sur une période. */
function performances(view: MarketView, period: keyof Periods): string {
  return [...view.rules.map((rule) => ({ title: rule.title, ...rule.performance[period] })), { title: "garder sans rien faire", ...view.hold[period] }]
    .map((row) => `${row.title} ${signedPercent(row.annual)} (perte max ${signedPercent(row.maxLoss, 0)})`)
    .join(", ");
}

export default function App() {
  // Marché gardé dans l'adresse : il survit au rechargement et peut se mettre en favori
  const [market, setMarket] = useState(() => MARKETS.find(({ name }) => name === new URLSearchParams(location.search).get("symbol")) ?? MARKETS[0]);
  const [feed, setFeed] = useState<Feed | null>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stopped = false;
    const load = () => {
      if (document.hidden) return; // onglet en arrière-plan : on n'interroge pas les sources pour rien
      market
        .load()
        .then((value) => {
          if (stopped) return;
          setFeed(value);
          setQuote(newest(value.quote));
          setError(null);
        })
        .catch((err) => !stopped && setError(err instanceof Error ? err.message : "Erreur inattendue"));
    };
    load();
    const timer = setInterval(load, REFRESH_MS);
    document.addEventListener("visibilitychange", load);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [market]);

  const view = useMemo(() => feed && market.view(feed, Date.now()), [feed, market]);
  const live = view !== null && (view.inProgress || !market.sessionOnly);
  useEffect(() => (live ? market.stream((value) => setQuote(newest(value))) : undefined), [market, live]);

  const choose = (next: Market) => {
    history.replaceState(null, "", `?${new URLSearchParams({ symbol: next.name })}`);
    setFeed(null);
    setQuote(null);
    setError(null);
    setMarket(next);
  };

  const last = view && view.candles[view.candles.length - 1];
  const current = quote?.price ?? last?.close ?? 0;
  const stale = quote !== null && Date.now() - quote.time > STALE_MS;
  const change = view ? current / view.before - 1 : 0;
  // La bougie en cours suit le cours du moment
  const follow = (candles: ChartCandle[]) => (view?.inProgress ? [...candles.slice(0, -1), { ...candles[candles.length - 1], close: current }] : candles);

  return (
    <main>
      <header>
        <h1>
          trdr signaux{" "}
          <span className="muted">
            {market.name} · {market.timeframe}
          </span>
        </h1>
        <nav className="segmented" aria-label="Marché">
          {MARKETS.map((item) => (
            <button key={item.name} type="button" aria-pressed={item === market} onClick={() => choose(item)}>
              {item.name}
            </button>
          ))}
        </nav>
      </header>

      {error && (
        <p className="error" role="alert">
          {error}. Nouvel essai dans une minute.
        </p>
      )}
      {!view && !error && <p className="muted">Chargement…</p>}

      {view && feed && last && (
        <>
          <section className="card hero">
            <p className="hero-price">
              <span key={current}>{price(current)}</span>
            </p>
            <p>
              <strong className={change < 0 ? "loss" : "gain"}>
                {signedPercent(change, 2)} {market.changeLabel}
              </strong>
              <span className="muted">
                {quote && (stale ? ` · cours figé depuis le ${date(quote.time)} (marché fermé ?)` : ` · cours de ${new Date(quote.time).toLocaleTimeString("fr-FR")}`)}
                {view.inProgress && ` · prochaine clôture de bougie à ${time(feed.closesAt)}`}
              </span>
            </p>
          </section>

          <div className="board">
            <section className="card">
              <Chart
                name={market.name}
                timeframe={market.timeframe}
                config={market.chart}
                candles={follow(view.candles)}
                week={view.week && { ...view.week, candles: follow(view.week.candles) }}
                inProgress={view.inProgress}
                levels={view.levels}
              />
            </section>
            <section className="sides">
              <SignalCard market={market} view={view} current={current} />
              {market.news && <News key={market.name} {...market.news} />}
            </section>
            <Trades view={view} />
          </div>

          <p className="muted note">
            Rendement par an sur {RECENT_YEARS} ans : {performances(view, "recent")}. Depuis {year(view.since)} : {performances(view, "all")}.
            <br />
            {market.note} Sans levier, hors impôts. Règles choisies en partie sur ces mêmes données : s'attendre à moins bien. Aucun ordre n'est passé : une
            indication, pas une prédiction.
          </p>
        </>
      )}
    </main>
  );
}
