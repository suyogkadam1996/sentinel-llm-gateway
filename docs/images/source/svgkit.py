"""Tiny helpers to draw clean landscape diagrams as SVG."""
from xml.sax.saxutils import escape

FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED = "#1f2a2e", "#5b6b70"
GREEN, GREEN_BG = "#2f6f5e", "#f1f8f5"
BLUE, BLUE_BG = "#5b7fae", "#eef4fb"
GOLD, GOLD_BG = "#c9a227", "#fff6dc"
GREY_BG, LINE = "#ffffff", "#9aa8ad"


class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.parts = w, h, []

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, lines, size=14, weight=400, color=INK, anchor="middle", italic_from=1):
        """lines[0] normal; lines[1:] smaller, muted, italic (details)."""
        if isinstance(lines, str):
            lines = [lines]
        n = len(lines)
        lh = size + 4
        y0 = y - (n - 1) * lh / 2 + size * 0.35
        for i, line in enumerate(lines):
            detail = i >= italic_from
            self.add(
                f'<text x="{x}" y="{y0 + i * lh:.1f}" text-anchor="{anchor}" font-family="{FONT}" '
                f'font-size="{size - 2 if detail else size}" font-weight="{weight if not detail else 400}" '
                f'fill="{MUTED if detail else color}"{" font-style=\"italic\"" if detail else ""}>{escape(line)}</text>'
            )

    def box(self, cx, cy, w, h, lines, fill="#fff", stroke=INK, r=8, size=14, weight=500, color=INK, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{cx - w/2}" y="{cy - h/2}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{d}/>')
        self.text(cx, cy, lines, size=size, weight=weight, color=color)

    def pill(self, cx, cy, w, h, lines):
        self.box(cx, cy, w, h, lines, fill=GREEN, stroke=GREEN, r=h / 2, weight=600, color="#ffffff")

    def diamond(self, cx, cy, w, h, lines, size=13):
        pts = f"{cx},{cy - h/2} {cx + w/2},{cy} {cx},{cy + h/2} {cx - w/2},{cy}"
        self.add(f'<polygon points="{pts}" fill="{GOLD_BG}" stroke="{GOLD}" stroke-width="1.6"/>')
        self.text(cx, cy, lines, size=size, weight=500, italic_from=99)

    def lane(self, x, y, w, h, title, fill, stroke):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>')
        self.add(f'<rect x="{x}" y="{y}" width="42" height="{h}" fill="{stroke}"/>')
        cx, cy = x + 21, y + h / 2
        self.add(f'<text x="{cx}" y="{cy}" transform="rotate(-90 {cx} {cy})" text-anchor="middle" dominant-baseline="middle" '
                 f'font-family="{FONT}" font-size="15" font-weight="700" fill="#ffffff">{escape(title)}</text>')

    def group(self, x, y, w, h, title, fill, stroke):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
        self.add(f'<text x="{x + 14}" y="{y + 24}" font-family="{FONT}" font-size="14" font-weight="700" fill="{stroke}">{escape(title)}</text>')

    def arrow(self, points, label=None, label_at=None, dashed=False, both=False, color=INK, label_anchor="middle"):
        d = "M " + " L ".join(f"{x},{y}" for x, y in points)
        dash = ' stroke-dasharray="6 5"' if dashed else ""
        start = ' marker-start="url(#arrow-start)"' if both else ""
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6"{dash} marker-end="url(#arrow)"{start}/>')
        if label:
            lx, ly = label_at
            w = 7.2 * len(label) + 12
            bx = lx - w / 2 if label_anchor == "middle" else lx - 4
            self.add(f'<rect x="{bx}" y="{ly - 10}" width="{w}" height="20" rx="4" fill="#ffffff" opacity="0.95"/>')
            self.add(f'<text x="{lx if label_anchor == "middle" else lx + 2}" y="{ly + 4.5}" text-anchor="{label_anchor}" font-family="{FONT}" '
                     f'font-size="12.5" font-weight="600" fill="{MUTED}">{escape(label)}</text>')

    def title(self, x, y, text, sub=None):
        self.add(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="20" font-weight="700" fill="{INK}">{escape(text)}</text>')
        if sub:
            self.add(f'<text x="{x}" y="{y + 22}" font-family="{FONT}" font-size="13" fill="{MUTED}">{escape(sub)}</text>')

    def render(self):
        defs = (
            '<defs>'
            '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{INK}"/></marker>'
            '<marker id="arrow-start" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{INK}"/></marker>'
            '</defs>'
        )
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'
                f'<rect width="100%" height="100%" fill="#ffffff"/>{defs}' + "".join(self.parts) + "</svg>")
