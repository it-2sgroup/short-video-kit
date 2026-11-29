// Editorial & agency-grade typography lockups discovered from multi-hook F&B & service Reels (v1.2.0):
//   dualSplit    Two vertical word stacks flanking the speaker's shoulders (center stays 100% open for the face)
//   tripleStack  3-tier mixed-font lockup (tilted corner kicker + bold main + script | pill | hand-drawn oval | red X marks)
//   laurelCrest  Curved SVG arc kicker + bold hero word + script sub-line + symmetrical golden laurel wreath
//   stickyNote   1-2 line statement paired with a swinging pinned Post-it warning/callout note
//   cashRain     Giant zoom-slam cost/revenue headline with 14 3D-tumbling SVG banknotes raining across the frame
import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useVideoConfig } from "remotion";
import { evolvePath } from "@remotion/paths";
import type { Overlay } from "../../project";
import { fonts, frame as size, palette, textShadow, toneColor, zones } from "../../theme";
import { clamp, fitSize, pop, useEnterExit } from "../anim";
import { pickFont } from "../../fonts";
import { FxText, fxFrames, rand, type FxName } from "./Fx";
import { revealClip } from "./primitives";
import { inkMargins } from "./ink";

type Base = { ov: Overlay; dur: number; instant: boolean };

const easeOutExpo = Easing.bezier(0.16, 1, 0.3, 1);
const unit = (v: number) => Math.min(1, Math.max(0, v));

const toList = (v: unknown): string[] => {
  if (Array.isArray(v)) return v.map((x) => String(x).trim()).filter(Boolean);
  if (v === undefined || v === null) return [];
  const s = String(v);
  return (s.includes(" / ") ? s.split(" / ") : s.split(/\s+/)).map((x) => x.trim()).filter(Boolean);
};

const OutlinedWord: React.FC<{
  text: string;
  size: number;
  family: string;
  weight?: number;
  italic?: boolean;
  fill: string;
  stroke: string;
  strokeRatio?: number;
}> = ({ text, size: fs, family, weight = 900, italic, fill, stroke, strokeRatio = 0.16 }) => {
  const base: React.CSSProperties = {
    fontFamily: family,
    fontWeight: weight,
    fontStyle: italic ? "italic" : "normal",
    fontSize: fs,
    lineHeight: 1.08,
    whiteSpace: "nowrap",
    paddingRight: italic ? "0.1em" : undefined,
  };
  const sw = Math.max(3, Math.round(fs * strokeRatio));
  const ink = inkMargins(text, { family, weight, size: fs, italic, lineHeight: 1.08, stroke: sw });
  return (
    <span style={{ position: "relative", display: "inline-block", filter: textShadow, ...ink }}>
      <span aria-hidden style={{ ...base, position: "absolute", inset: 0, color: stroke, WebkitTextStroke: `${sw}px ${stroke}` }}>
        {text}
      </span>
      <span style={{ ...base, position: "relative", color: fill }}>{text}</span>
    </span>
  );
};

// ------------------------------------------------------------------------------------------------ dualSplit
export type DualSplitProps = {
  left: string | string[];
  right: string | string[];
  rightAt?: number;
  badge?: "clapper" | "question" | "none";
  y?: number;
  size?: number;
  font?: string;
};

