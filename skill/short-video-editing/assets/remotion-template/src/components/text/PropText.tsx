// 2.5D Prop-Depth & Micro-Infographic Typography (`propText`).
// Pairs on-screen words with licence-clean, frame-deterministic SVG props and micro-infographics:
//   depth="behind"  Huge heavy outlined letters sit BEHIND a foreground illustrated prop (2.5D depth without a video matte)
//   depth="above"   Animated micro-infographic (self-drawing trend chart, upload pill, flapping banknote, spinning coin) above the text
//   depth="left" | "right"  Prop sits beside a 1- or 2-line text lockup
//   depth="badge"   Expanding rounded white badge (e.g. map pin pill, or big metric + horizontal ribbon bar)
import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useVideoConfig } from "remotion";
import { evolvePath } from "@remotion/paths";
import type { Overlay } from "../../project";
import { fonts, frame as size, palette, textShadow, toneColor, zones } from "../../theme";
import { clamp, fitSize, pop, useEnterExit } from "../anim";
import { pickFont } from "../../fonts";
import { FxText, fxFrames, type FxName } from "./Fx";
import { revealClip } from "./primitives";

type Base = { ov: Overlay; dur: number; instant: boolean };

export type PropKind =
  | "coin"
  | "cash"
  | "plate"
  | "product"
  | "bag"
  | "camera"
  | "growth"
  | "upload"
  | "levelup"
  | "pinPill"
  | "store"
  | "ribbon"
  | "coffee"
  | "vnMap";

export type PropTextProps = {
  text: string;
  lead?: string;
  sub?: string;
  prop?: PropKind;
  depth?: "behind" | "above" | "left" | "right" | "badge";
  color?: "yellow" | "red" | "green" | "sky" | "orange" | "white";
  fx?: FxName;
  puff?: boolean | number;
  at?: [number, number];
  size?: number;
  font?: string;
};

const easeOutExpo = Easing.bezier(0.16, 1, 0.3, 1);
const unit = (v: number) => Math.min(1, Math.max(0, v));

const colorPair = (c?: string): { fill: string; stroke: string } => {
  switch (c) {
    case "red":
      return { fill: palette.royal, stroke: palette.white };
    case "green":
      return { fill: "#38DA79", stroke: palette.ink };
    case "sky":
      return { fill: "#70C4FF", stroke: palette.ink };
    case "orange":
      return { fill: "#FFA033", stroke: palette.ink };
    case "white":
      return { fill: palette.white, stroke: palette.ink };
    case "yellow":
    default:
      return { fill: toneColor.cta, stroke: palette.ink };
  }
};

