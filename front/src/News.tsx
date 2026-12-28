import { date } from "./format";
import type { News as NewsItem } from "./types";

const DIRECTION: Record<string, { label: string; className: string }> = {
  up: { label: "haussier", className: "gain" },
  down: { label: "baissier", className: "loss" },
  neutral: { label: "neutre", className: "muted" },
};

export default function News({ news }: { news: NewsItem[] }) {
  return (
    <section>
      <h2>Actualités ETH</h2>
      {news.length === 0 ? (
        <p className="muted">Aucune actualité récente.</p>
      ) : (
        <ul className="card news">
          {news.map((item) => {
            const direction = item.direction ? DIRECTION[item.direction] : null;
            return (
              <li key={item.id}>
                <p className="muted">
                  {date(item.published_at)} · {item.source}
                  {item.impact !== null && (
                    <>
                      {" · "}
                      <span className={item.notified ? "badge strong" : "badge"} title={item.notified ? "Alerte Telegram envoyée" : undefined}>
                        impact {item.impact}/10
                      </span>
                    </>
                  )}
                  {direction && <span className={direction.className}> {direction.label}</span>}
                </p>
                <a href={item.url} target="_blank" rel="noopener noreferrer">
                  {item.title}
                </a>
                {item.summary && <p>{item.summary}</p>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
