"""Draw the Verbatim architecture diagram.

One layout, two outputs: docs/architecture.excalidraw (editable at excalidraw.com) and
docs/architecture.png (embedded in the README and the Devpost gallery).

Usage: python scripts/render_architecture.py
Needs Pillow and the Windows Arial fonts (or set VERBATIM_FONT_DIR to a folder holding
arial.ttf and arialbd.ttf).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = Path(os.environ.get("VERBATIM_FONT_DIR", "C:/Windows/Fonts"))
W, H = 1700, 910
SCALE = 2  # PNG pixels per diagram unit
LINE = 1.25

ZONES = {  # stroke, fill
    "blue": ("#1971c2", "#e7f5ff"),
    "yellow": ("#e67700", "#fff9db"),
    "purple": ("#862e9c", "#f3d9fa"),
    "red": ("#c92a2a", "#ffe3e3"),
    "green": ("#2f9e44", "#ebfbee"),
    "gray": ("#495057", "#f1f3f5"),
    "white": ("#e67700", "#ffffff"),
}
INK, MUTED = "#1e1e1e", "#5c636a"

elements: list[dict] = []
_fonts: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = (round(size * SCALE), bold)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(FONT_DIR / ("arialbd.ttf" if bold else "arial.ttf")), key[0])
    return _fonts[key]


def text_width(line: str, size: float, bold: bool = False) -> float:
    return font(size, bold).getlength(line) / SCALE


def _base(kind: str, x: float, y: float, w: float, h: float, stroke: str, fill: str) -> dict:
    return {
        "id": f"{kind}-{len(elements)}", "type": kind, "x": x, "y": y, "width": w, "height": h,
        "angle": 0, "strokeColor": stroke, "backgroundColor": fill, "fillStyle": "solid",
        "strokeWidth": 2, "strokeStyle": "solid", "roughness": 0, "opacity": 100,
        "groupIds": [], "frameId": None, "roundness": None, "boundElements": [],
        "updated": 1, "link": None, "locked": False, "seed": len(elements) + 1,
        "version": 1, "versionNonce": len(elements) + 1, "isDeleted": False,
    }


def text(x: float, y: float, lines: list[str] | str, size: float, *, bold: bool = False,
         color: str = INK, align: str = "left", box_w: float | None = None) -> float:
    """Place text with its top-left at (x, y); with box_w, centre it in [x, x+box_w].

    Returns the text block height. Raises if a line is wider than box_w.
    """
    lines = [lines] if isinstance(lines, str) else lines
    width = max(text_width(line, size, bold) for line in lines)
    if box_w is not None and width > box_w:
        raise ValueError(f"text too wide ({width:.0f} > {box_w:.0f}): {lines}")
    left = x + (box_w - width) / 2 if (box_w is not None and align == "center") else x
    height = len(lines) * size * LINE
    el = _base("text", left, y, width, height, color, "transparent")
    el.update({
        "text": "\n".join(lines), "originalText": "\n".join(lines), "fontSize": size,
        "fontFamily": 2, "textAlign": align, "verticalAlign": "top", "containerId": None,
        "lineHeight": LINE, "autoResize": True, "_bold": bold,
    })
    elements.append(el)
    return height


def rect(x: float, y: float, w: float, h: float, zone: str, *, dashed: bool = False) -> None:
    stroke, fill = ZONES[zone]
    el = _base("rectangle", x, y, w, h, stroke, fill)
    el["roundness"] = {"type": 3}
    if dashed:
        el["strokeStyle"] = "dashed"
    elements.append(el)


def arrow(points: list[tuple[float, float]], color: str = MUTED, *, both: bool = False,
          dashed: bool = False) -> None:
    x0, y0 = points[0]
    rel = [[px - x0, py - y0] for px, py in points]
    xs, ys = [p[0] for p in rel], [p[1] for p in rel]
    el = _base("arrow", x0, y0, max(xs) - min(xs), max(ys) - min(ys), color, "transparent")
    el.update({
        "points": rel, "lastCommittedPoint": None, "startBinding": None, "endBinding": None,
        "startArrowhead": "arrow" if both else None, "endArrowhead": "arrow",
        "roundness": None, "strokeStyle": "dashed" if dashed else "solid",
    })
    elements.append(el)


def card(x: float, y: float, w: float, h: float, zone: str, title: str, lines: list[str],
         *, title_size: float = 15, size: float = 12.5, center: bool = True) -> None:
    rect(x, y, w, h, zone)
    pad = 8
    inner = w - 2 * pad
    align = "center" if center else "left"
    block = title_size * LINE + (3 + len(lines) * size * LINE if lines else 0)
    top = y + (h - block) / 2  # centre the title and body vertically in the card
    used = text(x + pad, top, title, title_size, bold=True, align=align, box_w=inner)
    if lines:
        text(x + pad, top + used + 3, lines, size, color=MUTED, align=align, box_w=inner)


# ---------------------------------------------------------------- layout
COL_A, COL_B, COL_C, COL_D = 40, 350, 640, 1340
TOP, BOTTOM = 112, 885

text(40, 26, "Verbatim: how customer interviews become a decision", 28, bold=True)
text(40, 68, "Models read the transcripts. Python does the counting. The founder decides.", 15,
     color=MUTED)

legend = [("blue", "Web app"), ("white", "Python step"), ("purple", "Model call"),
          ("red", "Waits for the founder"), ("green", "Data and outputs"), ("gray", "Local tools")]
lx = 1660 - sum(22 + text_width(label, 13) + 22 for _, label in legend) + 22
for zone, label in legend:
    rect(lx, 30, 16, 16, zone)
    text(lx + 22, 31, label, 13)
    lx += 22 + text_width(label, 13) + 22

# Column A: the founder
rect(COL_A, TOP, 250, BOTTOM - TOP, "red", dashed=True)
text(COL_A, TOP + 12, "Founder (human)", 20, bold=True, align="center", box_w=250)
text(COL_A, TOP + 40, "what the person decides", 13, color=MUTED, align="center", box_w=250)
founder = [
    ("Consent and upload", ["Confirms consent before any", "transcript or audio is read"]),
    ("Confirm speakers", ["Only when the speaker labels", "are ambiguous"]),
    ("Review every card", ["One at a time: accept, reject", "(with a reason) or retag"]),
    ("Blind call", ["Calls each hypothesis before", "seeing the agent's verdict"]),
    ("Steelman the No", ["Writes the strongest case", "against, before 'Supported'"]),
    ("Decide and approve", ["Decision with tripwires;", "approves every export"]),
]
fy, fh, fgap = TOP + 74, 100, 14
for title, lines in founder:
    card(COL_A + 15, fy, 220, fh, "red", title, lines, size=13)
    fy += fh + fgap

# Column B: web app
rect(COL_B, TOP, 230, BOTTOM - TOP, "blue")
text(COL_B, TOP + 12, "Web app", 20, bold=True, align="center", box_w=230)
text(COL_B, TOP + 40, "Next.js 15 on Vercel", 13, color=MUTED, align="center", box_w=230)
pages = [
    ("Hypotheses", ["H1–H7, threshold k;", "locked after 1st interview"]),
    ("Interview script", ["flags leading questions"]),
    ("Interviews", ["upload, live progress,", "speaker check, coaching"]),
    ("Evidence Board", ["exact quotes, transcript,", "model trace per card"]),
    ("Verdict", ["blind call, reveal,", "Bias Mirror, steelman"]),
    ("Decision", ["choice + up to 3 tripwires"]),
    ("Approval Queue", ["drafts wait for approval"]),
    ("Report", ["PII-checked .md / .html"]),
]
py, ph, pgap = TOP + 74, 76, 10
for title, lines in pages:
    card(COL_B + 15, py, 200, ph, "blue", title, lines, title_size=14.5)
    py += ph + pgap

# Column C: API and agent graphs
rect(COL_C, TOP, 640, BOTTOM - TOP, "yellow")
text(COL_C, TOP + 12, "API and agent", 20, bold=True, align="center", box_w=640)
text(COL_C, TOP + 40, "FastAPI + LangGraph · Hugging Face Space (hosted) or Docker (local)", 13,
     color=MUTED, align="center", box_w=640)

GX, GW = COL_C + 15, 610
NODE_W, NODE_H, NODE_GAP = 136, 72, 18
cols = [GX + 6 + i * (NODE_W + NODE_GAP) for i in range(4)]


def graph(y: float, h: float, title: str) -> None:
    rect(GX, y, GW, h, "white")
    text(GX + 12, y + 10, title, 15, bold=True)


def node(col: int, y: float, zone: str, title: str, lines: list[str]) -> None:
    card(cols[col], y, NODE_W, NODE_H, zone, title, lines, title_size=13.5, size=12)


def row_arrows(y: float, reverse: bool = False) -> None:
    mid = y + NODE_H / 2
    for i in range(3):
        a, b = cols[i] + NODE_W, cols[i + 1]
        arrow([(b, mid), (a, mid)] if reverse else [(a, mid), (b, mid)])


def down_arrow(col: int, y_from: float, y_to: float) -> None:
    x = cols[col] + NODE_W / 2
    arrow([(x, y_from), (x, y_to)])


# Graph 1: interview pipeline
g1 = TOP + 72
graph(g1, 262, "1 · Interview pipeline (one per interview)")
r1, r2 = g1 + 40, g1 + 40 + NODE_H + 34
node(0, r1, "white", "Parse", ["VTT, SRT or TXT;", "audio via Whisper"])
node(1, r1, "red", "Speaker check", ["only if speakers", "are ambiguous"])
node(2, r1, "white", "Pseudonymise", ["Presidio + spaCy", "names → [PERSON]"])
node(3, r1, "purple", "Extract cards", ["quote, level L0–L5,", "stance, hypothesis"])
row_arrows(r1)
down_arrow(3, r1 + NODE_H, r2)
node(3, r2, "white", "Ground quote", ["exact or fuzzy ≥ 90,", "else card rejected"])
node(2, r2, "purple", "Second opinion", ["other model family", "on borderline cards"])
node(1, r2, "white", "Save", ["turns and cards", "to SQLite"])
node(0, r2, "white", "After-run hooks", ["lock hypotheses,", "coaching, tripwires"])
row_arrows(r2, reverse=True)
text(GX + 12, r2 + NODE_H + 12,
     "Checkpointed in SQLite: a failed step shows Retry and resumes where it stopped.", 12,
     color=MUTED)

# Graph 2: verdict round
g2 = g1 + 262 + 16
graph(g2, 232, "2 · Verdict round (per hypothesis)")
r1, r2 = g2 + 40, g2 + 40 + NODE_H + 34
node(0, r1, "red", "Blind call", ["founder decides;", "agent output hidden"])
node(1, r1, "white", "Snapshot", ["freezes the cards", "and founder edits"])
node(2, r1, "white", "Verdict math", ["S, C and distinct", "strong interviewees"])
node(3, r1, "purple", "Narrative", ["explains the verdict;", "numbers checked"])
row_arrows(r1)
down_arrow(3, r1 + NODE_H, r2)
node(3, r2, "red", "Final call", ["steelman required", "before 'Supported'"])
text(cols[0], r2 + 4, [
    "The verdict comes from fixed Python rules, never",
    "from a model. The model only writes the explanation,",
    "and every number in it must match the computed ones.",
    "Bias Mirror compares founder and agent grades.",
], 12.5, color=MUTED)

# Graph 3: next steps
g3 = g2 + 232 + 16
graph(g3, BOTTOM - 15 - g3, "3 · Next steps")
r1 = g3 + 40
node(0, r1, "purple", "Plan", ["evidence gaps →", "next interview script"])
node(1, r1, "purple", "Draft", ["follow-up emails,", "neutral questions"])
node(2, r1, "white", "Queue", ["pending actions,", "pseudonymised"])
node(3, r1, "red", "Approve", ["founder approves", "each export"])
row_arrows(r1)
text(GX + 12, r1 + NODE_H + 12,
     "Approved drafts become files to download; Verbatim never sends anything itself.", 12,
     color=MUTED)

# Column D: models, tools, data
DW = 320
rect(COL_D, TOP, DW, 290, "purple")
text(COL_D, TOP + 12, "Model layer", 20, bold=True, align="center", box_w=DW)
text(COL_D, TOP + 40, ["One client: rate-limit scheduler,", "response cache, run log per call"],
     13, color=MUTED, align="center", box_w=DW)
card(COL_D + 15, TOP + 88, DW - 30, 88, "purple", "Groq free tier (cloud)",
     ["gpt-oss-120b · llama-3.1-8b-instant", "qwen3-32b for second opinions"], size=13)
card(COL_D + 15, TOP + 186, DW - 30, 66, "purple", "Ollama (local, works offline)",
     ["qwen3:8b · llama3.2:3b · gemma3:4b"], size=13)
text(COL_D, TOP + 262, "Groq first, Ollama as fallback", 12.5, color=MUTED, align="center",
     box_w=DW)

rect(COL_D, TOP + 306, DW, 150, "gray")
text(COL_D, TOP + 318, "Local tools", 20, bold=True, align="center", box_w=DW)
text(COL_D + 18, TOP + 352, [
    "ffmpeg + faster-whisper: audio to text,",
    "  audio file deleted after transcription",
    "Presidio + spaCy (en, fr): find personal data",
    "RapidFuzz: check each quote is in the",
    "  transcript",
], 13)

rect(COL_D, TOP + 472, DW, 150, "green")
text(COL_D, TOP + 484, "Data", 20, bold=True, align="center", box_w=DW)
text(COL_D + 18, TOP + 518, [
    "SQLite: projects, turns, cards, rounds,",
    "  decisions, actions, run log",
    "LangGraph checkpoints (SQLite)",
    "Hosted: one sandbox database per",
    "  browser session",
], 13)

rect(COL_D, TOP + 638, DW, BOTTOM - TOP - 638, "green")
text(COL_D, TOP + 650, "Outputs", 20, bold=True, align="center", box_w=DW)
text(COL_D + 18, TOP + 684, [
    "Files only: .eml, mailto, .md, .html",
    "No email-sending code in Verbatim",
], 13)

# Arrows between columns
arrow([(COL_A + 250, 498), (COL_B, 498)], INK, both=True)
arrow([(COL_B + 230, 498), (COL_C, 498)], ZONES["blue"][0], both=True)
text(COL_B + 230, 456, ["REST", "+ SSE"], 12, color=MUTED, align="center", box_w=60)
arrow([(COL_C + 640, TOP + 150), (COL_D, TOP + 150)], ZONES["purple"][0])
text(COL_C + 640, TOP + 96, ["only", "pseudo-", "nymised"], 11, color=MUTED, align="center",
     box_w=60)
arrow([(COL_C + 640, TOP + 381), (COL_D, TOP + 381)], ZONES["gray"][0])
arrow([(COL_C + 640, TOP + 547), (COL_D, TOP + 547)], ZONES["green"][0], both=True)
arrow([(COL_C + 640, TOP + 705), (COL_D, TOP + 705)], ZONES["green"][0])
text(COL_C + 640, TOP + 665, ["after", "approval"], 11, color=MUTED, align="center", box_w=60)


# ---------------------------------------------------------------- outputs
def write_excalidraw(path: Path) -> None:
    clean = [{k: v for k, v in el.items() if not k.startswith("_")} for el in elements]
    doc = {"type": "excalidraw", "version": 2, "source": "https://excalidraw.com",
           "elements": clean, "appState": {"gridSize": None, "viewBackgroundColor": "#ffffff"},
           "files": {}}
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def s(v: float) -> int:
    return round(v * SCALE)


def draw_arrowhead(d: ImageDraw.ImageDraw, tip: tuple[float, float], frm: tuple[float, float],
                   color: str) -> None:
    (tx, ty), (fx, fy_) = tip, frm
    length = ((tx - fx) ** 2 + (ty - fy_) ** 2) ** 0.5 or 1
    ux, uy = (tx - fx) / length, (ty - fy_) / length
    size, half = 9, 5
    base = (tx - ux * size, ty - uy * size)
    left = (base[0] - uy * half, base[1] + ux * half)
    right = (base[0] + uy * half, base[1] - ux * half)
    d.polygon([(s(tx), s(ty)), (s(left[0]), s(left[1])), (s(right[0]), s(right[1]))], fill=color)


def dashed_rect(d: ImageDraw.ImageDraw, x: float, y: float, w: float, h: float, color: str) -> None:
    dash, gap = 10, 7
    for (x0, y0, x1, y1) in [(x, y, x + w, y), (x, y + h, x + w, y + h), (x, y, x, y + h),
                             (x + w, y, x + w, y + h)]:
        length = max(abs(x1 - x0), abs(y1 - y0))
        pos = 0.0
        while pos < length:
            end = min(pos + dash, length)
            if x0 == x1:
                d.line([(s(x0), s(y0 + pos)), (s(x0), s(y0 + end))], fill=color, width=s(2))
            else:
                d.line([(s(x0 + pos), s(y0)), (s(x0 + end), s(y0))], fill=color, width=s(2))
            pos += dash + gap


def write_png(path: Path) -> None:
    img = Image.new("RGB", (s(W), s(H)), "#ffffff")
    d = ImageDraw.Draw(img)
    for el in elements:
        kind = el["type"]
        if kind == "rectangle":
            x, y, w, h = el["x"], el["y"], el["width"], el["height"]
            radius = s(min(12, w / 4, h / 4))
            dashed = el["strokeStyle"] == "dashed"
            d.rounded_rectangle([s(x), s(y), s(x + w), s(y + h)], radius=radius,
                                fill=el["backgroundColor"],
                                outline=None if dashed else el["strokeColor"], width=s(2))
            if dashed:
                dashed_rect(d, x, y, w, h, el["strokeColor"])
        elif kind == "arrow":
            pts = [(el["x"] + px, el["y"] + py) for px, py in el["points"]]
            d.line([(s(px), s(py)) for px, py in pts], fill=el["strokeColor"], width=s(2))
            draw_arrowhead(d, pts[-1], pts[-2], el["strokeColor"])
            if el["startArrowhead"]:
                draw_arrowhead(d, pts[0], pts[1], el["strokeColor"])
        elif kind == "text":
            f = font(el["fontSize"], el["_bold"])
            for i, line in enumerate(el["text"].split("\n")):
                lw = text_width(line, el["fontSize"], el["_bold"])
                x = el["x"] + ((el["width"] - lw) / 2 if el["textAlign"] == "center" else 0)
                y = el["y"] + i * el["fontSize"] * LINE
                d.text((s(x), s(y)), line, font=f, fill=el["strokeColor"])
    img.save(path, optimize=True)


if __name__ == "__main__":
    write_excalidraw(ROOT / "docs" / "architecture.excalidraw")
    write_png(ROOT / "docs" / "architecture.png")
    print(f"wrote docs/architecture.excalidraw ({len(elements)} elements) and docs/architecture.png")
