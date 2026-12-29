import { useEffect, useRef, useState } from "react";

import { date, price as formatPrice, rsi as formatRsi } from "./format";
import type { ChartCandle, Level, Market, MarketView } from "./types";

interface Props {
  name: string;
  timeframe: string;
  config: Market["chart"];
  candles: ChartCandle[]; // la dernière au cours du moment si `inProgress`
  week: MarketView["week"];
  inProgress: boolean;
  levels: Level[];
}

// Deux tracés qui partagent l'axe du temps : le cours et ses repères (en prix), puis le RSI (0 à 100).
const PRICE_H = 280;
const RSI_H = 84;
const GAP = 34;
const TOP = 10;
const BOTTOM = 24;
const LEFT = 8;
const RIGHT = 72;
const HEIGHT = TOP + PRICE_H + GAP + RSI_H + BOTTOM;

type PriceKey = "close" | "sma" | "band";
const COLORS: Record<PriceKey | "rsi", string> = {
  close: "var(--series-1)",
  sma: "var(--series-2)",
  band: "var(--series-3)",
  rsi: "var(--series-4)",
};
const PRICE_KEYS: PriceKey[] = ["band", "sma", "close"]; // le cours par-dessus
const BUY_MARK = "M0,-6L5.5,4.5L-5.5,4.5Z"; // signal d'achat à la clôture : triangle vers le haut

const DAY_MS = 86_400_000;

/** Durée couverte par des bougies, en mots : « 7 mois », « 25 jours ». */
function duration(candles: ChartCandle[]): string {
  const days = (candles[candles.length - 1].time - candles[0].time) / DAY_MS;
  return days > 60 ? `${Math.round(days / 30)} mois` : `${Math.round(days)} jours`;
}

const day = (ms: number) => new Date(ms).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

/** Graduations rondes (1, 2 ou 5 × 10ⁿ) entre `min` et `max`. */
function roundTicks(min: number, max: number, count: number): number[] {
  const raw = (max - min) / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let k = Math.ceil(min / step); k * step <= max; k++) out.push(k * step);
  return out;
}

/** Tracé SVG d'une série, interrompu là où la valeur manque. */
function path(points: (readonly [number, number] | null)[]): string {
  let d = "";
  let pen = false;
  for (const point of points) {
    if (point) d += `${pen ? "L" : "M"}${point[0].toFixed(1)},${point[1].toFixed(1)}`;
    pen = point !== null;
  }
  return d;
}

