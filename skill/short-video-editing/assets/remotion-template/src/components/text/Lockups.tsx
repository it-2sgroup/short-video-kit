// Compositional & stateful typography lockups for AI-driven short video editing.
// Where Fx.tsx animates a single line of text, these components choreograph multi-part hierarchies
// and in-place value transitions (pure functions of frame; Vietnamese stacked diacritics preserved):
//   dropCap       Oversized numeral/symbol on the left spanning two stacked lines on the right
//   slotSeq       Anchored badge/coin icon on top while a list of values rolls/swaps in place below
//   contrastPair  Asymmetric editorial Serif Italic + heavy Sans display pair with feathered wipe/pop
//   prefixSwap    Shared root phrase stays steady (with optional golden burst) while trailing words swap
//   kickerBar     Tilted corner kicker over a brand stamp, and/or sequential horizontal-wipe CTA banners
import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useVideoConfig } from "remotion";
import type { Overlay } from "../../project";
import { fonts, frame as size, palette, textShadow, toneColor, zones } from "../../theme";
import { clamp, fitSize, pop, useEnterExit } from "../anim";
import { pickFont } from "../../fonts";
import { FxText, fxFrames, type FxName } from "./Fx";
import { revealClip } from "./primitives";
import { inkMargins } from "./ink";

type Base = { ov: Overlay; dur: number; instant: boolean };

const easeOutExpo = Easing.bezier(0.16, 1, 0.3, 1);
const easeOutBack = Easing.bezier(0.34, 1.56, 0.64, 1);
const unit = (v: number) => Math.min(1, Math.max(0, v));

const toList = (v: unknown): string[] => {
  if (Array.isArray(v)) return v.map((x) => String(x).trim()).filter(Boolean);
  if (v === undefined || v === null) return [];
  return String(v)
    .split(" / ")
    .map((x) => x.trim())
    .filter(Boolean);
};

const resolveAccent = (c?: string): { fill: string; stroke: string } => {
  switch (c) {
    case "red":
      return { fill: palette.royal, stroke: palette.white };
    case "yellow":
      return { fill: toneColor.cta, stroke: palette.ink };
    case "green":
      return { fill: "#35D475", stroke: palette.ink };
    case "sky":
      return { fill: "#6BC2FF", stroke: palette.ink };
    case "orange":
      return { fill: "#FF9F2E", stroke: palette.ink };
    case "white":
      return { fill: palette.white, stroke: palette.ink };
    default:
      return { fill: toneColor.cta, stroke: palette.ink };
  }
};

// Dual-layer outlined block (stroke underneath so glyph interiors stay crisp at any stroke width).
const StrokedSpan: React.FC<{
  text: string;
  fontSize: number;
  family: string;
  weight?: number;
  italic?: boolean;
  fill: string;
  stroke: string;
  strokeRatio?: number;
  tracking?: string;
  style?: React.CSSProperties;
}> = ({ text, fontSize, family, weight = 900, italic, fill, stroke, strokeRatio = 0.15, tracking = "-0.02em", style }) => {
  const common: React.CSSProperties = {
    fontFamily: family,
    fontWeight: weight,
    fontStyle: italic ? "italic" : "normal",
    fontSize,
    lineHeight: 1.1,
    letterSpacing: tracking,
    whiteSpace: "nowrap",
    paddingRight: italic ? "0.1em" : undefined,
  };
  const sw = Math.max(3, Math.round(fontSize * strokeRatio));
  const ink = inkMargins(text, { family, weight, size: fontSize, italic, lineHeight: 1.1, stroke: sw });
  return (
    <span style={{ position: "relative", display: "inline-block", filter: textShadow, ...ink, ...style }}>
      <span aria-hidden style={{ ...common, position: "absolute", inset: 0, color: stroke, WebkitTextStroke: `${sw}px ${stroke}` }}>
        {text}
      </span>
      <span style={{ ...common, position: "relative", color: fill }}>{text}</span>
    </span>
  );
};

