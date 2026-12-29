/*
 * Ton d'un titre d'actualité pour le marché des actions, estimé d'après ses mots (titres en anglais), sans IA.
 * Indicatif : un titre ambigu, ironique ou qui parle d'autre chose sera mal classé.
 */

// Poids d'une expression : positif si elle est plutôt bonne pour le marché, 2 si elle est forte.
// Les expressions passent avant les mots seuls, qu'elles remplacent (« rate cut » n'est pas un « cut »).
const PHRASES: [RegExp, number][] = [
  [/\brate cuts?\b|\bcuts? (interest )?rates\b/g, 1],
  [/\brate hikes?\b|\b(raises?|hikes?) (interest )?rates\b/g, -1],
  [/\b(record|all-time) highs?\b/g, 2],
  [/\b(record|all-time) lows?\b/g, -2],
  [/\bcuts? (its |their )?(forecast|outlook|guidance|jobs|target)s?\b/g, -1],
  [/\b(raises?|lifts?|boosts?) (its |their )?(forecast|outlook|guidance|target)s?\b/g, 1],
  [/\b(tensions?|fears?|worries|concerns?|inflation) (eases?|eased|cools?|cooled|fades?|faded|recedes?)\b/g, 1],
  [/\bgrowth (slows?|slowed|stalls?|stalled)\b/g, -1],
  [/\bsell[- ]?offs?\b/g, -2],
  [/\bbear market\b/g, -2],
  [/\bbull market\b/g, 2],
];

const WORDS: [string, number][] = [
  ["rise rises rose rising gain gains gained climb climbs climbed rally rallies rallied rebound rebounds rebounded recover recovers recovery jump jumps jumped", 1],
  ["advance advances higher beat beats upgrade upgrades upgraded bullish optimism optimistic strong stronger strength boost boosts boosted growth outperform outperforms upbeat", 1],
  ["surge surges surged soar soars soared skyrocket skyrockets boom booms breakthrough", 2],
  ["fall falls fell falling drop drops dropped slip slips slipped slide slides slid dip dips dipped decline declines declined lower loss losses lose loses lost", -1],
  ["weak weaker weakness fear fears worry worries worried concern concerns risk risks tension tensions strike strikes attack attacks tariff tariffs curb curbs ban bans", -1],
  ["sanction sanctions downgrade downgrades downgraded misses missed warn warns warned warning bearish turbulent turbulence pessimistic pessimism layoffs probe lawsuit", -1],
  ["halt halts halted slowdown subdued weigh weighs pressure volatile volatility uncertainty shutdown deficit struggle struggles retreat retreats selling bubble", -1],
  ["plunge plunges plunged plunging crash crashes crashed tumble tumbles tumbled sink sinks sank slump slumps slumped collapse collapses rout panic crisis recession war default plummet plummets", -2],
];
const WEIGHTS = new Map(WORDS.flatMap(([words, weight]) => words.split(" ").map((word) => [word, weight] as const)));

/** De -3 (très mauvais pour le marché) à 3 (très bon), 0 si le titre ne dit rien de net. */
export function tone(title: string): number {
  let text = title.toLowerCase();
  let score = 0;
  for (const [pattern, weight] of PHRASES) {
    text = text.replace(pattern, () => {
      score += weight;
      return " ";
    });
  }
  for (const word of text.match(/[a-z]+/g) ?? []) score += WEIGHTS.get(word) ?? 0;
  const strength = Math.abs(score) >= 4 ? 3 : Math.abs(score) >= 2 ? 2 : Math.min(Math.abs(score), 1);
  return Math.sign(score) * strength;
}