// Pure-SVG animated prop artwork (viewBox 0 0 160 140), deterministic on `frame`.
const VectorProp: React.FC<{ kind: PropKind; frame: number; k: number }> = ({ kind, frame, k }) => {
  const bob = Math.sin(frame / 7) * 3.5;
  const wing = Math.sin(frame / 3.2) * 16;
  const trendPath = "M 18 108 L 54 78 L 84 90 L 136 32";
  const trendDraw = evolvePath(easeOutExpo(unit(frame / 16)), trendPath);
  const arrowShow = unit((frame - 12) / 5);

  return (
    <svg
      viewBox="0 0 160 140"
      width={156}
      height={136}
      style={{
        scale: String(Math.max(0, k)),
        translate: `0 ${bob}px`,
        filter: "drop-shadow(0 12px 20px rgba(0,0,0,0.42))",
        overflow: "visible",
      }}
    >
      {kind === "plate" ? (
        <g>
          <ellipse cx={80} cy={82} rx={64} ry={46} fill="#FFFFFF" stroke="#D9E2EC" strokeWidth={5} />
          <ellipse cx={80} cy={80} rx={52} ry={36} fill="#8C2D19" />
          {/* Noodles, greens, egg, garnish */}
          <path d="M 42 78 Q 65 56 88 78 T 118 76" fill="none" stroke="#FFD166" strokeWidth={7} strokeLinecap="round" />
          <path d="M 46 88 Q 72 68 96 88 T 114 86" fill="none" stroke="#F4A261" strokeWidth={6} strokeLinecap="round" />
          <circle cx={64} cy={70} r={13} fill="#FFFFFF" />
          <circle cx={64} cy={70} r={7} fill="#FF9F1C" />
          <circle cx={98} cy={68} r={9} fill="#4CB944" />
          <circle cx={106} cy={82} r={8} fill="#E63946" />
          {/* Rising steam wisps */}
          {[-22, 0, 22].map((dx, i) => {
            const lift = ((frame + i * 8) % 26) / 26;
            return (
              <path
                key={i}
                d={`M ${80 + dx} ${42 - lift * 18} Q ${74 + dx} ${28 - lift * 18} ${82 + dx} ${16 - lift * 18}`}
                fill="none"
                stroke="rgba(255,255,255,0.78)"
                strokeWidth={4}
                strokeLinecap="round"
                opacity={Math.sin(lift * Math.PI)}
              />
            );
          })}
        </g>
      ) : kind === "product" ? (
        <g>
          {/* Pink dropper bottle + mint tube + sparkles */}
          <rect x={36} y={48} width={40} height={68} rx={12} fill="#FF7AA2" stroke="#FFFFFF" strokeWidth={4} />
          <rect x={48} y={32} width={16} height={18} rx={4} fill="#FFE5EC" stroke="#FFFFFF" strokeWidth={3} />
          <rect x={44} y={66} width={24} height={28} rx={4} fill="rgba(255,255,255,0.85)" />
          <path d="M 84 36 L 122 36 L 116 106 L 90 106 Z" fill="#7CE0D3" stroke="#FFFFFF" strokeWidth={4} strokeLinejoin="round" />
          <rect x={92} y={106} width={22} height={12} rx={3} fill="#FFFFFF" />
          <path d="M 26 36 L 30 46 L 40 50 L 30 54 L 26 64 L 22 54 L 12 50 L 22 46 Z" fill="#FFD23F" />
          <path d="M 134 26 L 137 33 L 144 36 L 137 39 L 134 46 L 131 39 L 124 36 L 131 33 Z" fill="#FFD23F" />
        </g>
      ) : kind === "bag" ? (
        <g>
          <path d="M 56 48 C 56 22, 104 22, 104 48" fill="none" stroke="#FFFFFF" strokeWidth={7} strokeLinecap="round" />
          <path d="M 38 46 L 122 46 L 130 120 L 30 120 Z" fill="#FF9F1C" stroke="#FFFFFF" strokeWidth={5} strokeLinejoin="round" />
          <path d="M 52 54 L 114 54 L 120 112 L 46 112 Z" fill="#FFB703" />
          <circle cx={62} cy={58} r={5} fill="#FFFFFF" />
          <circle cx={98} cy={58} r={5} fill="#FFFFFF" />
        </g>
      ) : kind === "camera" ? (
        <g>
          <rect x={28} y={48} width={82} height={58} rx={12} fill="#3B4252" stroke="#FFFFFF" strokeWidth={5} />
          <path d="M 110 64 L 138 48 L 138 106 L 110 90 Z" fill="#4C566A" stroke="#FFFFFF" strokeWidth={5} strokeLinejoin="round" />
          <circle cx={52} cy={34} r={16} fill="#4C566A" stroke="#FFFFFF" strokeWidth={4} />
          <circle cx={86} cy={34} r={16} fill="#4C566A" stroke="#FFFFFF" strokeWidth={4} />
          <circle cx={46} cy={66} r={6} fill={Math.floor(frame / 8) % 2 === 0 ? "#FF3B30" : "#7A1C18"} />
        </g>
      ) : kind === "cash" ? (
        <g>
          {/* Left & right flapping wings + green banknote */}
          <g transform={`rotate(${wing} 48 68)`}>
            <path d="M 48 68 C 18 42, 8 58, 24 76 C 12 84, 24 96, 48 82 Z" fill="#FFFFFF" stroke="#CBD5E1" strokeWidth={3} />
          </g>
          <g transform={`rotate(${-wing} 112 68)`}>
            <path d="M 112 68 C 142 42, 152 58, 136 76 C 148 84, 136 96, 112 82 Z" fill="#FFFFFF" stroke="#CBD5E1" strokeWidth={3} />
          </g>
          <rect x={42} y={48} width={76} height={46} rx={8} fill="#2EC466" stroke="#FFFFFF" strokeWidth={4} transform="rotate(-8 80 71)" />
          <circle cx={80} cy={71} r={13} fill="#A3F7BF" />
        </g>
      ) : kind === "growth" ? (
        <g>
          <path d={trendPath} fill="none" stroke={palette.ink} strokeWidth={15} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={trendDraw.strokeDasharray} strokeDashoffset={trendDraw.strokeDashoffset} />
          <path d={trendPath} fill="none" stroke="#38E57D" strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={trendDraw.strokeDasharray} strokeDashoffset={trendDraw.strokeDashoffset} />
          <path d="M 112 30 L 138 30 L 138 56" fill="none" stroke="#38E57D" strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" opacity={arrowShow} />
        </g>
      ) : kind === "upload" ? (
        <g>
          <rect x={12} y={42} width={136} height={54} rx={27} fill="rgba(240,244,248,0.94)" stroke="#FFFFFF" strokeWidth={4} />
          <text x={66} y={76} textAnchor="middle" fontFamily={fonts.sans} fontWeight={900} fontSize={22} fill="#334155">
            UPLOAD
          </text>
          <circle cx={122} cy={69} r={17} fill={palette.royal} />
          <path d="M 122 78 L 122 60 M 114 67 L 122 59 L 130 67" fill="none" stroke="#FFFFFF" strokeWidth={4.5} strokeLinecap="round" strokeLinejoin="round" />
        </g>
      ) : kind === "levelup" ? (
        <g>
          <path d="M 80 18 L 108 50 L 92 50 L 92 86 L 68 86 L 68 50 L 52 50 Z" fill="#FF7A1A" stroke="#FFFFFF" strokeWidth={4} strokeLinejoin="round" />
          <text x={80} y={114} textAnchor="middle" fontFamily={fonts.condensed} fontWeight={900} fontSize={28} fill="#FF7A1A" stroke="#FFFFFF" strokeWidth={5} paintOrder="stroke">
            LEVEL UP
          </text>
        </g>
      ) : kind === "store" ? (
        <g>
          <rect x={26} y={44} width={108} height={74} rx={10} fill="#FFF8EB" stroke={palette.ink} strokeWidth={4} />
          <path d="M 20 46 L 34 22 L 126 22 L 140 46 Z" fill={palette.royal} stroke="#FFFFFF" strokeWidth={4} strokeLinejoin="round" />
          <rect x={64} y={74} width={32} height={44} rx={4} fill="#38BDF8" />
          <circle cx={46} cy={82} r={10} fill="#FB7185" />
          <circle cx={114} cy={82} r={10} fill="#FBBF24" />
        </g>
      ) : kind === "coffee" ? (
        <g>
          {/* Takeaway iced/hot cafe cup with dome lid, sleeve, and green straw */}
          <path d="M 86 14 L 98 44" stroke="#2EC466" strokeWidth={7} strokeLinecap="round" />
          <path d="M 50 48 C 50 26, 110 26, 110 48 Z" fill="rgba(255,255,255,0.9)" stroke="#FFFFFF" strokeWidth={4} />
          <path d="M 46 48 L 114 48 L 104 122 L 56 122 Z" fill="#F4EFE6" stroke="#FFFFFF" strokeWidth={4.5} strokeLinejoin="round" />
          <path d="M 50 68 L 110 68 L 107 96 L 53 96 Z" fill="#A46B3E" />
          <circle cx={80} cy={82} r={9} fill="#FFF3D6" />
        </g>
      ) : kind === "vnMap" ? (
        <g>
          {/* Stylized S-curve silhouette map with pulsing region pin + archipelago dots */}
          <path
            d="M 62 14 L 88 18 L 94 32 L 76 46 L 96 68 L 104 88 L 90 112 L 68 126 L 62 110 L 82 92 L 78 68 L 60 44 Z"
            fill="#BCE784"
            stroke="#FFFFFF"
            strokeWidth={4}
            strokeLinejoin="round"
          />
          <circle cx={116} cy={70} r={4} fill="#BCE784" stroke="#FFFFFF" strokeWidth={2} />
          <circle cx={118} cy={98} r={4} fill="#BCE784" stroke="#FFFFFF" strokeWidth={2} />
          <circle cx={90} cy={68} r={8 + Math.sin(frame / 4) * 2.5} fill="rgba(228,38,43,0.35)" />
          <circle cx={90} cy={68} r={5.5} fill={palette.royal} stroke="#FFFFFF" strokeWidth={2.5} />
        </g>
      ) : (
        <g>
          <circle cx={80} cy={74} r={44} fill="#D98A00" />
          <circle cx={80} cy={68} r={44} fill="#FFD43B" stroke="#FFF6BF" strokeWidth={5} />
          <circle cx={80} cy={68} r={32} fill="none" stroke="#D98A00" strokeWidth={3.5} strokeDasharray="7 5" />
          <text x={80} y={82} textAnchor="middle" fontFamily={fonts.sans} fontWeight={900} fontSize={42} fill="#9C5D00">
            $
          </text>
        </g>
      )}
    </svg>
  );
};