// ------------------------------------------------------------------------------------------------ dropCap
export type DropCapProps = {
  num: string | number;
  lead?: string;
  emph: string;
  color?: "red" | "yellow" | "sky" | "green" | "orange";
  at?: [number, number];
  font?: string;
};

export const DropCap: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as DropCapProps;
  const { frame } = useEnterExit(dur, { instant });
  const numStr = String(p.num ?? "1");
  const leadStr = p.lead !== undefined ? String(p.lead) : "";
  const emphStr = String(p.emph ?? "");
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 46;
  const acc = resolveAccent(p.color ?? "red");
  const mf = pickFont(p.font, 900, fonts.sans);

  const emphSize = fitSize(emphStr, 690, 68, 42, mf.ratio ?? 0.56);
  const leadSize = Math.round(Math.max(32, Math.min(44, emphSize * 0.6)));
  const capSize = Math.round(emphSize + (leadStr ? leadSize : 18) + 28);

  const capIn = instant ? 1 : spring({ frame, fps, config: { damping: 11, stiffness: 210, mass: 0.7 } });
  const leadIn = instant ? 1 : easeOutExpo(unit((frame - 3) / 10));
  const emphIn = instant ? 1 : easeOutExpo(unit((frame - 6) / 13));
  const out = unit((frame - (dur - 8)) / 8);
  const exitBlur = out * 12;

  return (
    <AbsoluteFill>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          display: "flex",
          alignItems: "center",
          gap: 18,
          maxWidth: 940,
          opacity: 1 - out,
          scale: String(1 - 0.08 * out),
          filter: exitBlur > 0.2 ? `blur(${exitBlur}px)` : undefined,
        }}
      >
        <div
          style={{
            scale: String(Math.max(0, capIn)),
            rotate: `${(1 - Math.min(1, capIn)) * -10}deg`,
            transformOrigin: "80% 70%",
          }}
        >
          <StrokedSpan text={numStr} fontSize={capSize} family={fonts.number} weight={400} fill={acc.fill} stroke={acc.stroke} strokeRatio={0.09} tracking="-0.02em" />
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", justifyContent: "center", gap: 2 }}>
          {leadStr ? (
            <div style={{ opacity: leadIn, translate: `${(1 - leadIn) * 24}px 0` }}>
              <StrokedSpan text={leadStr} fontSize={leadSize} family={mf.family} weight={600} fill={palette.white} stroke={palette.ink} strokeRatio={0.14} tracking="0" />
            </div>
          ) : null}
          <div
            style={{
              opacity: emphIn,
              clipPath: revealClip(emphIn),
              translate: `${(1 - emphIn) * 20}px 0`,
            }}
          >
            <StrokedSpan text={emphStr} fontSize={emphSize} family={mf.family} weight={900} italic fill={palette.white} stroke={palette.ink} strokeRatio={0.16} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ slotSeq
export type SlotSeqProps = {
  steps: string | string[];
  icon?: "coin" | "cash" | "clock" | "star" | "bolt" | "tag" | "none";
  label?: string;
  color?: "yellow" | "white" | "red" | "green" | "sky";
  at?: [number, number];
  size?: number;
  font?: string;
};

