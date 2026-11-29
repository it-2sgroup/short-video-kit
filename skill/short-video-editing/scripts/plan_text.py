#!/usr/bin/env python3
"""Semantic Text Choreographer & Gallery Builder for AI-edited short vertical videos.

Turns timed spoken words (`words.json` from align_captions.py, or an `.srt` file) into a diverse,
non-repeating sequence of typography lockups, editorial multi-tier stacks, stateful counters, 2.5D
prop-depth graphics and kinetic phrases — matching the craft of hand-edited agency pitches and promos
without hard-coding content.

    python scripts/plan_text.py --words words.json [--brand BRAND] [--cta "CALL TO ACTION"] [--out overlays.md]
    python scripts/plan_text.py --words words.json --plan edit-plan.md --inject
    python scripts/plan_text.py --gallery render/text-kit-gallery.json

What it decides (in priority order, with anti-repetition across neighbours):
  1. Multi-step value / price lists ("100K, 300K, 500K, 1M")  -> `slotSeq` (one anchored icon, values swap in place)
  2. Parallel shared-prefix clauses ("vừa A, vừa B")          -> `prefixSwap` (`burst=1`)
  3. Closing CTA banner wipes                                 -> `kickerBar` (`banners` wipe)
  4. Brand mentions & curved/tilted inbox CTAs                -> `laurelCrest` (`wreath=0`, `topArc`) or `kickerBar` / `phrase`
  5. Warning / pain-status hooks ("gặp tình trạng", "lưu ý")  -> `stickyNote` (pinned Post-it note)
  6. Heavy capital / 100M+ cost shock ("cả trăm triệu", "tỷ") -> `cashRain` (`zoomslam` + 3D falling banknotes)
  7. Dual-shoulder service intros ("bên em mang đến dịch vụ") -> `dualSplit` (left/right columns flanking speaker)
  8. High-conversion / authority claims ("siêu chuyển đổi")   -> `laurelCrest` (`wreath=1` golden laurel branches)
  9. Myth-busting / frequency / dilemma 3-tier statements     -> `tripleStack` (`cross` | `oval` | `script` | `pill`)
  10. Opening questions ("Bao nhiêu...", "Tại sao...", "?")   -> `contrastPair` (`fx=blurpop`)
  11. Numeric ranges & leading quantities                     -> `counter`, `dropCap`, or `propText` (`ribbon`)
  12. Negation / forgetfulness / concrete domain nouns        -> `phrase` (`scribble`), `propText` (14 SVG props), `pill` (`glass`)
  13. General spoken statements                               -> rotating `phrase` kinetic primitives (`zoomslam`, `archdrop`, ...)

Every overlay edge is nudged >= 3 frames clear of scene cuts (when `--plan` or `--cuts` is given) so
`plan_to_project.py` emits zero cut-collision warnings. Uses Python standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

FPS = 30
MARGIN = 4 / FPS  # >= 3 frames away from every scene cut
PUNCT_END = re.compile(r"[.!?…:;,]$")

FX_ROTATION = [
    ("softwipe", "yellow"),
    ("slam", "red"),
    ("popword", "yellow"),
    ("zoomslam", "red"),
    ("elastic", "white"),
    ("archdrop", "yellow"),
    ("glowburst", "yellow"),
    ("slice", "red"),
    ("shine", "yellow"),
    ("stamp", "red"),
    ("draw", "white"),
]


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 %?]", " ", s)).strip()


def clean(s: str) -> str:
    return re.sub(r"^[.,!?…:;\"'()-]+|[.,!?…:;\"'()-]+$", "", s.strip())


def load_words_from_srt(path: Path) -> list[dict]:
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip())
    words: list[dict] = []
    for b in blocks:
        lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", "\n".join(lines))
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        txt = " ".join(ln for ln in lines if "-->" not in ln and not ln.isdigit()).strip()
        toks = [t for t in txt.split() if t]
        if not toks:
            continue
        dur = max(0.05, (e - s) / len(toks))
        for k, tok in enumerate(toks):
            words.append({"text": tok, "start": round(s + k * dur, 3), "end": round(s + (k + 1) * dur, 3)})
    return words


def parse_plan_cuts(plan_text: str) -> list[float]:
    cuts: list[float] = []
    in_scenes = False
    headers: list[str] | None = None
    for line in plan_text.splitlines():
        s = line.strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if headers is None:
                low = [c.lower() for c in cells]
                if "start" in low and "end" in low and "source" in low:
                    headers = low
                    in_scenes = True
            elif in_scenes and not set("".join(cells)) <= set("-: "):
                try:
                    st = float(cells[headers.index("start")])
                    if st > 0:
                        cuts.append(round(st, 3))
                except (ValueError, IndexError):
                    pass
        elif in_scenes and headers is not None:
            break
    return sorted(set(cuts))


def nudge_away_from_cuts(t0: float, t1: float, cuts: list[float]) -> tuple[float, float]:
    for c in cuts:
        if abs(t0 - c) < MARGIN and t0 > 0:
            t0 = round(c + MARGIN if t0 >= c else max(0.0, c - MARGIN), 3)
        if abs(t1 - c) < MARGIN:
            t1 = round(c - MARGIN if t1 <= c else c + MARGIN, 3)
    if t1 <= t0 + 0.35:
        t1 = round(t0 + 0.45, 3)
    return round(max(0.0, t0), 2), round(t1, 2)


def segment_clauses(words: list[dict]) -> list[dict]:
    clauses: list[dict] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        gap = (words[i + 1]["start"] - w["end"]) if i + 1 < len(words) else 1.0
        has_punct = bool(PUNCT_END.search(w["text"]))
        long_enough = len(cur) >= 7 and gap >= 0.08
        pause_cut = gap >= 0.28 and len(cur) >= 2
        if has_punct or pause_cut or long_enough or len(cur) >= 10:
            clauses.append({"words": cur, "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur = []
    if cur:
        clauses.append({"words": cur, "start": cur[0]["start"], "end": cur[-1]["end"]})
    return clauses


def split_two_lines(ws: list[dict], max_emph: int = 24) -> tuple[str, str, float]:
    raw = [clean(w["text"]) for w in ws if clean(w["text"])]
    if not raw:
        return "", "", 0.0
    if len(raw) <= 3 and sum(len(x) + 1 for x in raw) <= max_emph:
        return "", " ".join(raw), 0.0
    k = 1
    while k < len(raw) - 1 and k < 4 and sum(len(x) + 1 for x in raw[len(raw) - k - 1 :]) <= max_emph:
        k += 1
    lead = " ".join(raw[: len(raw) - k])
    emph = " ".join(raw[len(raw) - k :])
    emph_at = max(0.0, ws[len(ws) - k]["start"] - ws[0]["start"]) if len(ws) >= k else 0.0
    return lead, emph, round(emph_at, 2)


def extract_number_items(text: str) -> list[str]:
    """Finds enumerated price/number tokens in a clause or pair of clauses, e.g. '100K, 300K, 500K hay 1 triệu'."""
    pattern = re.compile(r"\b(\d+(?:[.,]\d+)?\s*(?:k|nghìn|ngàn|triệu|tr|tỷ|m|%|ngày|video|phút|giờ)?)\b", re.I)
    hits = [m.group(1).strip() for m in pattern.finditer(text)]
    return [h for h in hits if re.search(r"\d", h)]


DOMAIN_PROPS: list[tuple[tuple[str, ...], str, str, str]] = [
    (("quan ca phe", "ca phe", "tra sua", "do uong", "cafe", "coffee"), "coffee", "above", "yellow"),
    (("trong va ngoai", "toan quoc", "khap ca nuoc", "63 tinh", "chi nhanh"), "vnMap", "above", "yellow"),
    (("do an", "mon an", "am thuc", "nha hang", "food"), "plate", "above", "yellow"),
    (("san pham", "my pham", "hang hoa", "product"), "product", "above", "yellow"),
    (("dang mua", "mua sam", "gio hang", "shopping"), "bag", "right", "yellow"),
    (("ra don", "chot don", "doanh thu", "loi nhuan"), "coin", "above", "yellow"),
    (("quay dep", "quay phim", "quay chup", "edit", "dung phim"), "camera", "above", "white"),
    (("chay quang cao", "tang truong", "tang doanh so", "scale"), "growth", "above", "yellow"),
    (("chi can dang", "ban giao", "upload", "nhan xong"), "upload", "above", "yellow"),
    (("tang nhan dien", "nang tam", "level up"), "levelup", "left", "orange"),
    (("thu hut khach", "den cua hang", "showroom", "khach den"), "store", "right", "sky"),
]


def choreograph(
    words: list[dict],
    brand: str = "",
    cta: str = "",
    cuts: list[float] | None = None,
) -> list[dict]:
    """Return overlay dicts `{start, end, component, zone, tone, content, intent}`."""
    cuts = cuts or []
    clauses = segment_clauses(words)
    if not clauses:
        return []
    total_end = clauses[-1]["end"]
    brand_fold = fold(brand) if brand else ""
    overlays: list[dict] = []
    last_prop_end = -10.0
    rot_idx = 0
    last_sig = ""

    i = 0
    while i < len(clauses):
        cl = clauses[i]
        ws = cl["words"]
        raw_txt = " ".join(w["text"] for w in ws).strip()
        txt = " ".join(clean(w["text"]) for w in ws if clean(w["text"]))
        ft = fold(raw_txt)
        t0, t1 = max(0.0, cl["start"] - 0.08), cl["end"] + 0.12

        # 1. Multi-number / price enumeration across 1..5 consecutive short/list clauses ("100K, 300K, 500K hay 1 triệu")
        collected_nums: list[str] = []
        scan_j = i
        while scan_j < min(len(clauses), i + 5):
            cj_txt = " ".join(clean(w["text"]) for w in clauses[scan_j]["words"] if clean(w["text"]))
            cj_ft = fold(cj_txt)
            nj = extract_number_items(cj_txt)
            if nj and "tu " not in cj_ft and (len(clauses[scan_j]["words"]) <= 3 or len(nj) >= 2):
                collected_nums.extend(nj)
                scan_j += 1
            else:
                break
        if len(collected_nums) >= 3:
            span_end = clauses[scan_j - 1]["end"] + 0.14
            steps_str = " / ".join(collected_nums[:5])
            s0, s1 = nudge_away_from_cuts(t0, span_end, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "slotSeq", "zone": "top", "tone": "–",
                "content": f"icon=coin; steps={steps_str}; color=white",
                "intent": "number_sequence",
            })
            last_sig = "slotSeq"
            i = scan_j
            continue

        # 2. Parallel shared-prefix pair across current + next clause ("vừa X ... vừa Y")
        if i + 1 < len(clauses):
            nxt_txt = " ".join(clean(w["text"]) for w in clauses[i + 1]["words"] if clean(w["text"]))
            m_par = re.match(r"^(vừa(?:\s+có)?(?:\s+\S+){1,2})\s+(.+)$", txt, re.I)
            m_par2 = re.match(r"^(vừa(?:\s+có)?(?:\s+\S+){1,2})\s+(.+)$", nxt_txt, re.I)
            if m_par and m_par2 and fold(m_par.group(1)) == fold(m_par2.group(1)):
                s0, s1 = nudge_away_from_cuts(t0, clauses[i + 1]["end"] + 0.15, cuts)
                overlays.append({
                    "start": s0, "end": s1, "component": "prefixSwap", "zone": "top", "tone": "–",
                    "content": f"prefix={m_par.group(1)}; words={m_par.group(2)} / {m_par2.group(2)}; burst=1; color=yellow",
                    "intent": "parallel_prefix",
                })
                last_sig = "prefixSwap"
                i += 2
                continue

        # 3. Closing CTA banner sequence (near the end or explicit CTA phrases)
        if any(kw in ft for kw in ("tu van mien phi", "nhan uu dai", "trong thang nay", "dang ky ngay", "dat lich ngay")):
            banners = [txt.upper()]
            end_cta = t1
            while i + 1 < len(clauses) and clauses[i + 1]["end"] - t0 <= 4.2:
                nxt_clean = " ".join(clean(w["text"]) for w in clauses[i + 1]["words"] if clean(w["text"]))
                if len(clauses[i + 1]["words"]) <= 5:
                    banners.append(nxt_clean.upper())
                    end_cta = clauses[i + 1]["end"] + 0.15
                    i += 1
                else:
                    break
            s0, s1 = nudge_away_from_cuts(t0, end_cta, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "kickerBar", "zone": "top", "tone": "–",
                "content": f"banners={' / '.join(banners)}; variant=white",
                "intent": "cta_banners",
            })
            last_sig = "kickerBar:banners"
            i += 1
            continue

        # 4. Brand mention (`--brand`)
        if brand_fold and brand_fold in ft:
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            if any(k in ft for k in ("ngay hom nay", "ngay bay gio")):
                overlays.append({
                    "start": s0, "end": s1, "component": "laurelCrest", "zone": "top", "tone": "–",
                    "content": f"topArc=INBOX; main={brand.upper()}; sub=NGAY HÔM NAY; wreath=0; color=red",
                    "intent": "brand_arc_cta",
                })
                last_sig = "laurelCrest:arc"
            elif any(k in ft for k in ("inbox", "in boc", "nhan tin", "lien he", "goi ngay")):
                overlays.append({
                    "start": s0, "end": s1, "component": "kickerBar", "zone": "top", "tone": "–",
                    "content": f"kicker=Inbox; main={brand.upper()}; angle=-30",
                    "intent": "brand_cta_kicker",
                })
                last_sig = "kickerBar:main"
            else:
                rest = re.sub(re.escape(brand), "", txt, flags=re.I).strip(" ,.-")
                sub = rest if rest and len(rest) <= 28 else ""
                content = f"emph={brand.upper()}; order=emph-first; fx=stamp; emphColor=red; exit=fade"
                if sub:
                    content = f"lead={sub}; " + content
                overlays.append({
                    "start": s0, "end": s1, "component": "phrase", "zone": "top", "tone": "–",
                    "content": content,
                    "intent": "brand_stamp",
                })
                last_sig = "phrase:stamp"
            i += 1
            continue

        # 5. Sticky-note warning / status callout ("gặp tình trạng", "lưu ý", "cảnh báo")
        if any(w_kw in ft for w_kw in ("gap tinh trang", "luu y", "canh bao", "chu y quan trong")):
            lead, emph, _ = split_two_lines(ws, max_emph=22)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "stickyNote", "zone": "top", "tone": "–",
                "content": (f"lead={lead}; " if lead else "") + f"emph={(emph or txt).upper()}; note=IMPORTANT",
                "intent": "sticky_warning",
            })
            last_sig = "stickyNote"
            i += 1
            continue

        # 6. Heavy investment / 100M+ cost shock -> `cashRain`
        if any(c_kw in ft for c_kw in ("tram trieu", "tien ty", "ca ty", "chi phi khung", "dau tu lon")):
            lead, emph, _ = split_two_lines(ws, max_emph=22)
            s0, s1 = nudge_away_from_cuts(t0, t1 + 0.1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "cashRain", "zone": "top", "tone": "–",
                "content": (f"lead={lead}; " if lead else "") + f"text={(emph or txt).upper()}; color=red",
                "intent": "cash_rain_shock",
            })
            last_sig = "cashRain"
            i += 1
            continue

        # 7. Dual-shoulder split columns ("bên em mang đến dịch vụ ...", "cung cấp giải pháp ...")
        if any(d_kw in ft for d_kw in ("ben em mang den", "chung toi mang den", "cung cap dich vu", "mang den giai phap")):
            toks = [clean(w["text"]) for w in ws if clean(w["text"])]
            mid = max(1, len(toks) // 2)
            for idx_tok, tk in enumerate(toks):
                if fold(tk) in ("dich", "giai") and idx_tok >= 2:
                    mid = idx_tok
                    break
            left_col = " / ".join(toks[:mid][:3])
            right_col = " / ".join(toks[mid:][:3]) or toks[-1]
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "dualSplit", "zone": "top", "tone": "–",
                "content": f"left={left_col}; right={right_col}; badge=clapper",
                "intent": "dual_split_service",
            })
            last_sig = "dualSplit"
            i += 1
            continue

        # 8. High-conversion / authority laurel crest ("siêu chuyển đổi", "chuyển đổi vượt trội", "uy tín")
        if any(l_kw in ft for l_kw in ("sieu chuyen doi", "chuyen doi cao", "chuyen doi vuot troi", "uy tin hang dau")):
            lead, emph, _ = split_two_lines(ws, max_emph=18)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "laurelCrest", "zone": "top", "tone": "–",
                "content": f"main={(emph or txt).upper()}; sub={lead or 'hiệu quả'}; wreath=1; color=white",
                "intent": "laurel_authority",
            })
            last_sig = "laurelCrest:wreath"
            i += 1
            continue

        # 9. Three-tier editorial stacks (`tripleStack`: myth-busting cross, oval cadence, dilemma script)
        if any(x_kw in ft for x_kw in ("khong phai cu", "dung tuong cu", "sai lam khi")):
            cleaned = re.sub(r"^(?:nhưng\s+)?(?:không\s+phải\s+cứ|đừng\s+tưởng\s+cứ)\s*", "", txt, flags=re.I)
            parts_ts = [p.strip() for p in re.split(r"\b(là\s+\S+(?:\s+\S+)?)$", cleaned, maxsplit=1, flags=re.I) if p.strip()]
            main_p = parts_ts[0] if parts_ts else cleaned
            sub_p = parts_ts[1] if len(parts_ts) > 1 else "là hiệu quả"
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "tripleStack", "zone": "top", "tone": "–",
                "content": f"kicker=Không phải cứ; main={main_p.upper()}; sub={sub_p}; subStyle=cross; color=yellow",
                "intent": "triple_myth_cross",
            })
            last_sig = "tripleStack:cross"
            i += 1
            continue

        if any(o_kw in ft for o_kw in ("moi ngay", "hang ngay", "phu kin")):
            main_p = re.sub(r"\b(?:mỗi\s+ngày|hằng\s+ngày)\b", "", txt, flags=re.I).strip(" ,.-") or txt
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "tripleStack", "zone": "top", "tone": "–",
                "content": f"main={main_p.upper()}; sub=MỖI NGÀY; subStyle=oval; color=white",
                "intent": "triple_oval_cadence",
            })
            last_sig = "tripleStack:oval"
            i += 1
            continue

        if any(s_kw in ft for s_kw in ("khach thua thot", "vang khach", "khong thay dau")):
            lead, emph, _ = split_two_lines(ws, max_emph=18)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "tripleStack", "zone": "top", "tone": "–",
                "content": f"kicker=nhưng mà; main={(lead or emph or txt).upper()}; sub={emph if lead else 'vắng khách'}; subStyle=script; color=yellow",
                "intent": "triple_dilemma_script",
            })
            last_sig = "tripleStack:script"
            i += 1
            continue

        # 10. Question Hook
        if "?" in raw_txt or (i <= 1 and any(q in ft for q in ("bao nhieu", "tai sao", "lam sao", "nhu the nao", "co nen", "how much", "why"))):
            lead, emph, emph_at = split_two_lines(ws, max_emph=18)
            if not emph.endswith("?"):
                emph += "?"
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "contrastPair", "zone": "top", "tone": "–",
                "content": f"lead={lead or 'Câu hỏi'}; emph={emph}; emphAt={emph_at}; fx=blurpop; color=yellow",
                "intent": "question_hook",
            })
            last_sig = "contrastPair:blurpop"
            i += 1
            continue

        # 11. Numeric range ("từ N đến M" / "từ N cho tới M")
        m_rng = re.search(r"từ\s+(\d+)\s+(?:đến|cho\s+tới|tới)\s+(\d+)\s*(\S+(?:\s+\S+)?)?", txt, re.I)
        if m_rng:
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            unit_lbl = clean(m_rng.group(3) or "").upper()
            overlays.append({
                "start": s0, "end": s1, "component": "counter", "zone": "top", "tone": "–",
                "content": f"from={m_rng.group(1)}; to={m_rng.group(2)}" + (f"; label={unit_lbl}" if unit_lbl else ""),
                "intent": "range_counter",
            })
            last_sig = "counter"
            i += 1
            continue

        # 12. Leading quantity + noun -> `dropCap` or `propText` (`ribbon`)
        m_qty = re.match(r"^(?:cho\s+)?(?:hơn\s+)?(\d+)\s+(.+)$", txt, re.I)
        if m_qty and len(m_qty.group(1)) <= 4:
            num_s, tail_s = m_qty.group(1), m_qty.group(2)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            if int(num_s) >= 50 and len(tail_s.split()) <= 4:
                overlays.append({
                    "start": s0, "end": s1, "component": "propText", "zone": "top", "tone": "–",
                    "content": f"prop=ribbon; text={num_s}; sub={tail_s}",
                    "intent": "metric_ribbon",
                })
                last_sig = "propText:ribbon"
            else:
                tail_words = [{"text": w, "start": 0.0, "end": 0.1} for w in tail_s.split()]
                lead, emph, _ = split_two_lines(tail_words, max_emph=22)
                overlays.append({
                    "start": s0, "end": s1, "component": "dropCap", "zone": "top", "tone": "–",
                    "content": f"num={num_s}; " + (f"lead={lead}; " if lead else "") + f"emph={emph.upper()}; color=red",
                    "intent": "drop_cap",
                })
                last_sig = "dropCap"
            i += 1
            continue

        # 13. Negation / forgetfulness / wasted cost
        if any(neg in ft for neg in ("chang nho gi", "khong nho gi", "quen sach", "mat trang")):
            _, emph, _ = split_two_lines(ws, max_emph=24)
            s0, s1 = nudge_away_from_cuts(t0, t1 + 0.15, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "phrase", "zone": "top", "tone": "–",
                "content": f"emph={(emph or txt).upper()}; fx=scribble; exit=scribble; emphColor=red",
                "intent": "negation_scribble",
            })
            last_sig = "phrase:scribble"
            i += 1
            continue

        if any(loss in ft for loss in ("phi tien", "ton tien", "dot tien", "lang phi")):
            _, emph, _ = split_two_lines(ws, max_emph=20)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "propText", "zone": "top", "tone": "–",
                "content": f"prop=cash; depth=above; text={(emph or txt).upper()}; color=red",
                "intent": "wasted_budget",
            })
            last_prop_end = s1
            last_sig = "propText:cash"
            i += 1
            continue

        # 14. Contrast clause ("không chỉ...", "mà còn...")
        if any(ct in ft for ct in ("khong chi", "ma con", "thay vi")):
            lead, emph, emph_at = split_two_lines(ws, max_emph=20)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            col = "orange" if "ma con" in ft else "yellow"
            overlays.append({
                "start": s0, "end": s1, "component": "contrastPair", "zone": "top", "tone": "–",
                "content": f"lead={lead or txt}; emph={emph or txt}; emphAt={emph_at}; fx=softwipe; color={col}",
                "intent": "contrast_pair",
            })
            last_sig = "contrastPair:softwipe"
            i += 1
            continue

        # 15. Concrete visual domain prop (throttled so props stay special)
        matched_prop = None
        if t0 - last_prop_end >= 2.6:
            for keywords, p_kind, p_depth, p_col in DOMAIN_PROPS:
                if any(kw in ft for kw in keywords):
                    matched_prop = (p_kind, p_depth, p_col)
                    break
        if matched_prop:
            p_kind, p_depth, p_col = matched_prop
            lead, emph, _ = split_two_lines(ws, max_emph=18)
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            extra = "; puff=1" if p_kind == "coin" else ""
            lead_part = f"lead={lead}; " if lead and p_depth != "behind" else ""
            overlays.append({
                "start": s0, "end": s1, "component": "propText", "zone": "top", "tone": "–",
                "content": f"prop={p_kind}; depth={p_depth}; {lead_part}text={(emph or txt).upper()}; color={p_col}{extra}",
                "intent": f"prop_{p_kind}",
            })
            last_prop_end = s1
            last_sig = f"propText:{p_kind}"
            i += 1
            continue

        # 15b. Short B-roll process items (3+ consecutive short neutral clauses <= 3 words each)
        if len(ws) <= 3 and i + 2 < len(clauses) and all(len(clauses[j]["words"]) <= 3 for j in (i, i + 1, i + 2)):
            s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
            overlays.append({
                "start": s0, "end": s1, "component": "pill", "zone": "top", "tone": "–",
                "content": f"text={txt}; variant=glass; outline=royal",
                "intent": "process_pill",
            })
            last_sig = "pill:glass"
            i += 1
            continue

        # 16. Fallback diverse kinetic rotation (never two identical sigs in a row)
        lead, emph, emph_at = split_two_lines(ws, max_emph=24)
        fx, col = FX_ROTATION[rot_idx % len(FX_ROTATION)]
        rot_idx += 1
        if f"phrase:{fx}" == last_sig:
            fx, col = FX_ROTATION[rot_idx % len(FX_ROTATION)]
            rot_idx += 1
        s0, s1 = nudge_away_from_cuts(t0, t1, cuts)
        if cta and t0 >= total_end * 0.88:
            overlays.append({
                "start": s0, "end": s1, "component": "kickerBar", "zone": "top", "tone": "–",
                "content": f"banners={cta.upper()}; variant=white",
                "intent": "closing_cta",
            })
            last_sig = "kickerBar:banners"
        else:
            parts = []
            if lead:
                parts.append(f"lead={lead}; leadFx=rise; emphAt={emph_at}")
            parts.append(f"emph={(emph or txt).upper()}; fx={fx}; emphColor={col}; exit=fade")
            overlays.append({
                "start": s0, "end": s1, "component": "phrase", "zone": "top", "tone": "–",
                "content": "; ".join(parts),
                "intent": f"kinetic_{fx}",
            })
            last_sig = f"phrase:{fx}"
        i += 1

    # Guarantee non-overlapping windows in the same zone (>= 0.04 s gap) and keep clear of scene cuts
    for k in range(1, len(overlays)):
        prev = overlays[k - 1]
        cur = overlays[k]
        if cur["start"] < prev["end"] + 0.03:
            mid = round((prev["end"] + cur["start"]) / 2, 2)
            _, prev["end"] = nudge_away_from_cuts(prev["start"], mid - 0.02, cuts)
            cur["start"] = max(round(prev["end"] + 0.04, 2), cur["start"])
            cur["start"], cur["end"] = nudge_away_from_cuts(cur["start"], max(cur["end"], cur["start"] + 0.45), cuts)

    return overlays


def format_markdown_table(overlays: list[dict]) -> str:
    lines = [
        "| # | Start | End | Component | Zone | Tone | Content |",
        "|---|-------|-----|-----------|------|------|---------|",
    ]
    for idx, o in enumerate(overlays, 1):
        lines.append(f"| {idx} | {o['start']:.2f} | {o['end']:.2f} | {o['component']} | {o['zone']} | {o['tone']} | {o['content']} |")
    return "\n".join(lines) + "\n"


def inject_into_plan(plan_path: Path, overlays: list[dict]) -> None:
    src = plan_path.read_text(encoding="utf-8")
    table_md = format_markdown_table(overlays)
    pat = re.compile(r"(##\s+Overlays\b.*?\n\n)(?:\|.*\n)+", re.S)
    if pat.search(src):
        updated = pat.sub(r"\1" + table_md, src, count=1)
    else:
        updated = src.rstrip() + "\n\n## Overlays\n\n" + table_md
    plan_path.write_text(updated, encoding="utf-8", newline="\n")


def build_gallery_project(with_sfx: bool = False) -> dict:
    """Self-contained footage-free Remotion project showcasing all 62 Text Animation Kit presets over the animated grid."""
    # (component, zone, props, duration_s, short_title)
    raw_items: list[tuple[str, str, dict, float, str]] = [
        # Part 1: Compositional Lockups, Editorial Stacks, Slot-Swap & 2.5D Prop-Depth Presets
        ("contrastPair", "top", {"lead": "Bao nhiêu", "emph": "Tiền?", "fx": "blurpop", "color": "yellow", "at": [0.5, 0.28]}, 2.0, "contrastPair (fx=blurpop)"),
        ("dropCap", "top", {"num": "1", "lead": "thì làm được", "emph": "VIDEO QUẢNG CÁO", "color": "red", "at": [0.5, 0.28]}, 2.0, "dropCap (Split Numeral)"),
        ("slotSeq", "top", {"icon": "coin", "steps": ["100K", "300K", "500K", "1 triệu"], "color": "white", "at": [0.5, 0.26]}, 2.8, "slotSeq (Anchored Coin + Slot Swap)"),
        ("phrase", "top", {"emph": "BRAND", "lead": "đều triển khai được", "order": "emph-first", "fx": "stamp", "emphColor": "red", "exit": "fade", "y": 0.29}, 2.0, "phrase (order=emph-first, fx=stamp)"),
        ("contrastPair", "top", {"lead": "mà không chỉ", "emph": "làm được", "fx": "softwipe", "color": "yellow", "at": [0.5, 0.28]}, 2.0, "contrastPair (fx=softwipe)"),
        ("propText", "top", {"prop": "plate", "depth": "above", "lead": "kịch bản", "text": "ẨM THỰC", "color": "yellow", "at": [0.5, 0.24]}, 2.2, "propText (prop=plate, Food Stack)"),
        ("propText", "top", {"prop": "product", "depth": "above", "lead": "ra mắt dòng", "text": "SẢN PHẨM", "color": "yellow", "at": [0.5, 0.25]}, 2.0, "propText (prop=product, depth=above)"),
        ("propText", "top", {"prop": "bag", "depth": "right", "lead": "thì phải", "text": "ĐÁNG MUA", "color": "yellow", "at": [0.5, 0.28]}, 2.0, "propText (prop=bag, depth=right)"),
        ("propText", "top", {"prop": "camera", "depth": "above", "text": "QUAY ĐẸP SẮC NÉT", "color": "white", "at": [0.5, 0.25]}, 2.0, "propText (prop=camera, depth=above)"),
        ("phrase", "top", {"emph": "CHẲNG NHỚ GÌ", "fx": "scribble", "exit": "scribble", "emphColor": "red", "y": 0.31}, 2.3, "phrase (fx=scribble, Brush Erase Exit)"),
        ("propText", "top", {"prop": "cash", "depth": "above", "text": "PHÍ TIỀN ĐẦU TƯ", "color": "red", "at": [0.5, 0.25]}, 2.0, "propText (prop=cash, Flapping Wings)"),
        ("pill", "top", {"text": "Bối cảnh & Kịch bản", "variant": "glass", "outline": "royal", "at": [0.5, 0.33]}, 1.9, "pill (variant=glass, outline=royal)"),
        ("propText", "top", {"prop": "ribbon", "text": "300", "sub": "thương hiệu đồng hành", "at": [0.5, 0.27]}, 2.1, "propText (prop=ribbon, Metric + Wipe)"),
        ("propText", "top", {"prop": "pinPill", "text": "TP. Hồ Chí Minh", "at": [0.5, 0.33]}, 1.9, "propText (prop=pinPill, Location Badge)"),
        ("prefixSwap", "top", {"prefix": "vừa sức", "words": ["hút", "bán"], "burst": 1, "color": "yellow", "at": [0.5, 0.31]}, 2.5, "prefixSwap (Golden Burst + Suffix Flip)"),
        ("propText", "top", {"prop": "levelup", "depth": "left", "lead": "mục tiêu", "text": "TĂNG NHẬN DIỆN", "color": "orange", "at": [0.5, 0.28]}, 2.0, "propText (prop=levelup, depth=left)"),
        ("propText", "top", {"prop": "store", "depth": "right", "lead": "kéo khách", "text": "ĐẾN CỬA HÀNG", "color": "sky", "at": [0.5, 0.28]}, 2.0, "propText (prop=store, depth=right)"),
        ("propText", "top", {"prop": "upload", "depth": "above", "text": "NHẬN XONG ĐĂNG NGAY", "color": "yellow", "at": [0.5, 0.25]}, 2.0, "propText (prop=upload, depth=above)"),
        ("propText", "top", {"prop": "growth", "depth": "above", "text": "CHẠY QUẢNG CÁO", "color": "yellow", "at": [0.5, 0.25]}, 2.1, "propText (prop=growth, Self-Drawing Chart)"),
        ("kickerBar", "top", {"kicker": "Inbox", "main": "BRAND", "angle": -30, "at": [0.5, 0.30]}, 2.0, "kickerBar (Tilted Kicker + Brand Stamp)"),
        ("kickerBar", "top", {"banners": ["TƯ VẤN MIỄN PHÍ", "NHẬN ƯU ĐÃI NGAY"], "variant": "white", "at": [0.5, 0.32]}, 2.5, "kickerBar (Sequential Solid Banner Wipe)"),
        # v1.2.0 Editorial Lockups & New Domain Props
        ("stickyNote", "top", {"lead": "Đang gặp tình trạng", "emph": "VẮNG KHÁCH?", "note": "IMPORTANT", "at": [0.5, 0.24]}, 2.1, "stickyNote (Pinned Post-it Callout)"),
        ("cashRain", "top", {"lead": "Chi phí đầu tư", "text": "CẢ TRĂM TRIỆU", "color": "red", "at": [0.5, 0.29]}, 2.2, "cashRain (zoomslam + 3D Falling Bills)"),
        ("dualSplit", "top", {"left": ["BÊN EM", "MANG ĐẾN"], "right": ["DỊCH VỤ", "MEDIA"], "badge": "clapper", "y": 0.31}, 2.2, "dualSplit (Shoulder-Flanking Columns)"),
        ("tripleStack", "top", {"kicker": "nhưng mà", "main": "KHÁCH THƯA THỚT", "sub": "không thấy đâu", "subStyle": "script", "color": "yellow", "at": [0.5, 0.26]}, 2.1, "tripleStack (subStyle=script)"),
        ("tripleStack", "top", {"kicker": "Xây kênh", "main": "PHỦ SÓNG THƯƠNG HIỆU", "sub": "MỖI NGÀY", "subStyle": "oval", "color": "white", "at": [0.5, 0.26]}, 2.1, "tripleStack (subStyle=oval Hand-Drawn)"),
        ("tripleStack", "top", {"kicker": "Không phải cứ", "main": "ĐĂNG BÀI NHIỀU", "sub": "là hiệu quả", "subStyle": "cross", "color": "yellow", "at": [0.5, 0.26]}, 2.1, "tripleStack (subStyle=cross Myth-Buster)"),
        ("laurelCrest", "top", {"main": "CHUYỂN ĐỔI", "sub": "vượt trội", "wreath": 1, "color": "white", "at": [0.5, 0.27]}, 2.1, "laurelCrest (Golden Laurel Wreath)"),
        ("laurelCrest", "top", {"topArc": "INBOX", "main": "BRAND", "sub": "NGAY HÔM NAY", "wreath": 0, "color": "red", "at": [0.5, 0.29]}, 2.1, "laurelCrest (Curved SVG Arc CTA)"),
        ("propText", "top", {"prop": "coffee", "depth": "above", "lead": "chuỗi cửa hàng", "text": "CÀ PHÊ & ĐỒ UỐNG", "color": "yellow", "at": [0.5, 0.24]}, 2.0, "propText (prop=coffee)"),
        ("propText", "top", {"prop": "vnMap", "depth": "above", "text": "PHỦ SÓNG TOÀN QUỐC", "color": "yellow", "at": [0.5, 0.24]}, 2.0, "propText (prop=vnMap + Pulsing Pin)"),
        # Part 2: Remaining Fx.tsx Kinetic Primitives (covering all 28 text-fx)
        ("phrase", "top", {"emph": "PHÓNG TỪ CẠNH KHUNG!", "fx": "zoomslam", "emphColor": "red", "y": 0.31}, 1.7, "fx=zoomslam (Edge-Bleed Pull-In)"),
        ("phrase", "top", {"emph": "VÒM CHỮ RƠI XOAY", "fx": "archdrop", "emphColor": "yellow", "y": 0.31}, 1.8, "fx=archdrop (Parabolic Arch Drop)"),
        ("phrase", "top", {"emph": "BAY TỪ MỌI HƯỚNG", "fx": "scatter", "emphColor": "yellow", "y": 0.31}, 1.6, "fx=scatter"),
        ("phrase", "top", {"emph": "ĐẬP MẠNH RUNG KHUNG!", "fx": "slam", "emphColor": "red", "y": 0.31}, 1.6, "fx=slam"),
        ("phrase", "top", {"emph": "NHIỄU SÓNG RGB", "fx": "glitch", "emphColor": "white", "y": 0.31}, 1.6, "fx=glitch"),
        ("phrase", "top", {"emph": "RƠI TỪ TRÊN XUỐNG", "fx": "drop", "emphColor": "yellow", "y": 0.31}, 1.6, "fx=drop"),
        ("phrase", "top", {"emph": "ĐÀN HỒI TỪNG CHỮ", "fx": "elastic", "emphColor": "white", "y": 0.31}, 1.6, "fx=elastic"),
        ("phrase", "top", {"emph": "LƯỢN SÓNG NHỊP NHÀNG", "fx": "wave", "emphColor": "yellow", "y": 0.31}, 1.6, "fx=wave"),
        ("phrase", "top", {"emph": "LẬT KHỐI 3D", "fx": "flip", "emphColor": "red", "y": 0.31}, 1.6, "fx=flip"),
        ("phrase", "top", {"emph": "THANH QUÉT ÁNH SÁNG", "fx": "maskwipe", "emphColor": "yellow", "y": 0.31}, 1.6, "fx=maskwipe"),
        ("phrase", "top", {"emph": "TÁCH ĐÔI GHÉP KHỐI", "fx": "split", "emphColor": "white", "y": 0.31}, 1.6, "fx=split"),
        ("phrase", "top", {"emph": "CẮT LÁT BA TẦNG", "fx": "slice", "emphColor": "red", "y": 0.31}, 1.6, "fx=slice"),
        ("phrase", "top", {"emph": "TIA SÁNG LƯỚT QUA", "fx": "shine", "emphColor": "yellow", "y": 0.31}, 1.7, "fx=shine"),
        ("phrase", "top", {"emph": "ĐÈN NEON RỰC SÁNG", "fx": "neon", "emphColor": "yellow", "y": 0.31}, 1.6, "fx=neon"),
        ("phrase", "top", {"emph": "GÕ TỪNG KÝ TỰ...", "fx": "typewriter", "emphColor": "white", "exit": "fade", "y": 0.31}, 1.7, "fx=typewriter"),
        ("phrase", "top", {"emph": "NẢY TỪNG TỪ MỘT", "fx": "popword", "emphColor": "yellow", "y": 0.31}, 1.7, "fx=popword"),
        ("phrase", "top", {"emph": "GIẢI MÃ KÝ TỰ", "fx": "scramble", "emphColor": "white", "exit": "fade", "y": 0.31}, 1.8, "fx=scramble"),
        ("phrase", "top", {"emph": "ƯU ĐÃI 24H", "fx": "flap", "emphColor": "yellow", "exit": "fade", "y": 0.31}, 1.8, "fx=flap (Split-Flap Board)"),
        ("phrase", "top", {"emph": "Nhẹ như mây sớm", "fx": "blurin", "emphColor": "white", "exit": "fade", "y": 0.31}, 1.7, "fx=blurin"),
        ("phrase", "top", {"emph": "THU HẸP CHỮ", "fx": "tracking", "emphColor": "yellow", "exit": "fade", "y": 0.31}, 1.6, "fx=tracking"),
        ("phrase", "top", {"emph": "500K -> 299K", "fx": "strike", "emphColor": "yellow", "exit": "fade", "y": 0.31}, 1.8, "fx=strike (Old -> New)"),
        ("phrase", "top", {"emph": "GẠCH CHÂN LƯỢN SÓNG", "fx": "draw", "emphColor": "white", "exit": "fade", "y": 0.31}, 1.8, "fx=draw"),
        ("phrase", "top", {"emph": "TRƯỢT NHẸ TINH TẾ", "fx": "rise", "emphColor": "white", "exit": "fade", "y": 0.31}, 1.5, "fx=rise"),
        # Part 3: Statement Graphics & Title Styles
        ("burst", "top", {"text": "BÙNG NỔ!", "at": [0.5, 0.33], "speed": 1.7}, 1.8, "burst (Echo Pile Opener)"),
        ("arc", "top", {"text": "CHỮ VÒM CONG", "at": [0.5, 0.36], "echoes": 3}, 1.8, "arc (Curved Echo Text)"),
        ("script", "top", {"text": "Chữ viết tay mềm mại", "at": [0.5, 0.32], "size": 74}, 1.7, "script (Handwritten Pacifico)"),
        ("counter", "top", {"from": 5, "to": 10, "label": "NGÀY BÀN GIAO", "at": [0.5, 0.25]}, 2.0, "counter (5 -> 10 Range)"),
        ("title", "upper", {"style": "stack", "lines": ["Tiêu đề phân tầng", "ĐIỂM NHẤN CHÍNH"], "accent": "NHẤN"}, 1.8, "title (style=stack)"),
        ("title", "upper", {"style": "marker", "lines": ["Tô dạ quang TỪ KHÓA"], "accent": "TỪ KHÓA"}, 1.8, "title (style=marker)"),
        ("title", "upper", {"style": "glass", "lines": ["Thẻ kính mờ", "SANG TRỌNG"]}, 1.8, "title (style=glass)"),
        ("title", "upper", {"style": "gradient", "lines": ["Chuyển sắc", "MƯỢT MÀ"]}, 1.8, "title (style=gradient)"),
    ]
    n_total = len(raw_items)
    overlays = []
    captions = []
    cur_t = 0.0
    for idx, (comp, zone, props, dur_s, short_title) in enumerate(raw_items, 1):
        s0 = round(cur_t, 2)
        s1 = round(cur_t + dur_s, 2)
        cur_t = s1
        overlays.append({
            "component": comp,
            "start": round(s0 + 0.08, 2),
            "end": round(s1 - 0.08, 2),
            "zone": zone,
            "props": props,
        })
        captions.append({
            "start": round(s0 + 0.06, 2),
            "end": round(s1 - 0.06, 2),
            "text": f"{idx:02d}/{n_total:02d} · {short_title}",
        })
    total = round(cur_t, 2)
    scenes = [{"clip": None, "in": 0, "start": 0.0, "end": total, "type": "DEMO", "layout": "card"}]
    sfx_cues = []
    if with_sfx:
        sfx_map_path = Path(__file__).resolve().parent.parent / "assets" / "sfx" / "sfx-map.json"
        if sfx_map_path.is_file():
            import plan_to_project as p2p
            cfg = json.loads(sfx_map_path.read_text(encoding="utf-8"))
            cfg["rules"] = {"minGap": 0.15, "window": 3.0, "maxInWindow": 6, "notBefore": 0.05}
            sfx_cues = p2p.auto_sfx(scenes, overlays, cfg, [])
    return {
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "duration": total,
        "voice": None,
        "music": None,
        "layout": "feed",
        "captionStyle": "plain",
        "scenes": scenes,
        "overlays": overlays,
        "captions": captions,
        "captionBands": [],
        "words": [],
        "punches": [],
        "sfx": sfx_cues,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--words", type=Path, help="words.json written by align_captions.py --words-out")
    ap.add_argument("--srt", type=Path, help="SRT captions (used when --words is not given)")
    ap.add_argument("--plan", type=Path, help="edit-plan.md to read scene cut times from (and update with --inject)")
    ap.add_argument("--inject", action="store_true", help="replace/append the ## Overlays table inside --plan")
    ap.add_argument("--cuts", default="", help="comma-separated cut seconds to stay >= 3 frames clear of")
    ap.add_argument("--brand", default="", help="brand name to highlight with a stamp or tilted kicker")
    ap.add_argument("--cta", default="", help="closing call-to-action banner text")
    ap.add_argument("--out", type=Path, help="write Markdown Overlays table to this file (default: stdout)")
    ap.add_argument("--json", type=Path, help="also write structured overlay rows + semantic intents to JSON")
    ap.add_argument("--gallery", type=Path, help="write a standalone Remotion project.json showcasing all kit text presets")
    a = ap.parse_args()

    if a.gallery:
        proj = build_gallery_project(with_sfx=True)
        a.gallery.parent.mkdir(parents=True, exist_ok=True)
        a.gallery.write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {a.gallery}: {len(proj['overlays'])} text-kit presets ({len(proj['sfx'])} sfx cues) over {proj['duration']}s")
        if not a.words and not a.srt:
            return 0

    if not a.words and not a.srt:
        ap.error("pass --words FILE, --srt FILE, or --gallery OUT.json")

    words = json.loads(a.words.read_text(encoding="utf-8")) if a.words else load_words_from_srt(a.srt)
    cuts = [float(x) for x in a.cuts.split(",") if x.strip()]
    if a.plan and a.plan.is_file():
        cuts = sorted(set(cuts + parse_plan_cuts(a.plan.read_text(encoding="utf-8"))))

    overlays = choreograph(words, brand=a.brand, cta=a.cta, cuts=cuts)
    md = format_markdown_table(overlays)

    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(overlays, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.inject:
        if not a.plan:
            ap.error("--inject requires --plan FILE")
        inject_into_plan(a.plan, overlays)
        print(f"injected {len(overlays)} semantic text overlay(s) into {a.plan}")
    elif a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(md, encoding="utf-8", newline="\n")
        print(f"wrote {a.out}: {len(overlays)} semantic text overlay(s)")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