export default function Chart({ name, timeframe, config, candles: all, week, inProgress, levels }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const [zoom, setZoom] = useState(true); // dernière semaine, ou toutes les bougies reçues
  const detail = zoom ? week : undefined; // vue d'une semaine propre au marché
  const candles = detail ? detail.candles : zoom ? all.filter((c) => c.time > all[all.length - 1].time - 7 * DAY_MS) : all;

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    if (wrap.current) observer.observe(wrap.current);
    return () => observer.disconnect();
  }, []);

  const n = candles.length;
  const plotW = Math.max(width - LEFT - RIGHT, 0);
  const x = (i: number) => LEFT + (n > 1 ? (i / (n - 1)) * plotW : plotW);
  const names: Record<PriceKey | "rsi", string> = {
    close: "Cours (clôtures)",
    sma: `SMA ${config.sma}`,
    band: "Bande de Bollinger haute",
    rsi: "RSI",
  };
  const shown: PriceKey[] = config.band === null ? ["close", "sma"] : ["close", "band", "sma"];

  // Échelle des prix : les séries, plus les niveaux proches. Un niveau lointain écraserait le tracé :
  // il est signalé au bord, flèche à l'appui.
  const values = candles.flatMap((c) => PRICE_KEYS.map((key) => c[key])).filter((v): v is number => v !== null);
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  const span = hi - lo || hi * 0.01;
  for (const { value } of levels) {
    if (value > lo - span * 0.6 && value < hi + span * 0.6) [lo, hi] = [Math.min(lo, value), Math.max(hi, value)];
  }
  [lo, hi] = [lo - (hi - lo) * 0.06, hi + (hi - lo) * 0.06];
  const y = (value: number) => TOP + (1 - (value - lo) / (hi - lo)) * PRICE_H;
  const rsiTop = TOP + PRICE_H + GAP;
  const yRsi = (value: number) => rsiTop + (1 - value / 100) * RSI_H;
  const line = (key: PriceKey) => path(candles.map((c, i) => (c[key] === null ? null : [x(i), y(c[key] as number)])));

  // Une étiquette de date à chaque changement de jour, espacées d'au moins 90 px.
  const dayStarts = candles.map((_, i) => i).filter((i) => i > 0 && day(candles[i].time) !== day(candles[i - 1].time));
  const every = Math.ceil(dayStarts.length / Math.max(Math.floor(plotW / 90), 1));
  const xTicks = dayStarts.filter((_, k) => k % every === 0);

  const last = candles[n - 1];
  const final = (i: number) => !inProgress || i < n - 1; // bougie clôturée : son signal est acquis
  const focused = hover === null ? null : candles[hover];
  const move = (delta: number) => setHover((i) => Math.min(Math.max((i ?? n - 1) + delta, 0), n - 1));
  const threshold = config.rsiThreshold;
  // Une graduation s'efface devant la dernière valeur du tracé, écrite au même endroit de la marge.
  const yLast = y(last.close);
  const yLastRsi = last.rsi === null ? null : yRsi(last.rsi);
  const clear = (at: number, end: number | null) => end === null || Math.abs(at - end) > 12;

  return (
    <div
      ref={wrap}
      className="chart"
      tabIndex={0}
      role="group"
      aria-label={`Cours ${name}, ${shown.slice(1).map((key) => names[key]).join(", ")} et RSI sur ${n} bougies de ${detail?.timeframe ?? timeframe}. Flèches gauche et droite pour lire les valeurs, tableau des valeurs sous le graphique.`}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") move(-1);
        else if (e.key === "ArrowRight") move(1);
        else if (e.key === "Escape") setHover(null);
        else return;
        e.preventDefault();
      }}
      onBlur={() => setHover(null)}
    >
      <nav className="segmented" aria-label="Période du graphique">
        {[true, false].map((value) => (
          <button
            key={String(value)}
            type="button"
            aria-pressed={zoom === value}
            onClick={() => {
              setZoom(value);
              setHover(null);
            }}
          >
            {value ? "1 semaine" : duration(all)}
          </button>
        ))}
      </nav>
      {width > 0 && n > 1 && (
        <svg
          width={width}
          height={HEIGHT}
          onPointerMove={(e) => {
            const left = e.currentTarget.getBoundingClientRect().left;
            setHover(Math.min(Math.max(Math.round(((e.clientX - left - LEFT) / plotW) * (n - 1)), 0), n - 1));
          }}
          onPointerLeave={() => setHover(null)}
        >
          {/* Grilles et axes : filets discrets */}
          {roundTicks(lo, hi, 5).map((value) => (
            <g key={value}>
              <line className="grid" x1={LEFT} x2={LEFT + plotW} y1={y(value)} y2={y(value)} />
              {clear(y(value), yLast) && (
                <text className="tick" x={LEFT + plotW + 8} y={y(value)} dy="0.32em">
                  {formatPrice(value)}
                </text>
              )}
            </g>
          ))}
          {[0, 50, 100].map((value) => (
            <g key={value}>
              <line className="grid" x1={LEFT} x2={LEFT + plotW} y1={yRsi(value)} y2={yRsi(value)} />
              {clear(yRsi(value), yLastRsi) && (
                <text className="tick" x={LEFT + plotW + 8} y={yRsi(value)} dy="0.32em">
                  {value}
                </text>
              )}
            </g>
          ))}
          {xTicks.map((i) => (
            <text key={i} className="tick" x={x(i)} y={HEIGHT - 6} textAnchor="middle">
              {day(candles[i].time)}
            </text>
          ))}
          <text className="panel-title" x={LEFT} y={rsiTop - 12}>
            RSI
          </text>

          {/* Séries */}
          {PRICE_KEYS.map((key) => (
            <path key={key} className="series" stroke={COLORS[key]} d={line(key)} />
          ))}
          <path className="series" stroke={COLORS.rsi} d={path(candles.map((c, i) => (c.rsi === null ? null : [x(i), yRsi(c.rsi)])))} />

          {/* Seuil et niveaux : tirets, couleur de texte secondaire, nom et valeur au bout */}
          <line className="reference" x1={LEFT} x2={LEFT + plotW} y1={yRsi(threshold.value)} y2={yRsi(threshold.value)} />
          <text className="reference-label" x={LEFT + 6} y={yRsi(threshold.value) + threshold.dy}>
            {threshold.label}
          </text>
          {levels.map((level) => {
            const inside = level.value >= lo && level.value <= hi;
            const at = inside ? y(level.value) : level.value > hi ? TOP + 14 : TOP + PRICE_H - 2;
            return (
              <g key={level.label}>
                {inside && <line className="reference" x1={LEFT} x2={LEFT + plotW} y1={at} y2={at} />}
                <text className="reference-label" x={LEFT + 6} y={at - 5}>
                  {level.label} {formatPrice(level.value)}
                  {!inside && (level.value > hi ? " ↑" : " ↓")}
                </text>
              </g>
            );
          })}

          {/* Signaux à la clôture des bougies */}
          {candles.map(
            (c, i) => final(i) && c.buy && <path key={c.time} className="signal-mark" transform={`translate(${x(i).toFixed(1)},${y(c.close).toFixed(1)})`} d={BUY_MARK} />,
          )}

          {/* Dernière valeur de chaque tracé, dans la marge */}
          <circle className="end-dot" fill={COLORS.close} cx={x(n - 1)} cy={yLast} r="4" />
          <text className="end-label" x={LEFT + plotW + 8} y={yLast} dy="0.32em">
            {formatPrice(last.close)}
          </text>
          {last.rsi !== null && yLastRsi !== null && (
            <>
              <circle className="end-dot" fill={COLORS.rsi} cx={x(n - 1)} cy={yLastRsi} r="4" />
              <text className="end-label" x={LEFT + plotW + 8} y={yLastRsi} dy="0.32em">
                {formatRsi(last.rsi)}
              </text>
            </>
          )}

          {/* Survol : un repère vertical sur la bougie la plus proche, un point par série */}
          {hover !== null && focused && (
            <g>
              <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={TOP} y2={rsiTop + RSI_H} />
              {PRICE_KEYS.map((key) => focused[key] !== null && <circle key={key} className="end-dot" fill={COLORS[key]} cx={x(hover)} cy={y(focused[key] as number)} r="4" />)}
              {focused.rsi !== null && <circle className="end-dot" fill={COLORS.rsi} cx={x(hover)} cy={yRsi(focused.rsi)} r="4" />}
            </g>
          )}
        </svg>
      )}

      {hover !== null && focused && (
        <div className="chart-tip" style={x(hover) > width / 2 ? { right: width - x(hover) + 12 } : { left: x(hover) + 12 }}>
          <p>{final(hover) ? `Bougie du ${date(focused.time)}` : "Bougie en cours"}</p>
          {shown.map((key) => (
            <p key={key}>
              <i style={{ background: COLORS[key] }} />
              <strong>{focused[key] === null ? "–" : formatPrice(focused[key] as number)}</strong> {names[key]}
            </p>
          ))}
          <p>
            <i style={{ background: COLORS.rsi }} />
            <strong>{focused.rsi === null ? "–" : formatRsi(focused.rsi)}</strong> RSI
          </p>
          {final(hover) && focused.buy && <p>▲ Signal d'achat</p>}
        </div>
      )}

      <ul className="legend">
        {shown.map((key) => (
          <li key={key}>
            <i style={{ background: COLORS[key] }} />
            {names[key]}
            {key === "band" && ` (${config.band} écart-type)`}
          </li>
        ))}
        <li>
          <i style={{ background: COLORS.rsi }} />
          RSI
        </li>
        <li>
          <svg width="14" height="14" aria-hidden="true">
            <path className="signal-mark" transform="translate(7,7)" d={BUY_MARK} />
          </svg>
          Signal d'achat
        </li>
      </ul>

      {detail && <p className="muted">{detail.note}</p>}

      <details>
        <summary>Voir les valeurs</summary>
        <div className="table-wrap values">
          <table>
            <thead>
              <tr>
                <th>Bougie</th>
                {shown.map((key) => (
                  <th key={key}>{key === "close" ? "Clôture" : names[key]}</th>
                ))}
                <th>RSI</th>
                <th>Signal</th>
              </tr>
            </thead>
            <tbody>
              {candles
                .map((c, i) => (
                  <tr key={c.time}>
                    <td>{final(i) ? date(c.time) : `${date(c.time)} (en cours)`}</td>
                    {shown.map((key) => (
                      <td key={key}>{c[key] === null ? "–" : formatPrice(c[key] as number)}</td>
                    ))}
                    <td>{c.rsi === null ? "–" : formatRsi(c.rsi)}</td>
                    <td>{final(i) && c.buy && "achat"}</td>
                  </tr>
                ))
                .reverse()}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