const AnchorBadge: React.FC<{ kind: string; pulse: number; frame: number }> = ({ kind, pulse, frame }) => {
  const bob = Math.sin(frame / 8) * 3;
  const sc = 1 + 0.14 * pulse;
  if (kind === "none") return null;
  return (
    <svg
      viewBox="0 0 96 96"
      width={88}
      height={88}
      style={{
        scale: String(sc),
        translate: `0 ${bob}px`,
        filter: "drop-shadow(0 8px 16px rgba(0,0,0,0.42))",
        overflow: "visible",
      }}
    >
      {kind === "clock" ? (
        <g>
          <circle cx={48} cy={50} r={36} fill="#FFFFFF" stroke={palette.royal} strokeWidth={7} />
          <path d="M 48 30 L 48 50 L 62 58" fill="none" stroke={palette.ink} strokeWidth={7} strokeLinecap="round" strokeLinejoin="round" />
          <path d="M 36 8 L 60 8" stroke={toneColor.cta} strokeWidth={7} strokeLinecap="round" />
        </g>
      ) : kind === "star" ? (
        <path
          d="M48 10 L59 34 L85 37 L66 55 L71 81 L48 68 L25 81 L30 55 L11 37 L37 34 Z"
          fill="#FFD23F"
          stroke="#B87300"
          strokeWidth={5}
          strokeLinejoin="round"
        />
      ) : kind === "bolt" ? (
        <path d="M54 8 L22 52 L46 52 L38 88 L74 42 L50 42 Z" fill="#FFD23F" stroke={palette.ink} strokeWidth={5} strokeLinejoin="round" />
      ) : kind === "tag" ? (
        <g>
          <path d="M16 44 L44 16 L80 16 L80 52 L52 80 Z" fill={palette.royal} stroke={palette.white} strokeWidth={5} strokeLinejoin="round" />
          <circle cx={64} cy={32} r={6} fill={toneColor.cta} />
        </g>
      ) : kind === "cash" ? (
        <g>
          <rect x={12} y={26} width={72} height={44} rx={8} fill="#35C768" stroke="#0E4F26" strokeWidth={5} />
          <circle cx={48} cy={48} r={12} fill="#A7F3C1" />
          <text x={48} y={54} textAnchor="middle" fontFamily={fonts.sans} fontWeight={900} fontSize={18} fill="#0E4F26">
            $
          </text>
        </g>
      ) : (
        <g>
          <circle cx={48} cy={50} r={37} fill="#E09100" />
          <circle cx={48} cy={46} r={37} fill="#FFD43B" stroke="#FFF3B0" strokeWidth={4} />
          <circle cx={48} cy={46} r={27} fill="none" stroke="#E09100" strokeWidth={3} strokeDasharray="6 4" />
          <text x={48} y={57} textAnchor="middle" fontFamily={fonts.sans} fontWeight={900} fontSize={34} fill="#9C5D00">
            $
          </text>
        </g>
      )}
    </svg>
  );
};

// Parses `"100K@0 / 300K@0.6 / 500K@1.2"` or evenly distributes `"100K / 300K / 500K"` across `dur`.
const parseSteps = (raw: string[], dur: number, fps: number): { text: string; startF: number }[] => {
  if (!raw.length) return [{ text: "", startF: 0 }];
  const explicit = raw.map((item) => {
    const m = item.match(/^(.*?)@([\d.]+)$/);
    return m ? { text: m[1].trim(), sec: parseFloat(m[2]) } : null;
  });
  if (explicit.every(Boolean)) {
    return (explicit as { text: string; sec: number }[]).map((e) => ({ text: e.text, startF: Math.round(e.sec * fps) }));
  }
  const usable = Math.max(1, dur - 6);
  const slot = usable / raw.length;
  return raw.map((text, i) => ({ text, startF: Math.round(i * slot) }));
};

