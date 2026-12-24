"""Draws the README diagrams as SVG (diagrams as code).

Run:  python docs/images/source/make_diagrams.py
Then open each .svg in a browser and save a screenshot as docs/images/<name>.png (1.5x scale, without the
empty strip at the top). Edit the boxes and arrows below to change a diagram.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from svgkit import *  # noqa: E402,F403

BROWN = "#7a6a3a"

# ======================= 1. PROCESS FLOW (swimlanes) =======================
s = SVG(1960, 740)
s.lane(20, 70, 1920, 160, "App", "#fbfdfc", GREEN)
s.lane(20, 230, 1920, 280, "Sentinel", BLUE_BG, BLUE)
s.lane(20, 510, 1920, 210, "Platform team", "#fbfdfc", BROWN)

# app lane
s.pill(170, 150, 190, 46, "Customer asks a question")
s.box(390, 150, 180, 64, ["The app sends it", "with its own app key"])
s.box(1080, 150, 230, 64, ["Polite refusal", "attack, or budget used up"])
s.box(1610, 150, 190, 64, ["The app shows it", "with the real details"])
s.pill(1825, 150, 170, 46, "Customer is helped")
s.arrow([(265, 150), (298, 150)])
s.arrow([(1705, 150), (1738, 150)])
s.arrow([(1080, 118), (1080, 90), (170, 90), (170, 125)], label="ask in other words", label_at=(620, 90))

# Sentinel lane
s.box(390, 330, 170, 64, ["Checks the app key", "which app is this?"], stroke=BLUE)
s.box(590, 330, 180, 64, ["Hides private details", "anna@… → [EMAIL_1]"], stroke=BLUE)
s.diamond(790, 330, 150, 110, ["Known kind", "of attack?"])
s.diamond(980, 330, 150, 110, ["Saved", "answer?"])
s.diamond(1170, 330, 150, 110, ["Budget", "left?"])
s.box(1380, 300, 190, 60, ["Asks the AI", "Groq, then Gemini as backup"], stroke=BLUE)
s.box(1380, 410, 190, 60, ["Second AI checks", "is this message an attack?"], stroke=BLUE)
s.text(1380, 355, ["at the same time"], size=12, color=MUTED)
s.diamond(1590, 330, 140, 110, ["Attack", "found?"])
s.box(1810, 330, 200, 70, ["Puts the details back", "saves the answer,", "logs time and cost"], stroke=BLUE)
s.arrow([(390, 182), (390, 296)])
s.arrow([(475, 330), (498, 330)])
s.arrow([(680, 330), (713, 330)])
s.arrow([(865, 330), (903, 330)], label="no", label_at=(884, 312))
s.arrow([(1055, 330), (1093, 330)], label="no", label_at=(1074, 312))
s.arrow([(1245, 330), (1264, 330), (1264, 300), (1283, 300)])
s.arrow([(1264, 330), (1264, 410), (1283, 410)])
s.text(1258, 352, ["yes"], size=12, weight=600, color=MUTED, anchor="end")
s.arrow([(1475, 300), (1498, 300), (1498, 330), (1518, 330)])
s.arrow([(1475, 410), (1498, 410), (1498, 330), (1518, 330)])
s.arrow([(1660, 330), (1708, 330)], label="no", label_at=(1684, 312))
s.arrow([(790, 275), (790, 210), (1010, 210), (1010, 184)], label="yes", label_at=(790, 252))
s.arrow([(1170, 275), (1170, 184)], label="no", label_at=(1170, 252))
s.arrow([(1590, 275), (1590, 248), (1300, 248), (1300, 150), (1197, 150)], label="yes", label_at=(1450, 248))
s.arrow([(980, 385), (980, 480), (1790, 480), (1790, 367)], label="yes: free, in milliseconds", label_at=(1230, 480))
s.arrow([(1790, 295), (1790, 212), (1610, 212), (1610, 184)])

# platform lane
s.pill(560, 620, 190, 46, "Team member signs in")
s.box(790, 620, 180, 64, ["Opens the dashboard", "cost · attacks · speed"])
s.box(1030, 620, 200, 64, ["Looks into a request", "timeline of every step"])
s.diamond(1275, 620, 170, 110, ["Something", "wrong?"])
s.box(1530, 620, 210, 64, ["Changes a setting", "budget · key · AI model"])
s.pill(1800, 620, 190, 46, "Apps under control")
s.arrow([(655, 620), (698, 620)])
s.arrow([(880, 620), (928, 620)])
s.arrow([(1130, 620), (1188, 620)])
s.arrow([(1360, 620), (1423, 620)], label="yes", label_at=(1391, 602))
s.arrow([(1635, 620), (1703, 620)])
s.arrow([(1275, 675), (1275, 700), (1800, 700), (1800, 645)], label="no", label_at=(1540, 700))
s.arrow([(1840, 365), (1840, 540), (790, 540), (790, 586)], dashed=True, label="call log, without any message text", label_at=(1310, 540))
(HERE / "process-flow.svg").write_text(s.render())

# ======================= 2. ARCHITECTURE =======================
a = SVG(1500, 680)
for x, label in [(125, "People"), (365, "Interfaces"), (690, "Core"), (1040, "AI models"), (1340, "Data")]:
    a.add(f'<text x="{x}" y="82" text-anchor="middle" font-family="{FONT}" font-size="12" font-weight="700" '
          f'letter-spacing="1.5" fill="{MUTED}">{label.upper()}</text>')

for y, lines in [(200, ["Customers"]), (335, ["App developers"]), (440, ["Platform team"])]:
    a.box(125, y, 160, 52, lines, fill=GREEN_BG, stroke=GREEN, r=26)
a.box(365, 200, 180, 64, ["Company apps", "SupportPilot, …"])
a.box(365, 388, 180, 70, ["Web app", "Streamlit · sign-in", "try it · dashboard"])

a.group(520, 115, 340, 440, "Sentinel gateway (FastAPI, OpenAI format)", "#f7faff", BLUE)
steps = [(180, ["1 · App key and budget", "who asks, what may it spend?"]),
         (255, ["2 · Privacy", "hide details, put them back"]),
         (330, ["3 · Attack rules", "known wordings, free"]),
         (405, ["4 · Answer cache", "exact repeats only"]),
         (480, ["5 · Router", "timeout · fallback · cooldown"])]
for y, lines in steps:
    a.box(690, y, 280, 54, lines, stroke=BLUE)
for (y1, _), (y2, _) in zip(steps, steps[1:]):
    a.arrow([(690, y1 + 27), (690, y2 - 29)])
a.text(690, 533, ["every step is timed and logged"], size=12, color=MUTED)

a.group(935, 255, 210, 270, "", "#fbfaf4", GOLD)
a.box(1040, 308, 180, 74, ["Attack detector", "GPT-OSS-Safeguard,", "at the same time"], stroke=GOLD)
a.box(1040, 400, 180, 60, ["Groq", "gpt-oss-20b, the default"], stroke=GOLD)
a.box(1040, 480, 180, 60, ["Google Gemini", "backup"], stroke=GOLD, dash="5 4")

a.box(1340, 270, 240, 130, ["PostgreSQL", "apps and key hashes", "call log and timelines", "saved answers (masked)"], stroke=INK)
a.box(1340, 440, 240, 60, ["models.yaml", "which AI for which name · prices"], fill="#fafafa", stroke=LINE)

a.box(690, 620, 280, 54, ["Quality exam", "36 questions, run by hand"], stroke=BLUE, dash="5 4")
a.box(1040, 620, 180, 54, ["AI judge", "Qwen"], stroke=GOLD, dash="5 4")
a.box(1340, 620, 240, 54, ["Exam results", "in git, checked on every push"], fill="#fafafa", stroke=LINE)

a.arrow([(205, 200), (273, 200)])
a.arrow([(205, 340), (240, 340), (240, 378), (273, 378)])
a.arrow([(205, 440), (240, 440), (240, 400), (273, 400)])
a.arrow([(455, 200), (518, 200)], label="API", label_at=(487, 182))
a.arrow([(455, 388), (518, 388)], label="direct", label_at=(487, 370))
a.arrow([(830, 470), (890, 470), (890, 400), (948, 400)])
a.arrow([(830, 490), (948, 490)], dashed=True)
a.arrow([(830, 460), (875, 460), (875, 305), (948, 305)])
a.arrow([(830, 180), (1340, 180), (1340, 203)], label="keys · costs · timelines · saved answers", label_at=(1060, 180))
a.arrow([(1218, 440), (1180, 440), (1180, 555), (880, 555), (880, 500), (862, 500)], dashed=True, label="settings", label_at=(1045, 555))
a.arrow([(830, 620), (948, 620)])
a.arrow([(1130, 620), (1218, 620)])
(HERE / "architecture.svg").write_text(a.render())
print("written")