export const DualSplit: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as DualSplitProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const leftLines = toList(p.left);
  const rightLines = toList(p.right);
  const top = (p.y ?? 0.34) * size.height;
  const pf = pickFont(p.font, 900, fonts.condensed);
  const fs = p.size ?? 58;
  const rightDelayF = Math.round((p.rightAt ?? 0.36) * fps);

  const renderColumn = (lines: string[], baseDelay: number, xFrac: number) => (
    <div
      style={{
        position: "absolute",
        left: xFrac * size.width,
        top,
        translate: "-50% 0",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 4,
      }}
    >
      {lines.map((ln, idx) => {
        const lf = frame - (baseDelay + idx * 2);
        const k = instant && baseDelay === 0 ? 1 : easeOutExpo(unit(lf / 10));
        return (
          <div key={idx} style={{ opacity: k, translate: `0 ${(1 - k) * 20}px`, scale: String(0.86 + 0.14 * k) }}>
            <OutlinedWord text={ln.toUpperCase()} size={fs} family={pf.family} weight={900} fill={palette.white} stroke={palette.ink} strokeRatio={0.16} />
          </div>
        );
      })}
    </div>
  );

  const badgeIn = instant ? 1 : pop(frame, fps, rightDelayF + rightLines.length * 2 + 2);

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      {renderColumn(leftLines, 0, 0.18)}
      {renderColumn(rightLines, rightDelayF, 0.82)}
      {(p.badge ?? "clapper") === "clapper" ? (
        <svg
          viewBox="0 0 64 64"
          width={58}
          height={58}
          style={{
            position: "absolute",
            left: 0.82 * size.width,
            top: top + rightLines.length * (fs * 1.14) + 10,
            translate: "-50% 0",
            scale: String(Math.max(0, badgeIn)),
            filter: "drop-shadow(0 6px 12px rgba(0,0,0,0.45))",
          }}
        >
          <rect x={8} y={22} width={48} height={34} rx={5} fill="#2B303A" stroke={palette.white} strokeWidth={3.5} />
          <path d="M 8 22 L 14 10 L 56 10 L 56 22 Z" fill={palette.white} stroke="#2B303A" strokeWidth={3} />
          <path d="M 20 10 L 15 22 M 34 10 L 29 22 M 48 10 L 43 22" stroke="#2B303A" strokeWidth={4} />
          <polygon points="27,31 27,47 41,39" fill={toneColor.cta} />
        </svg>
      ) : p.badge === "question" ? (
        <div
          style={{
            position: "absolute",
            left: 0.64 * size.width,
            top: top - 28,
            scale: String(Math.max(0, badgeIn)),
            rotate: "12deg",
          }}
        >
          <OutlinedWord text="?" size={132} family={fonts.sans} weight={900} fill={palette.white} stroke={palette.ink} strokeRatio={0.14} />
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ tripleStack
export type TripleStackProps = {
  kicker?: string;
  kickerSide?: "left" | "right" | "center";
  main: string;
  sub?: string;
  subStyle?: "script" | "pill" | "oval" | "cross";
  color?: "white" | "yellow" | "red";
  fx?: FxName;
  at?: [number, number];
  font?: string;
};

export const TripleStack: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as TripleStackProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const kicker = p.kicker !== undefined ? String(p.kicker) : "";
  const mainStr = String(p.main ?? "");
  const subStr = p.sub !== undefined ? String(p.sub) : "";
  const subStyle = p.subStyle ?? "script";
  const fx: FxName = p.fx ?? "softwipe";
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 48;
  const mf = pickFont(p.font, 900, fonts.sans);

  const mainFill = p.color === "yellow" ? toneColor.cta : p.color === "red" ? palette.royal : palette.white;
  const mainStroke = p.color === "red" ? palette.white : palette.ink;
  const mainSize = fitSize(mainStr, 880, 78, 44, mf.ratio ?? 0.56);
  const kickIn = instant ? 1 : easeOutExpo(unit(frame / 9));
  const mainDelay = kicker ? 4 : 0;
  const mainK = instant ? 1 : interpolate(frame, [mainDelay, mainDelay + fxFrames(fx, mainStr)], [0, 1], clamp);
  const subDelay = mainDelay + 7;
  const subIn = instant ? 1 : easeOutExpo(unit((frame - subDelay) / 11));

  const ovalPath = "M 135 6 C 215 4, 268 18, 266 38 C 264 58, 198 68, 128 66 C 52 64, 6 52, 8 34 C 10 15, 68 6, 152 10";
  const ovalDraw = evolvePath(instant ? 1 : easeOutExpo(unit((frame - subDelay - 3) / 12)), ovalPath);

  const kickerSide = p.kickerSide ?? (subStyle === "cross" ? "center" : "left");

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          width: 920,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 4,
        }}
      >
        {kicker ? (
          <div
            style={{
              alignSelf: kickerSide === "left" ? "flex-start" : kickerSide === "right" ? "flex-end" : "center",
              marginLeft: kickerSide === "left" ? 56 : 0,
              marginRight: kickerSide === "right" ? 56 : 0,
              rotate: kickerSide === "left" ? "-12deg" : kickerSide === "right" ? "-6deg" : "0deg",
              opacity: kickIn,
              translate: `0 ${(1 - kickIn) * 14}px`,
            }}
          >
            <OutlinedWord
              text={kicker}
              size={Math.round(Math.max(30, mainSize * 0.48))}
              family={kickerSide === "right" ? fonts.script : mf.family}
              weight={kickerSide === "right" ? 400 : 800}
              fill={kickerSide === "center" ? palette.white : toneColor.cta}
              stroke={palette.ink}
              strokeRatio={0.16}
            />
          </div>
        ) : null}

        <div style={{ position: "relative" }}>
          <FxText
            text={mainStr}
            fx={fx}
            frame={Math.max(0, frame - mainDelay)}
            fps={fps}
            size={mainSize}
            family={mf.family}
            weight={900}
            fill={mainFill}
            stroke={mainStroke}
            width={0.16}
            shadow={textShadow}
            k={mainK}
            x={0}
          />
          {subStyle === "cross" ? (
            <>
              {[
                // beside the line, centred on it: a corner mark would collide with a kicker on that side
                { lx: -58, ty: "calc(50% - 21px)", d: subDelay },
                { lx: "calc(100% + 16px)", ty: "calc(50% - 21px)", d: subDelay + 3 },
              ].map((pos, idx) => {
                const ck = instant ? 1 : pop(frame, fps, pos.d);
                return (
                  <svg
                    key={idx}
                    viewBox="0 0 44 44"
                    width={42}
                    height={42}
                    style={{ position: "absolute", left: pos.lx, top: pos.ty, scale: String(Math.max(0, ck)), filter: "drop-shadow(0 4px 8px rgba(0,0,0,0.45))" }}
                  >
                    <path d="M 8 8 L 36 36 M 36 8 L 8 36" stroke={palette.white} strokeWidth={11} strokeLinecap="round" />
                    <path d="M 8 8 L 36 36 M 36 8 L 8 36" stroke={palette.royal} strokeWidth={7} strokeLinecap="round" />
                  </svg>
                );
              })}
            </>
          ) : null}
        </div>

        {subStr ? (
          subStyle === "pill" ? (
            <div
              style={{
                marginTop: 4,
                padding: "8px 34px 10px",
                borderRadius: 14,
                background: palette.white,
                boxShadow: "0 10px 26px rgba(0,0,0,0.38)",
                clipPath: revealClip(subIn, "center"),
              }}
            >
              <OutlinedWord text={subStr} size={Math.round(Math.max(38, mainSize * 0.68))} family={mf.family} weight={900} fill="#9EE627" stroke={palette.ink} strokeRatio={0.15} />
            </div>
          ) : subStyle === "oval" ? (
            <div style={{ position: "relative", marginTop: 2, padding: "6px 34px", opacity: subIn }}>
              <OutlinedWord text={subStr} size={Math.round(Math.max(40, mainSize * 0.66))} family={mf.family} weight={800} italic fill="#A6F030" stroke={palette.ink} strokeRatio={0.15} />
              <svg viewBox="0 0 274 72" preserveAspectRatio="none" style={{ position: "absolute", inset: "-6px -12px", width: "calc(100% + 24px)", height: "calc(100% + 12px)", overflow: "visible", pointerEvents: "none" }}>
                <path d={ovalPath} fill="none" stroke={palette.royal} strokeWidth={6} strokeLinecap="round" strokeDasharray={ovalDraw.strokeDasharray} strokeDashoffset={ovalDraw.strokeDashoffset} />
              </svg>
            </div>
          ) : (
            <div
              style={{
                marginTop: -4,
                opacity: subIn,
                clipPath: revealClip(subIn),
              }}
            >
              <OutlinedWord
                text={subStr}
                size={Math.round(Math.max(44, mainSize * 0.74))}
                family={fonts.script}
                weight={400}
                fill={subStyle === "cross" ? "#8EE53F" : "#C6F52E"}
                stroke={palette.ink}
                strokeRatio={0.13}
              />
            </div>
          )
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ laurelCrest
export type LaurelCrestProps = {
  topArc?: string;
  main: string;
  sub?: string;
  wreath?: boolean | number;
  color?: "white" | "red" | "yellow";
  at?: [number, number];
  font?: string;
};

const LaurelBranch: React.FC<{ flip?: boolean; progress: number }> = ({ flip, progress }) => (
  <svg
    viewBox="0 0 80 150"
    width={74}
    height={138}
    style={{
      transform: `${flip ? "scaleX(-1) " : ""}rotate(${(1 - progress) * -22}deg)`,
      opacity: progress,
      filter: "drop-shadow(0 6px 12px rgba(0,0,0,0.4))",
      overflow: "visible",
    }}
  >
    <path d="M 64 138 C 24 108, 16 58, 48 14" fill="none" stroke="#F6D365" strokeWidth={4} strokeLinecap="round" />
    {[
      { x: 48, y: 120, r: -35 },
      { x: 33, y: 96, r: -20 },
      { x: 27, y: 70, r: -4 },
      { x: 32, y: 44, r: 16 },
      { x: 46, y: 20, r: 34 },
    ].map((lf, idx) => (
      <ellipse key={idx} cx={lf.x} cy={lf.y} rx={14} ry={6.5} transform={`rotate(${lf.r} ${lf.x} ${lf.y})`} fill="#FFE07D" stroke="#B7791F" strokeWidth={1.5} />
    ))}
  </svg>
);

export const LaurelCrest: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as LaurelCrestProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const arcStr = p.topArc !== undefined ? String(p.topArc) : "";
  const mainStr = String(p.main ?? "");
  const subStr = p.sub !== undefined ? String(p.sub) : "";
  const showWreath = p.wreath === undefined ? true : Boolean(p.wreath) && p.wreath !== 0;
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 44;
  const mf = pickFont(p.font, 900, fonts.sans);

  const mainSize = fitSize(mainStr, 620, 98, 62, mf.ratio ?? 0.56);
  const mainFill = p.color === "red" ? palette.royal : p.color === "yellow" ? toneColor.cta : palette.white;
  const mainStroke = p.color === "red" ? palette.white : palette.ink;

  const mainIn = instant ? 1 : pop(frame, fps, 0);
  const wreathIn = instant ? 1 : easeOutExpo(unit((frame - 3) / 13));
  const subIn = instant ? 1 : easeOutExpo(unit((frame - 6) / 12));
  const arcId = `lcArc-${Math.round(ov.start * 100)}`;

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div
        style={{
          position: "absolute",
          left: ax * size.width,
          top,
          translate: "-50% 0",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          gap: 10,
        }}
      >
        {showWreath ? <LaurelBranch progress={wreathIn} /> : null}
        <div style={{ position: "relative", display: "flex", flexDirection: "column", alignItems: "center" }}>
          {arcStr ? (
            <svg viewBox="0 0 320 90" width={300} height={84} style={{ position: "absolute", left: -78, top: -48, overflow: "visible", opacity: wreathIn }}>
              <defs>
                <path id={arcId} d="M 24 78 Q 92 8 220 26" />
              </defs>
              <text fontFamily={mf.family} fontWeight={800} fontSize={26} fill={palette.white} stroke={palette.ink} strokeWidth={6} paintOrder="stroke" letterSpacing="0.06em">
                <textPath href={`#${arcId}`} startOffset="8%">
                  {arcStr.toUpperCase()}
                </textPath>
              </text>
            </svg>
          ) : null}
          <div style={{ scale: String(Math.max(0, mainIn)) }}>
            <OutlinedWord text={mainStr} size={mainSize} family={mf.family} weight={900} fill={mainFill} stroke={mainStroke} strokeRatio={0.17} />
          </div>
          {subStr ? (
            <div style={{ marginTop: -8, opacity: subIn, translate: `0 ${(1 - subIn) * 16}px` }}>
              <OutlinedWord
                text={subStr}
                size={Math.round(Math.max(40, mainSize * 0.54))}
                family={showWreath ? fonts.script : mf.family}
                weight={showWreath ? 400 : 900}
                italic={!showWreath}
                fill={showWreath ? toneColor.cta : palette.white}
                stroke={palette.ink}
                strokeRatio={0.14}
              />
            </div>
          ) : null}
        </div>
        {showWreath ? <LaurelBranch flip progress={wreathIn} /> : null}
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ stickyNote
export type StickyNoteProps = {
  lead?: string;
  emph: string;
  note?: string;
  noteColor?: "coral" | "yellow";
  at?: [number, number];
  font?: string;
};

export const StickyNote: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as StickyNoteProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const leadStr = p.lead !== undefined ? String(p.lead) : "";
  const emphStr = String(p.emph ?? "");
  const noteStr = String(p.note ?? "IMPORTANT");
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 42;
  const mf = pickFont(p.font, 900, fonts.sans);

  const emphSize = fitSize(emphStr, 780, 66, 42, mf.ratio ?? 0.56);
  const textIn = instant ? 1 : easeOutExpo(unit(frame / 10));
  const emphIn = instant ? 1 : easeOutExpo(unit((frame - 4) / 11));
  const noteIn = instant ? 1 : spring({ frame: Math.max(0, frame - 7), fps, config: { damping: 9, stiffness: 180, mass: 0.7 } });
  const sway = Math.sin(frame / 7) * 3.5;
  const bg = p.noteColor === "yellow" ? "#FFE066" : "#FF7A6B";
  const fg = p.noteColor === "yellow" ? "#5C3D00" : "#5E0B0B";

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      <div style={{ position: "absolute", left: ax * size.width, top, translate: "-50% 0", width: 880, display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
        {leadStr ? (
          <div style={{ opacity: textIn, translate: `0 ${(1 - textIn) * 14}px` }}>
            <OutlinedWord text={leadStr} size={Math.round(emphSize * 0.68)} family={mf.family} weight={800} fill={palette.white} stroke={palette.ink} strokeRatio={0.16} />
          </div>
        ) : null}
        <div style={{ opacity: emphIn, clipPath: revealClip(emphIn) }}>
          <OutlinedWord text={emphStr} size={emphSize} family={mf.family} weight={900} fill={toneColor.cta} stroke={palette.ink} strokeRatio={0.16} />
        </div>
        <div
          style={{
            alignSelf: "flex-end",
            marginRight: 52,
            marginTop: 8,
            width: 158,
            height: 146,
            background: bg,
            borderRadius: "4px 4px 22px 4px",
            boxShadow: "0 14px 26px rgba(0,0,0,0.38)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 12,
            transformOrigin: "50% 8%",
            scale: String(Math.max(0, noteIn)),
            rotate: `${-5 + sway}deg`,
            position: "relative",
          }}
        >
          {/* Red push-pin on top */}
          <div style={{ position: "absolute", top: 8, left: "50%", translate: "-50% 0", width: 18, height: 18, borderRadius: "50%", background: "#D91E2A", boxShadow: "0 3px 5px rgba(0,0,0,0.35)" }} />
          <span style={{ fontFamily: fonts.condensed, fontWeight: 900, fontSize: 28, color: fg, textAlign: "center", lineHeight: 1.05, letterSpacing: "0.02em" }}>
            {noteStr}
          </span>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------------------------------------ cashRain
export type CashRainProps = {
  text: string;
  lead?: string;
  bills?: number;
  color?: "red" | "yellow" | "green";
  at?: [number, number];
  font?: string;
};

export const CashRain: React.FC<Base> = ({ ov, dur, instant }) => {
  const { fps } = useVideoConfig();
  const p = (ov.props ?? {}) as CashRainProps;
  const { frame, exit } = useEnterExit(dur, { instant, exit: 7 });
  const mainStr = String(p.text ?? "");
  const leadStr = p.lead !== undefined ? String(p.lead) : "";
  const count = Math.min(20, Math.max(6, Number(p.bills ?? 14)));
  const [ax, ay] = p.at ?? [0.5, 0.0];
  const top = p.at ? ay * size.height : zones[ov.zone ?? "top"] + 58;
  const mf = pickFont(p.font, 900, fonts.sans);
  const fs = fitSize(mainStr, 880, 78, 46, mf.ratio ?? 0.56);
  const fill = p.color === "yellow" ? toneColor.cta : p.color === "green" ? "#38E57D" : palette.royal;
  const stroke = p.color === "red" ? palette.white : palette.ink;
  const slamK = instant ? 1 : interpolate(frame, [0, fxFrames("zoomslam", mainStr)], [0, 1], clamp);

  return (
    <AbsoluteFill style={{ opacity: exit }}>
      {/* Falling 3D banknotes positioned toward the upper half and side gutters so a centre speaker stays visible */}
      {Array.from({ length: count }, (_, i) => {
        const side = i % 2 === 0 ? 0.08 + rand(i, 1) * 0.24 : 0.68 + rand(i, 1) * 0.24;
        const startFrame = Math.round(rand(i, 2) * 10);
        const speed = 13 + rand(i, 3) * 9;
        const localF = frame - startFrame;
        if (localF < 0) return null;
        const yPx = -90 + localF * speed;
        if (yPx > 1280) return null;
        const driftX = Math.sin(localF / 7 + i) * 34;
        const rotZ = (rand(i, 4) - 0.5) * 80 + localF * (i % 2 === 0 ? 3.2 : -2.8);
        const rotX = Math.sin(localF / 5 + i * 1.7) * 55;
        const billScale = 0.72 + rand(i, 5) * 0.48;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: side * size.width + driftX,
              top: yPx,
              transform: `perspective(500px) rotateZ(${rotZ}deg) rotateX(${rotX}deg) scale(${billScale})`,
              opacity: Math.min(1, localF / 4) * Math.max(0, 1 - Math.max(0, yPx - 980) / 300),
              filter: "drop-shadow(0 8px 14px rgba(0,0,0,0.35))",
              pointerEvents: "none",
            }}
          >
            <svg viewBox="0 0 140 68" width={132} height={64}>
              <rect x={3} y={3} width={134} height={62} rx={6} fill="#DCEFE2" stroke="#2D5A3C" strokeWidth={4} />
              <rect x={11} y={11} width={118} height={46} rx={3} fill="none" stroke="#4D8B63" strokeWidth={2.5} />
              <ellipse cx={70} cy={34} rx={20} ry={17} fill="#88C49C" stroke="#2D5A3C" strokeWidth={2.5} />
              <text x={24} y={28} fontFamily={fonts.condensed} fontWeight={900} fontSize={15} fill="#2D5A3C">
                100
              </text>
              <text x={102} y={52} fontFamily={fonts.condensed} fontWeight={900} fontSize={15} fill="#2D5A3C">
                100
              </text>
            </svg>
          </div>
        );
      })}
      <div style={{ position: "absolute", left: ax * size.width, top, translate: "-50% 0", width: 920, display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
        {leadStr ? (
          <OutlinedWord text={leadStr} size={Math.round(fs * 0.56)} family={mf.family} weight={800} fill={palette.white} stroke={palette.ink} />
        ) : null}
        <FxText text={mainStr} fx="zoomslam" frame={frame} fps={fps} size={fs} family={mf.family} weight={900} fill={fill} stroke={stroke} width={0.17} shadow={textShadow} k={slamK} x={0} />
      </div>
    </AbsoluteFill>
  );
};