export const SlotSeq: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as SlotSeqProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const steps = parseSteps(toList(p.steps), dur, fps);
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 34;
  const acc = resolveAccent(p.color ?? "white");
  const longest = steps.reduce((a, b) => (b.text.length > a.length ? b.text : a), "");
  const pf = pickFont(p.font, 900, fonts.sans);
  const fs = p.size ?? fitSize(longest, 820, 88, 52, pf.ratio ?? 0.56);

  // Active slot index at current frame
  let active = 0;
  for (let i = 0; i < steps.length; i++) {
    if (frame >= steps[i].startF) active = i;
  }
  const sinceSwap = frame - steps[active].startF;
  const badgeIn = instant ? 1 : pop(frame, fps, 0);
  const swapPulse = active > 0 ? Math.max(0, 1 - sinceSwap / 8) : 0;
  const curIn = active === 0 && instant ? 1 : easeOutBack(unit(sinceSwap / 9));
  const prevOut = active > 0 ? easeOutExpo(unit(sinceSwap / 7)) : 1;

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 8,
        }}
      >
        {p.icon !== "none" ? (
          <div style={{ scale: String(Math.max(0, badgeIn)) }}>
            <AnchorBadge kind={p.icon ?? "coin"} pulse={swapPulse} frame={frame} />
          </div>
        ) : null}
        {p.label ? (
          <div style={{ opacity: Math.min(1, badgeIn * 2) }}>
            <StrokedSpan text={String(p.label)} fontSize={36} family={pf.family} weight={700} fill={palette.white} stroke={palette.ink} strokeRatio={0.16} />
          </div>
        ) : null}
        <div style={{ position: "relative", height: Math.round(fs * 1.35), minWidth: 520, display: "flex", justifyContent: "center", alignItems: "center" }}>
          {active > 0 && prevOut < 1 ? (
            <div
              style={{
                position: "absolute",
                opacity: 1 - prevOut,
                translate: `0 ${-prevOut * 38}px`,
                scale: String(1 - 0.14 * prevOut),
                filter: `blur(${prevOut * 8}px)`,
              }}
            >
              <StrokedSpan text={steps[active - 1].text} fontSize={fs} family={pf.family} weight={900} italic fill={acc.fill} stroke={acc.stroke} strokeRatio={0.16} />
            </div>
          ) : null}
          <div
            style={{
              opacity: active === 0 && instant ? 1 : unit(sinceSwap / 4 + 0.15),
              translate: `0 ${(1 - curIn) * 34}px`,
              scale: String(0.72 + 0.28 * curIn),
              filter: sinceSwap < 5 && !(active === 0 && instant) ? `blur(${(1 - sinceSwap / 5) * 6}px)` : undefined,
            }}
          >
            <StrokedSpan text={steps[active].text} fontSize={fs} family={pf.family} weight={900} italic fill={acc.fill} stroke={acc.stroke} strokeRatio={0.16} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ contrastPair
export type ContrastPairProps = {
  lead: string;
  emph: string;
  emphAt?: number;
  subPos?: "top" | "bottom";
  align?: "stagger" | "left" | "center";
  color?: "yellow" | "orange" | "sky" | "green" | "red" | "white";
  fx?: FxName;
  at?: [number, number];
  font?: string;
};

