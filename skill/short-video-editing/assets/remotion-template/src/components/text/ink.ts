// How far a line's ink reaches beyond its line box, so stacked lines never touch.
//
// A CSS line box is `lineHeight × size` tall, but Vietnamese capitals carry stacked marks (Ắ, Ầ, Ổ) that rise above it,
// and descenders and the dots under ạ, ụ hang below it; an outline (-webkit-text-stroke) adds half its width on every
// side. Two lines laid out box to box (a flex column with a 2-4 px gap) then overlap in ink. `inkMargins` measures the
// real glyphs with the browser's canvas text metrics, in the font that is rendering, and returns the margins that put
// that overhang (plus a small clearance) outside the box. Pure function of its inputs; memoised once the font is loaded.

export type InkFont = { family: string; weight?: number; size: number; italic?: boolean; lineHeight: number; stroke?: number };

const cache = new Map<string, { top: number; bottom: number }>();
let ctx: CanvasRenderingContext2D | null | undefined;

const context = (): CanvasRenderingContext2D | null => {
  if (ctx !== undefined) return ctx;
  ctx = typeof document !== "undefined" ? document.createElement("canvas").getContext("2d") : null;
  return ctx;
};

/** Pixels of ink above and below the line box (>= 0), including half the outline width. */
export const inkOverflow = (text: string, f: InkFont): { top: number; bottom: number } => {
  const t = text.normalize("NFC").trim();
  const c = context();
  if (!t || !c) return { top: 0, bottom: 0 };
  const font = `${f.italic ? "italic " : ""}${f.weight ?? 400} ${f.size}px ${f.family}`;
  const key = `${font}|${f.lineHeight}|${f.stroke ?? 0}|${t}`;
  const hit = cache.get(key);
  if (hit) return hit;
  c.font = font;
  const m = c.measureText(t);
  const A = m.fontBoundingBoxAscent;
  const D = m.fontBoundingBoxDescent;
  const box = f.lineHeight * f.size;
  // the baseline sits half the leading plus the font's ascent below the top of the line box
  const half = (f.stroke ?? 0) / 2;
  const top = Math.max(0, m.actualBoundingBoxAscent + half - (box + A - D) / 2);
  const bottom = Math.max(0, m.actualBoundingBoxDescent + half - (box - A + D) / 2);
  const out = { top: Math.ceil(top), bottom: Math.ceil(bottom) };
  const loaded = typeof document === "undefined" || !document.fonts || document.fonts.check(font, t);
  if (loaded) cache.set(key, out);
  return out;
};

/** Margins for a line in a stack: its overhang plus a clearance of 4 % of the size (at least 3 px) on each side. */
export const inkMargins = (text: string, f: InkFont): { marginTop: number; marginBottom: number } => {
  const o = inkOverflow(text, f);
  const clear = Math.max(3, Math.round(f.size * 0.04));
  return { marginTop: o.top + clear, marginBottom: o.bottom + clear };
};