export const PropText: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as PropTextProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const prop: PropKind = p.prop ?? "coin";
  const depth = p.depth ?? (prop === "pinPill" || prop === "ribbon" ? "badge" : "above");
  const mainStr = String(p.text ?? "");
  const leadStr = p.lead !== undefined ? String(p.lead) : "";
  const subStr = p.sub !== undefined ? String(p.sub) : "";
  const acc = colorPair(p.color);
  const mf = pickFont(p.font, 900, fonts.sans);
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 44;

  // Badge modes: expanding location pill (`pinPill`) or big metric + horizontal ribbon bar (`ribbon`)
  if (prop === "pinPill") {
    const pinK = instant ? 1 : pop(frame, fps, 0);
    const open = instant ? 1 : easeOutExpo(unit((frame - 3) / 12));
    const fs = p.size ?? fitSize(mainStr, 620, 48, 36, mf.ratio ?? 0.56);
    return (
      <AbsoluteFill style={{ opacity: exit }}>
        <div
          style={{
            position: "absolute",
            left: ax * size.width,
            top,
            translate: "-50% 0",
            display: "inline-flex",
            alignItems: "center",
            gap: 14,
            padding: "12px 32px 14px 24px",
            borderRadius: 20,
            background: palette.white,
            boxShadow: "0 14px 32px rgba(0,0,0,0.34)",
            clipPath: revealClip(open),
          }}
        >
          <svg viewBox="0 0 40 48" width={36} height={42} style={{ scale: String(Math.max(0, pinK)) }}>
            <path d="M20 2 C10 2 2 10 2 20 C2 33 20 46 20 46 C20 46 38 33 38 20 C38 10 30 2 20 2 Z" fill={palette.royal} />
            <circle cx={20} cy={19} r={7} fill={palette.white} />
          </svg>
          <span style={{ fontFamily: mf.family, fontWeight: 900, fontSize: fs, color: palette.royal, whiteSpace: "nowrap" }}>{mainStr}</span>
        </div>
      </AbsoluteFill>
    );
  }

  if (prop === "ribbon") {
    const numK = instant ? 1 : pop(frame, fps, 0);
    const ribWipe = instant ? 1 : easeOutExpo(unit((frame - 6) / 12));
    const numSize = p.size ?? fitSize(mainStr, 720, 128, 76, 0.56);
    return (
      <AbsoluteFill style={{ opacity: exit }}>
        <div style={{ position: "absolute", left: ax * size.width, top, translate: "-50% 0", display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
          <div style={{ scale: String(Math.max(0, numK)) }}>
            <FxText text={mainStr} fx="popword" frame={frame} fps={fps} size={numSize} family={mf.family} weight={900} fill={palette.royal} stroke={palette.white} width={0.18} shadow={textShadow} k={instant ? 1 : unit(frame / 12)} x={0} />
          </div>
          {subStr ? (
            <div
              style={{
                padding: "6px 28px 8px",
                borderRadius: 10,
                background: palette.white,
                boxShadow: "0 8px 20px rgba(0,0,0,0.28)",
                clipPath: revealClip(ribWipe),
                fontFamily: mf.family,
                fontWeight: 800,
                fontStyle: "italic",
                fontSize: Math.round(Math.max(34, numSize * 0.34)),
                color: palette.ink,
                whiteSpace: "nowrap",
              }}
            >
              {subStr}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // Stacked hero prop + big heavy headline (`depth="behind"` kept as a non-occluding hero stack so icons never cover glyphs)
  if (depth === "behind") {
    const fs = p.size ?? fitSize(mainStr, 900, 118, 68, mf.ratio ?? 0.58);
    const textIn = instant ? 1 : spring({ frame: Math.max(0, frame - 2), fps, config: { damping: 12, stiffness: 190, mass: 0.7 } });
    const propIn = instant ? 1 : pop(frame, fps, 0);
    const subIn = instant ? 1 : easeOutExpo(unit((frame - 6) / 10));
    return (
      <AbsoluteFill style={{ opacity: exit }}>
        <div style={{ position: "absolute", left: ax * size.width, top, translate: "-50% 0", width: 960, display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center", gap: 2 }}>
          <div style={{ position: "relative" }}>
            <VectorProp kind={prop} frame={frame} k={propIn} />
          </div>
          {leadStr ? (
            <FxText text={leadStr} fx="rise" frame={frame} fps={fps} size={Math.round(Math.max(34, fs * 0.44))} family={fonts.accent} weight={700} fill={palette.white} stroke={palette.ink} width={0.14} shadow={textShadow} k={instant ? 1 : unit(frame / 9)} x={0} />
          ) : null}
          <div style={{ position: "relative", scale: String(Math.max(0, textIn)), translate: `0 ${(1 - textIn) * 20}px` }}>
            <FxText text={mainStr} fx={p.fx ?? "rise"} frame={frame} fps={fps} size={fs} family={mf.family} weight={900} fill={acc.fill} stroke={acc.stroke} width={0.17} shadow={textShadow} k={1} x={0} />
          </div>
          {subStr ? (
            <div style={{ opacity: subIn, translate: `0 ${(1 - subIn) * 14}px` }}>
              <FxText text={subStr} fx="rise" frame={Math.max(0, frame - 5)} fps={fps} size={Math.round(Math.max(34, fs * 0.42))} family={fonts.accent} weight={700} fill={palette.white} stroke={palette.ink} width={0.14} shadow={textShadow} k={subIn} x={0} />
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // Paired `above`, `left`, or `right` layouts with optional hand-drawn puff rays on entrance
  const fx: FxName = p.fx ?? "softwipe";
  const fs = p.size ?? fitSize(mainStr, depth === "above" ? 880 : 700, 82, 46, mf.ratio ?? 0.56);
  const k = instant ? 1 : interpolate(frame, [3, 3 + fxFrames(fx, mainStr)], [0, 1], clamp);
  const propK = instant ? 1 : pop(frame, fps, 0);
  const showPuff = Boolean(p.puff) && frame < 12 && !instant;
  const puffP = unit(frame / 11);

  const textCol = (
    <div style={{ display: "flex", flexDirection: "column", alignItems: depth === "left" ? "flex-start" : depth === "right" ? "flex-end" : "center", gap: 2 }}>
      {leadStr ? (
        <FxText text={leadStr} fx="rise" frame={frame} fps={fps} size={Math.round(Math.max(34, fs * 0.54))} family={fonts.accent} weight={700} fill={palette.white} stroke={palette.ink} width={0.14} shadow={textShadow} k={instant ? 1 : unit(frame / 9)} x={0} />
      ) : null}
      <FxText text={mainStr} fx={fx} frame={Math.max(0, frame - 3)} fps={fps} size={fs} family={mf.family} weight={900} fill={acc.fill} stroke={acc.stroke} width={0.16} shadow={textShadow} k={k} x={0} />
    </div>
  );

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          display: "flex",
          flexDirection: depth === "above" ? "column" : depth === "right" ? "row-reverse" : "row",
          alignItems: "center",
          justifyContent: "center",
          gap: depth === "above" ? 2 : 16,
          maxWidth: 940,
        }}
      >
        <div style={{ position: "relative" }}>
          <VectorProp kind={prop} frame={frame} k={propK} />
          {showPuff ? (
            <svg viewBox="-60 -60 120 120" width={180} height={180} style={{ position: "absolute", left: -12, top: -22, pointerEvents: "none", opacity: 1 - puffP }}>
              {[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => (
                <line
                  key={deg}
                  x1={0}
                  y1={-22 - puffP * 18}
                  x2={0}
                  y2={-36 - puffP * 26}
                  stroke={palette.white}
                  strokeWidth={5}
                  strokeLinecap="round"
                  transform={`rotate(${deg})`}
                />
              ))}
            </svg>
          ) : null}
        </div>
        {textCol}
      </div>
    </AbsoluteFill>
  );
};