export const ContrastPair: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as ContrastPairProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 8 });
  const leadStr = String(p.lead ?? "");
  const emphStr = String(p.emph ?? "");
  const fx: FxName = p.fx ?? "softwipe";
  const subBottom = p.subPos === "bottom";
  const align = p.align ?? "stagger";
  const acc = resolveAccent(p.color ?? "yellow");
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 54;
  const mf = pickFont(p.font, 900, fonts.sans);
  const emphSize = fitSize(emphStr, 860, 96, 54, mf.ratio ?? 0.56);
  const subSize = Math.round(Math.max(36, Math.min(48, emphSize * 0.5)));

  const delayF = Math.round((p.emphAt ?? 0.14) * fps);
  const subDelay = subBottom ? delayF : 0;
  const mainDelay = subBottom ? 0 : delayF;
  const subIn = instant && subDelay === 0 ? 1 : easeOutExpo(unit((frame - subDelay) / 11));
  const mainK = instant && mainDelay === 0 ? 1 : interpolate(frame, [mainDelay, mainDelay + fxFrames(fx, emphStr)], [0, 1], clamp);

  const subShift = align === "stagger" ? (subBottom ? 72 : -68) : 0;
  const mainShift = align === "stagger" ? (subBottom ? -16 : 24) : 0;

  const subNode = leadStr ? (
    <div style={{ opacity: subIn, translate: `${subShift}px ${(1 - subIn) * (subBottom ? 16 : -14)}px` }}>
      <StrokedSpan text={leadStr} fontSize={subSize} family={fonts.accent} weight={700} italic fill={palette.white} stroke={palette.ink} strokeRatio={0.14} tracking="0" />
    </div>
  ) : null;

  const mainNode = emphStr ? (
    <div style={{ translate: `${mainShift}px 0` }}>
      <FxText
        text={emphStr}
        fx={fx}
        frame={Math.max(0, frame - mainDelay)}
        fps={fps}
        size={emphSize}
        family={mf.family}
        weight={mf.weight}
        fill={acc.fill}
        stroke={acc.stroke}
        width={0.16}
        shadow={textShadow}
        k={mainK}
        x={0}
        seed={7}
      />
    </div>
  ) : null;

  return (
    <AbsoluteFill style={{ opacity: exit, translate: `0 ${(1 - exit) * -10}px` }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          width: 920,
          display: "flex",
          flexDirection: "column",
          alignItems: align === "left" ? "flex-start" : "center",
          gap: 2,
        }}
      >
        {subBottom ? (
          <>
            {mainNode}
            {subNode}
          </>
        ) : (
          <>
            {subNode}
            {mainNode}
          </>
        )}
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ prefixSwap
export type PrefixSwapProps = {
  prefix: string;
  words: string | string[];
  color?: "yellow" | "red" | "green" | "sky" | "white";
  burst?: boolean | number;
  at?: [number, number];
  size?: number;
  font?: string;
};

