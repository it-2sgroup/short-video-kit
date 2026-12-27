"""On-screen text of a batch video (batch.py) as one .ass file: karaoke captions below, short role texts (hook, promise, proof...) above.
Not a script: `batch.py text` builds the specs, `batch.py render` writes the .ass and burns it in. How to write texts.json: references/batch.md.

Sizes are in "em" = pixels of the letters on a 1080x1920 frame. libass takes the height of the character cell instead, so every size is
multiplied by the font's `cell` (Segoe UI 1.33, Arial 1.0). Widths come from the font file itself (`Font`), not from an imaging library.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

W, H, FRAME = 1080, 1920, 1 / 30
INK = "#141414"


# ---------------------------------------------------------------- font metrics
class Font:
    """Advance widths of a TrueType/OpenType font: `width(text, em)`. No kerning (under 1 % on the sentences it was compared on)."""

    def __init__(self, path: str | Path):
        d = Path(path).read_bytes()
        base = struct.unpack(">I", d[12:16])[0] if d[:4] == b"ttcf" else 0
        n = struct.unpack(">H", d[base + 4:base + 6])[0]
        tab = {}
        for i in range(n):
            tag, _, off, _ = struct.unpack(">4sIII", d[base + 12 + 16 * i:base + 28 + 16 * i])
            tab[tag] = off
        self.upem = struct.unpack(">H", d[tab[b"head"] + 18:tab[b"head"] + 20])[0]
        count = struct.unpack(">H", d[tab[b"hhea"] + 34:tab[b"hhea"] + 36])[0]
        self.adv = [struct.unpack(">H", d[tab[b"hmtx"] + 4 * i:tab[b"hmtx"] + 4 * i + 2])[0] for i in range(count)]
        self.map = self._cmap(d, tab[b"cmap"])

    @staticmethod
    def _cmap(d: bytes, at: int) -> dict[int, int]:
        out: dict[int, int] = {}
        for i in range(struct.unpack(">H", d[at + 2:at + 4])[0]):
            platform, _, off = struct.unpack(">HHI", d[at + 4 + 8 * i:at + 12 + 8 * i])
            p = at + off
            fmt = struct.unpack(">H", d[p:p + 2])[0]
            if platform not in (0, 3) or fmt != 4:
                continue
            seg = struct.unpack(">H", d[p + 6:p + 8])[0] // 2
            col = [struct.unpack(f">{seg}H", d[p + s:p + s + 2 * seg]) for s in (14, 16 + 2 * seg, 16 + 4 * seg, 16 + 6 * seg)]
            for k, (end, start, delta, ro) in enumerate(zip(*col)):
                for c in range(start, min(end, 0xFFFE) + 1):
                    if ro:
                        q = p + 16 + 6 * seg + 2 * k + ro + 2 * (c - start)
                        g = struct.unpack(">H", d[q:q + 2])[0]
                        g = (g + delta) & 0xFFFF if g else 0
                    else:
                        g = (c + delta) & 0xFFFF
                    if g:
                        out[c] = g
        return out

    def width(self, text: str, em: float) -> float:
        return sum(self.adv[min(self.map.get(ord(c), 0), len(self.adv) - 1)] for c in text) * em / self.upem


_fonts: dict[str, Font] = {}


def font(path: str) -> Font:
    if path not in _fonts:
        _fonts[path] = Font(path)
    return _fonts[path]


# ---------------------------------------------------------------- ASS helpers
def bgr(colour: str) -> str:
    c = colour.lstrip("#")
    return f"&H{c[4:6]}{c[2:4]}{c[0:2]}&"


def stamp(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def rrect(w: float, h: float, r: float) -> str:
    return (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
            f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")


def back_out(x: float, s: float = 1.4) -> float:
    x = min(max(x, 0), 1) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


# ---------------------------------------------------------------- captions: the words appear as they are spoken
class Karaoke:
    """`st`: font, file, cell, base / key / small (em), maxw, y (foot of the block), text / cur / keycol (colours), keys and small_words
    (word lists: a key word is larger and keeps its colour, a small word is smaller). A number is always a key word."""

    def __init__(self, st: dict):
        self.st, self.f = st, font(st["file"])
        self.size = {"key": st["key"], "base": st["base"], "small": st["small"]}
        self.keys, self.small = set(st.get("keys", [])), set(st.get("small_words", []))

    def kind(self, word: str) -> str:
        n = re.sub(r"[^\w%,]", "", word.lower()).strip(",")
        if re.search(r"\d", n) or n.endswith("%") or n in self.keys:
            return "key"
        return "small" if n in self.small else "base"

    @staticmethod
    def groups(words: list[dict]) -> list[list[dict]]:
        out, cur = [], []
        for i, w in enumerate(words):
            cur.append(w)
            nxt = words[i + 1] if i + 1 < len(words) else None
            gap = nxt["start"] - w["end"] if nxt else 9
            ends = re.search(r"[,.?!;:…]$", w["orig"])
            if nxt is None or len(cur) >= 5 or (ends and len(cur) >= 3) or (gap > 0.45 and len(cur) >= 2):
                out.append(cur)
                cur = []
        merged: list[list[dict]] = []
        for g in out:
            if len(g) == 1 and merged and len(merged[-1]) < 5:
                merged[-1] += g
            else:
                merged.append(g)
        return merged

    def split(self, g: list[dict], kinds: list[str]) -> int | None:
        ws = [self.f.width(w["text"], self.size[k]) for w, k in zip(g, kinds)]
        sp = self.f.width(" ", self.size["base"])
        if sum(ws) + sp * (len(g) - 1) <= self.st["maxw"] or len(g) < 3:
            return None
        return min(range(1, len(g)), key=lambda c: max(sum(ws[:c]) + sp * (c - 1), sum(ws[c:]) + sp * (len(g) - c - 1)))

    def lines(self, words: list[dict]) -> list[str]:
        st, out = self.st, []
        cur, text, keycol = bgr(st["cur"]), bgr(st["text"]), bgr(st["keycol"])
        # captions read as speech, not as sentences: lower case, no mark at the edges of a word (99,99 keeps its comma)
        ws = [dict(w, orig=w["text"], text=re.sub(r"^[^\w%]+|[^\w%]+$", "", w["text"]).lower() or w["text"]) for w in words]
        gs = self.groups(ws)
        for gi, g in enumerate(gs):
            kinds = [self.kind(w["text"]) for w in g]
            brk = self.split(g, kinds)
            follow = gs[gi + 1][0]["start"] if gi + 1 < len(gs) else 1e9
            for i, w in enumerate(g):
                a = w["start"]
                b = g[i + 1]["start"] if i + 1 < len(g) else min(max(w["end"] + 0.12, a + 0.3), follow)
                if b - a < 0.05:
                    continue
                parts = []
                for j, x in enumerate(g):
                    k = kinds[j]
                    head = f"\\fn{st['font']}\\fs{self.size[k] * st['cell']:.1f}"
                    if j < i:
                        tag = f"{{{head}\\1c{keycol if k == 'key' else text}\\alpha&H00&}}"
                    elif j == i:
                        tag = f"{{{head}\\1c{cur}\\alpha&H00&\\fscy62\\t(0,80,\\fscy{118 if k == 'key' else 108})\\t(80,170,\\fscy100)}}"
                    else:   # not spoken yet: holds its place, invisible
                        tag = f"{{{head}\\alpha&HFF&}}"
                    parts.append(("\\N" if brk == j else " ") if j else "")
                    parts.append(tag + x["text"].replace("{", "(").replace("}", ")"))
                out.append(f"Dialogue: 0,{stamp(a)},{stamp(b)},Cap,,0,0,0,,{{\\an2\\pos({W // 2},{st['y']})}}" + "".join(parts))
        return out


# ---------------------------------------------------------------- role texts
class RoleText:
    """One element: role, lines, em, color, start, dur; optional box (colour), outline, shadow, left (else centred), cy, entry wipe | type,
    exit fade, bob (px), kw {text, level medium | strong, variant A-D, color, block, textcolor}: the key word grows and changes colour."""

    def __init__(self, el: dict, name: str, file: str, cell: float):
        self.el, self.name, self.f, self.cell, self.ev = el, name, font(file), cell, []
        em = self.em = el["em"]
        self.lw = [self.f.width(line, em) for line in el["lines"]]
        self.lh = em * cell
        self.bw = max(self.lw) + (2 * el.get("padx", 20) if el.get("box") else 0)
        self.bh = self.lh * len(el["lines"]) + (2 * el.get("pady", 12) if el.get("box") else 0)
        self.cx = el["left"] + self.bw / 2 if "left" in el else el.get("cx", W / 2)
        self.cy, self.x0, self.y0 = el["cy"], self.cx - self.bw / 2, el["cy"] - self.bh / 2

    def add(self, layer: int, a: float, b: float, text: str) -> None:
        if b - a >= 0.01:
            self.ev.append(f"Dialogue: {layer},{stamp(a)},{stamp(b)},Txt,,0,0,0,,{text}")

    def style(self) -> str:
        e = self.el
        return (f"\\fn{self.name}\\b1\\fs{self.em * self.cell:.1f}\\1c{bgr(e['color'])}\\bord{e.get('outline', 0)}\\3c{bgr(INK)}"
                f"\\shad{e.get('shadow', 0)}\\4c{bgr('#000000')}\\4a&H80&")

    def text(self, hide_kw: bool = False, shown: int | None = None) -> str:
        lines = list(self.el["lines"])
        if hide_kw:     # the key word is drawn again, larger, by punch()
            kw = self.el["kw"]["text"]
            i = next(i for i, line in enumerate(lines) if kw in line)
            lines[i] = lines[i].replace(kw, "{\\alpha&HFF&}" + kw + "{\\alpha&H00&}", 1)
        t = "\\N".join(lines)
        if shown is None:
            return t
        plain = t.replace("\\N", "\n")
        return (plain[:shown] + ("{\\alpha&HFF&}" + plain[shown:] if plain[shown:] else "")).replace("\n", "\\N")

    def events(self) -> list[str]:
        e, cx, cy = self.el, self.cx, self.cy
        t0, t1 = e["start"], e["start"] + e["dur"]
        ol, bob, entry = e.get("outline", 0), e.get("bob"), e.get("entry")
        left, top, right, bottom = self.x0 - 10 - ol, self.y0 - 10, self.x0 + self.bw + 10 + ol, self.y0 + self.bh + 10
        open_clip = f"\\clip({left - 10:.0f},{top - 12:.0f},{right + 10:.0f},{bottom + 12:.0f})" if entry == "wipe" else ""
        fade = "\\fad(0,250)" if e.get("exit") == "fade" else ""
        segs = [(t0, t1)]
        if bob:
            n = max(1, int((t1 - t0) / 0.4))
            edge = [t0 + i * (t1 - t0) / n for i in range(n + 1)]
            segs = list(zip(edge[:-1], edge[1:]))
        for si, (a, b) in enumerate(segs):
            d0, d1 = ((-bob, 0) if si % 2 else (0, -bob)) if bob else (0, 0)
            clip = open_clip
            if entry == "wipe" and si == 0:
                clip = (f"\\clip({left:.0f},{top:.0f},{left:.0f},{bottom:.0f})"
                        f"\\t(0,300,\\clip({left:.0f},{top:.0f},{right:.0f},{bottom:.0f}))")
            out = fade if b == segs[-1][1] else ""

            def place(x: float, y: float) -> str:
                return f"\\move({x:.1f},{y + d0:.1f},{x:.1f},{y + d1:.1f})" if bob else f"\\pos({x:.1f},{y:.1f})"

            if e.get("box"):
                alpha = "\\alpha" + e["boxalpha"] if e.get("boxalpha") else ""
                self.add(0, a, b, f"{{\\an7{place(self.x0, self.y0)}\\bord0\\shad0\\1c{bgr(e['box'])}{alpha}{clip}{out}\\p1}}"
                                  + rrect(self.bw, self.bh, e.get("radius", 24)))
            if entry == "type":
                n = len("".join(e["lines"]))
                for k in range(1, n + 1):
                    ka, kb = a + (k - 1) * 0.05, (a + k * 0.05 if k < n else b)
                    self.add(1, ka, kb, f"{{\\an5{place(cx, cy)}{self.style()}{out if k == n else ''}}}{self.text(shown=k)}")
                continue
            tk = self.kw_time() if e.get("kw") else None
            for aa, bb in ([(a, tk), (tk, b)] if tk and a < tk < b else [(a, b)]):
                hide = bool(tk) and aa >= tk - 1e-6
                self.add(1, aa, bb, f"{{\\an5{place(cx, cy)}{self.style()}{clip if aa == a else open_clip}{out if bb == segs[-1][1] else ''}}}"
                                    + self.text(hide_kw=hide))
        if e.get("kw"):
            self.punch(t1, fade)
        return self.ev

    def kw_time(self) -> float:   # 0.15 s after the text can be read
        return self.el["start"] + (0.3 if self.el.get("entry") == "wipe" else 0.0) + 0.15 + self.el["kw"].get("delay", 0)

    def punch(self, t1: float, fade: str) -> None:
        """The key word: 100 -> 120 -> 112 % in ten frames while its colour changes, then an underline (A, C, D) or a block (B); `strong`
        also shakes two pixels and gets one light sweep."""
        e, k = self.el, self.el["kw"]
        strong, variant = k["level"] == "strong", k.get("variant", "A")
        li = next(i for i, line in enumerate(e["lines"]) if k["text"] in line)
        pre, post = e["lines"][li].split(k["text"], 1)
        x0 = self.cx - self.lw[li] / 2 + self.f.width(pre, self.em)
        wide = self.f.width(k["text"], self.em)
        mid, tk = x0 + wide / 2, self.kw_time()
        y = self.cy + (li - (len(e["lines"]) - 1) / 2) * self.lh
        end, peak, base, acc = 1.08 if variant == "D" else 1.12, 1.20, e["color"], k["color"]
        keep = variant == "C" and strong          # C strong: the word keeps its colour and gets a glow

        def word(a, b, scale, colour, dx=0.0, alpha="&H00&", out="", clip="") -> None:
            rows = ["{\\alpha&HFF&}" + line for line in e["lines"]]
            rows[li] = ("{\\alpha&HFF&}" + pre + f"{{\\alpha{alpha}\\1c{bgr(colour)}\\fscx{scale * 100:.0f}\\fscy{scale * 100:.0f}}}" + k["text"]
                        + "{\\alpha&HFF&\\fscx100\\fscy100}" + post)
            glow = f"\\bord5\\3c{bgr(acc)}\\3a&H90&\\blur5" if keep and alpha == "&H00&" else ""
            self.add(3, a, b, f"{{\\an5\\pos({self.cx + dx:.1f},{self.cy:.1f}){self.style()}{glow}{clip}{out}}}" + "\\N".join(rows))

        def shape(a, b, x, top, colour, path, out="") -> None:
            self.add(2, a, b, f"{{\\an7\\pos({x:.1f},{top:.1f})\\bord0\\shad0\\1c{bgr(colour)}{out}\\p1}}{path}")

        if variant == "B":
            bw, bh = wide * end + 10, self.lh * 0.9
            for f in range(5):
                p = back_out(f / 4)
                shape(tk + f * FRAME, tk + (f + 1) * FRAME, mid - bw * p / 2, y - bh / 2, k["block"], rrect(max(bw * p, 4), bh, 14))
            shape(tk + 5 * FRAME, t1, mid - bw / 2, y - bh / 2, k["block"], rrect(bw, bh, 14), fade)
        lit = base if keep else k.get("textcolor", acc) if variant == "B" else None
        rgb = [[int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)] for c in (base, acc)]
        for f in range(10):
            scale = min(1.24, 1 + (peak - 1) * back_out(f / 5) if f < 5 else peak + (end - peak) * (f - 5) / 4)
            mixed = acc if f >= 3 else "#%02X%02X%02X" % tuple(int(p + (q - p) * (f + 1) / 4) for p, q in zip(*rgb))
            word(tk + f * FRAME, tk + (f + 1) * FRAME, scale, lit or mixed, (2 if f % 2 else -2) if strong and 5 <= f < 9 else 0)
        word(tk + 10 * FRAME, t1, end, lit or acc, out=fade)
        if variant != "B":
            uy, ux, uw = y + self.lh * 0.31 + self.em * 0.12 + 6, mid - wide * end / 2, wide * end
            for f in range(3, 12):
                p = uw * (f - 2) / 9
                shape(tk + f * FRAME, tk + (f + 1) * FRAME, ux, uy, acc, f"m 0 0 l {p:.1f} 0 l {p:.1f} 8 l 0 8")
            shape(tk + 12 * FRAME, t1, ux, uy, acc, f"m 0 0 l {uw:.1f} 0 l {uw:.1f} 8 l 0 8", fade)
        if strong:
            n, bar = int(0.7 / FRAME), wide * end * 0.28
            for f in range(n):
                x = mid - wide * end / 2 - bar + (wide * end + bar) * f / (n - 1)
                word(tk + (14 + f) * FRAME, tk + (15 + f) * FRAME, end, "#FFFFFF", alpha="&H70&",
                     clip=f"\\clip({x:.0f},{y - self.lh:.0f},{x + bar:.0f},{y + self.lh:.0f})")


# ---------------------------------------------------------------- spec and file
def build_spec(conf: dict, entry: dict, lot: int, cuts: list[float], hook: list | None = None) -> tuple[dict, list[str]]:
    """The text spec of one video from the job's `text` settings and the voice's entry in texts.json. `lot` (0, 1, 2...: how many videos of
    the batch already used this voice) turns the palette and the key-word variant, so two videos with one voice do not look alike;
    `hook` replaces the hook's words. Returns the spec and the problems found."""
    names = sorted(conf["palettes"])
    pal = names[(names.index(entry["palette"]) + lot) % len(names)]
    variant = "ABCD"[("ABCD".index(entry["variant"]) + lot) % 4]
    p, file, bad, texts = conf["palettes"][pal], conf["file"], [], []
    for role, style in conf["roles"].items():
        t = entry.get(role)
        if not t:
            continue
        t = dict(t)
        if role == "hook" and hook:
            t["text"], t["kw"] = hook
        el = {"role": role, **{k: v for k, v in style.items() if k not in ("fit", "kw")}, **{k: v for k, v in p[role].items() if k != "kw"}}
        at = next((round(c + 0.1, 2) for c in cuts if c <= t["at"] < c + 0.1), t["at"])     # a text never lands on the cut itself
        text = t["text"]
        if t.get("kw") and style.get("kw"):      # room for the key word, which grows to 112 %
            text = text.replace(" " + t["kw"], "  " + t["kw"]).replace(t["kw"] + " ", t["kw"] + "  ")
            el["kw"] = {"text": t["kw"], **style["kw"], "variant": variant, **p[role]["kw"]}
        if style.get("fit"):
            limit, least = style["fit"]
            while el["em"] > least and font(file).width(text, el["em"]) > limit:
                el["em"] -= 2
        el.update(lines=[text], start=at, dur=t["for"])
        box = RoleText(el, conf["font"], file, conf["cell"])
        if box.x0 < 60 or box.x0 + box.bw > W - 60:
            bad.append(f"'{text}' ({role}) is {box.bw:.0f} px wide: shorten it")
        texts.append(el)
    order = sorted((e["start"], e["start"] + e["dur"], e["role"]) for e in texts)
    bad += [f"{r0} (until {a1:.1f} s) runs into {r1} (from {b0:.1f} s)" for (_, a1, r0), (b0, _, r1) in zip(order, order[1:]) if b0 < a1 + 0.1]
    return {"palette": pal, "variant": variant, "sub": {**conf["sub"], **p["sub"]}, "texts": texts}, bad


def write_ass(conf: dict, spec: dict, words: list[dict], out: Path) -> int:
    sub = {"font": conf["font"], "file": conf["file"], "cell": conf["cell"], **spec["sub"]}
    ev = [line for el in spec["texts"] for line in RoleText(el, conf["font"], conf["file"], conf["cell"]).events()]
    ev += Karaoke(sub).lines(words)
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Txt,{conf['font']},60,&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n"
            f"Style: Cap,{sub['font']},{int(sub['base'] * sub['cell'])},&H00FFFFFF,&H00FFFFFF,&H00141414,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,420,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    out.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)