export const PrefixSwap: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as PrefixSwapProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const prefix = String(p.prefix ?? "").trim();
  const tails = toList(p.words);
  const steps = parseSteps(tails.length ? tails : [""], dur, fps);
  const acc = resolveAccent(p.color ?? "yellow");
  const mf = pickFont(p.font, 900, fonts.sans);
  const longest = `${prefix} ${steps.reduce((a, b) => (b.text.length > a.length ? b.text : a), "")}`;
  const fs = p.size ?? fitSize(longest, 900, 76, 46, mf.ratio ?? 0.56);
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : (ov.zone ? zones[ov.zone] : zones.top + 80);

  let active = 0;
  for (let i = 0; i < steps.length; i++) {
    if (frame >= steps[i].startF) active = i;
  }
  const since = frame - steps[active].startF;
  const useBurst = Boolean(p.burst) && p.burst !== 0;
  const rootFx: FxName = useBurst ? "glowburst" : "softwipe";
  const rootK = instant ? 1 : interpolate(frame, [0, fxFrames(rootFx, prefix)], [0, 1], clamp);
  const swapIn = active === 0 && instant ? 1 : easeOutBack(unit(since / 10));

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          display: "flex",
          alignItems: "baseline",
          justifyContent: "center",
          gap: Math.round(fs * 0.24),
        }}
      >
        <FxText text={prefix} fx={rootFx} frame={frame} fps={fps} size={fs} family={mf.family} weight={mf.weight} fill={acc.fill} stroke={acc.stroke} width={0.16} shadow={textShadow} k={rootK} x={0} />
        {steps[active]?.text ? (
          <div
            style={{
              display: "inline-block",
              transform: `perspective(460px) rotateX(${(1 - swapIn) * -78}deg)`,
              transformOrigin: "50% 75%",
              scale: String(0.84 + 0.16 * swapIn),
              opacity: active === 0 && instant ? 1 : unit(since / 4 + 0.1),
              filter: active > 0 && since < 5 ? `drop-shadow(0 0 18px ${acc.fill})` : undefined,
            }}
          >
            <StrokedSpan
              text={steps[active].text}
              fontSize={fs}
              family={mf.family}
              weight={900}
              italic
              fill={active > 0 ? palette.white : acc.fill}
              stroke={active > 0 ? palette.royal : acc.stroke}
              strokeRatio={0.16}
            />
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ kickerBar
export type KickerBarProps = {
  main?: string;
  kicker?: string;
  angle?: number;
  banners?: string | string[];
  variant?: "white" | "red" | "yellow" | "glass";
  at?: [number, number];
  size?: number;
  font?: string;
};

export const KickerBar: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as KickerBarProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 6 });
  const mainStr = p.main !== undefined ? String(p.main) : "";
  const kickerStr = p.kicker !== undefined ? String(p.kicker) : "";
  const bannerList = toList(p.banners);
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 64;
  const pf = pickFont(p.font, 900, fonts.sans);

  // Mode B: sequential horizontal-wiping banner strips (e.g. closing CTA sequence)
  if (bannerList.length > 0 && !mainStr) {
    const steps = parseSteps(bannerList, dur, fps);
    let active = 0;
    for (let i = 0; i < steps.length; i++) {
      if (frame >= steps[i].startF) active = i;
    }
    const since = frame - steps[active].startF;
    const wipe = active === 0 && instant ? 1 : easeOutExpo(unit(since / 10));
    const v = p.variant ?? "white";
    const bg = v === "red" ? palette.royal : v === "yellow" ? toneColor.cta : v === "glass" ? "rgba(255,255,255,0.9)" : palette.white;
    const fg = v === "red" ? palette.white : v === "yellow" ? palette.ink : palette.royal;
    const curText = steps[active].text;
    const fs = p.size ?? fitSize(curText, 820, 56, 38, pf.ratio ?? 0.56);

    return (
      <AbsoluteFill style={{ opacity: exit }}>
        <div
          style={{
            position: "absolute",
            left: ax * size.width,
            top,
            translate: "-50% 0",
            padding: "14px 38px 16px",
            borderRadius: 10,
            background: bg,
            boxShadow: "0 12px 30px rgba(0,0,0,0.38)",
            clipPath: revealClip(wipe),
            fontFamily: pf.family,
            fontWeight: 900,
            fontSize: fs,
            letterSpacing: "0.015em",
            color: fg,
            whiteSpace: "nowrap",
          }}
        >
          {curText}
          {wipe < 1 ? (
            <span style={{ position: "absolute", top: 0, bottom: 0, right: `${(1 - wipe) * 100}%`, width: 8, background: fg, opacity: 0.85 }} />
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // Mode A: heavy outlined brand/keyword stamp with a tilted corner kicker typing onto its top-left shoulder
  const mainSize = p.size ?? fitSize(mainStr, 800, 112, 68, pf.ratio ?? 0.56);
  const kickerSize = Math.round(Math.max(34, Math.min(48, mainSize * 0.42)));
  const chars = Array.from(kickerStr);
  const shown = instant ? chars.length : Math.min(chars.length, Math.max(0, Math.floor(frame / 0.85)));
  const stampIn = instant ? 1 : pop(frame, fps, kickerStr ? 4 : 0);

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div style={{ position: "absolute", left: ax * size.width, top, translate: "-50% 0", display: "inline-flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ position: "relative", scale: String(Math.max(0, stampIn)) }}>
          <StrokedSpan text={mainStr} fontSize={mainSize} family={pf.family} weight={900} fill={palette.royal} stroke={palette.white} strokeRatio={0.18} />
          {kickerStr ? (
            <div
              style={{
                position: "absolute",
                left: -28,
                bottom: "100%", // sits on the main word's shoulder, above its ink (the margins of both lines hold the marks)
                rotate: `${p.angle ?? -30}deg`,
                transformOrigin: "left bottom",
              }}
            >
              <StrokedSpan text={chars.slice(0, shown).join("")} fontSize={kickerSize} family={pf.family} weight={800} fill={palette.white} stroke={palette.ink} strokeRatio={0.16} tracking="0" />
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
