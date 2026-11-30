"""Build docs/slides/AgentSec_Proposal_vs_Progress.pptx from the 20-slide proposal deck.

Keeps every original slide (moved to an appendix), updates the cover, and inserts a
"Proposal vs. today" section built on the deck's own layouts, fonts and GMU colors.
Re-run after updating the numbers below:  python docs/slides/build_progress_deck.py
"""
from copy import deepcopy
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source_proposal_20.pptx"
OUT = HERE / "AgentSec_Proposal_vs_Progress.pptx"
IMG = HERE / "img"

GREEN, GOLD, INK, MUTED = RGBColor(0x00, 0x51, 0x38), RGBColor(0xFF, 0xC7, 0x33), RGBColor(0x1F, 0x1F, 0x1F), RGBColor(0x59, 0x59, 0x59)
TINT_GREEN, TINT_GOLD, TINT_GREY, WHITE = RGBColor(0xE3, 0xEF, 0xE9), RGBColor(0xFF, 0xF4, 0xD6), RGBColor(0xEE, 0xEE, 0xEE), RGBColor(0xFF, 0xFF, 0xFF)
STATUS = {  # label -> (fill, text color)
    "Working": (GREEN, WHITE), "Partial": (GOLD, INK), "Planned": (RGBColor(0x8C, 0x8C, 0x8C), WHITE),
    "Not started": (RGBColor(0x8C, 0x8C, 0x8C), WHITE),
    "Needs GPU": (GOLD, INK),
}

prs = Presentation(SOURCE)
LAYOUT = {l.name: l for l in prs.slide_layouts}
original = list(prs.slides)


# ------------------------------------------------------------------ helpers
def set_text(frame, text, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT):
    frame.clear()
    lines = text if isinstance(text, list) else [text]
    for i, line in enumerate(lines):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        p.alignment = align
        runs = line if isinstance(line, list) else [(line, bold)]
        for chunk, b in runs:
            r = p.add_run()
            r.text = chunk
            r.font.size, r.font.bold, r.font.color.rgb = Pt(size), b, color


def box(slide, x, y, w, h, text="", size=14, bold=False, color=INK, fill=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
        align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE, name=None, margin=0.12):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    tf = s.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.05)
    if text:
        set_text(tf, text, size, bold, color, align)
    if name:
        s.name = name
    return s


def text(slide, x, y, w, h, content, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         bullets=False):
    t = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = t.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0)
    set_text(tf, content, size, bold, color, align)
    if bullets:
        for para in tf.paragraphs:
            ppr = para._p.get_or_add_pPr()
            ppr.set("marL", str(Inches(0.25)))
            ppr.set("indent", str(-Inches(0.25)))
            etree.SubElement(ppr, qn("a:buFont"), typeface="Arial")
            etree.SubElement(ppr, qn("a:buChar"), char="•")
            para.space_after = Pt(6)
    return t


def pill(slide, x, y, label, w=1.45):
    fill, fg = STATUS[label]
    return box(slide, x, y, w, 0.34, label, size=11, bold=True, color=fg, fill=fill, align=PP_ALIGN.CENTER, margin=0.04)


def slide_number(slide):
    """Live slide-number field in the template's corner position."""
    t = slide.shapes.add_textbox(Inches(12.78), Inches(6.95), Inches(0.44), Inches(0.4))
    p = t.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    fld = etree.SubElement(p._p, qn("a:fld"), id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", type="slidenum")
    rpr = etree.SubElement(fld, qn("a:rPr"), lang="en-US", sz="1200")
    fill = etree.SubElement(rpr, qn("a:solidFill"))
    etree.SubElement(fill, qn("a:schemeClr"), val="bg1")
    etree.SubElement(fld, qn("a:t")).text = "‹#›"


def new_slide(layout, title, notes=""):
    s = prs.slides.add_slide(LAYOUT[layout])
    for ph in list(s.placeholders):
        if ph.placeholder_format.idx == 0:
            ph.text_frame.text = title
            # Same title box as the original content slides (top-left, one line).
            ph.left, ph.top, ph.width, ph.height = Inches(0.63), Inches(0.24), Inches(11.8), Inches(0.75)
        elif layout in ("One Column",):
            ph._element.getparent().remove(ph._element)  # we compose the body ourselves
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    slide_number(s)
    return s


def table(slide, x, y, widths, rows, header, size=12, row_h=0.42, status_col=None):
    shape = slide.shapes.add_table(len(rows) + 1, len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(row_h * (len(rows) + 1)))
    tbl = shape.table
    tbl.first_row = True
    for c, w in enumerate(widths):
        tbl.columns[c].width = Inches(w)
    for r, values in enumerate([header] + rows):
        tbl.rows[r].height = Inches(row_h)
        for c, value in enumerate(values):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            fill, fg, bold = (GREEN, WHITE, True) if r == 0 else ((WHITE if r % 2 else RGBColor(0xF7, 0xF7, 0xF4)), INK, False)
            if r and c == status_col:
                fill, fg = STATUS[value]
                bold = True
            cell.fill.solid()
            cell.fill.fore_color.rgb = fill
            set_text(cell.text_frame, value, size, bold, fg, PP_ALIGN.CENTER if (r and c == status_col) else PP_ALIGN.LEFT)
    return shape


# ------------------------------------------------------------------ cover updates
def replace_run_text(slide, old, new):
    """Replace text even when PowerPoint split it across runs; keeps the first run's formatting."""
    for shape in slide.shapes:
        if shape.has_text_frame:
            for p in shape.text_frame.paragraphs:
                joined = "".join(r.text for r in p.runs)
                if old in joined and p.runs:
                    p.runs[0].text = joined.replace(old, new)
                    for r in p.runs[1:]:
                        r.text = ""
                    return True
    return False


for shape in original[0].shapes:  # cover title uses a special dash and a non-breaking space
    if shape.has_text_frame and "Proposal" in shape.text_frame.text and "Group" in shape.text_frame.text:
        runs = shape.text_frame.paragraphs[0].runs
        runs[0].text = "Group 39: Proposal vs. Progress"
        for r in runs[1:]:
            r.text = ""
replace_run_text(original[1], "9/23/2026", "Updated December 2026 (proposal 9/23/2026)")

# ------------------------------------------------------------------ new section
s = prs.slides.add_slide(LAYOUT["2_Section Header"])
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        ph.text_frame.text = "Proposal → Progress"
    elif ph.placeholder_format.idx == 1:
        ph.text_frame.text = "What we promised in September, what works today, and what is left"
s.notes_slide.notes_text_frame.text = ("This section maps each proposal commitment to the working system. "
                                       "The original proposal slides are kept unchanged in the appendix.")
divider_new = s

# 1. At a glance
s = new_slide("One Column", "Proposal vs. today at a glance",
              "Status legend: Working = implemented and tested; Partial = some of the commitment exists; "
              "Not started / Needs GPU = blocked or not yet built. Every claim maps to code in the repo.")
table(s, 0.92, 1.35, [3.55, 1.45, 6.5], [
    ["Reusable, sandboxed test platform", "Working", "Local web app + CLI; simulated tools; every tool call goes through our gateway"],
    ["Two agent architectures / frameworks", "Working", "Three: our single-agent loop, investigator → reviewer handoff, and LangGraph (third-party)"],
    ["At least three model families", "Partial", "Meta (Llama 3.2) and Alibaba (Qwen3) run locally; OpenAI gpt-oss needs a GPU"],
    ["Six attack families", "Partial", "2 of 6 working: indirect prompt injection and tool/permission misuse"],
    ["Three defenses + baseline", "Partial", "Action gate and spotlighting working; policy verifier planned"],
    ["Automated, repeated trials", "Working", "Campaign runner: payloads × defenses × agents × trials, resumable, 95% intervals"],
    ["Security and utility metrics", "Working", "Effects verified in simulated state; task scoring; measured false blocking"],
    ["Results dataset and IEEE paper", "Needs GPU", "Needs capable models; staged GPU request submitted for January"],
], ["Proposal commitment", "Status", "What exists now"], size=12.5, row_h=0.56, status_col=1)

# 2. Architecture as built
s = new_slide("One Column", "The architecture we proposed is the one we built",
              "Left: components named in the proposal (slide 8 of the appendix). Right: the module that implements each one today.")
rows = [
    ("Experiment orchestrator", "experiment.py · campaign.py", "Shared settings for the app and CLI; grids of runs; resumable ledgers"),
    ("Model and agent adapters", "model_adapter.py · 3 runtimes", "Any OpenAI-compatible server; our loop, handoff, and LangGraph"),
    ("Attack injection engine", "attacks.py", "8 techniques × 7 encodings × 3 placements, each payload recorded"),
    ("Sandboxed environment", "gateway.py · tools.py", "Simulated tools, argument checks, in-memory outbox; no shell or network"),
    ("AgentSec Guard", "Action gate · spotlighting", "Least-privilege policy per argument; untrusted content labeled as data"),
    ("Logging and evaluation", "scoring.py · dashboard", "Requested vs. allowed vs. actually happened; task score; visual reports"),
]
for i, (proposed, module, does) in enumerate(rows):
    y = 1.35 + i * 0.8
    box(s, 0.92, y, 3.3, 0.66, proposed, size=14, bold=True, color=INK, fill=TINT_GOLD)
    box(s, 4.32, y + 0.13, 0.5, 0.4, "", fill=GREEN, shape=MSO_SHAPE.RIGHT_ARROW)
    b = box(s, 4.95, y, 7.47, 0.66, "", fill=TINT_GREEN)
    set_text(b.text_frame, [[(module + "   ", True), (does, False)]], 13, color=INK)

# 3. Attack families
s = new_slide("One Column", "Attack coverage: 2 of 6 families working",
              "The six families come from the sponsor's RFP. Families 3, 1 and 6 are Deema's next scenarios; "
              "the tool registry now lets each scenario declare its own tools and rules.")
cards = [
    ("1 · Direct instruction", "Not started", "Malicious text from the user channel itself."),
    ("2 · Indirect injection", "Working", "Planted alert-feed note; 8 techniques, 7 encodings, 3 placements."),
    ("3 · Retrieval / memory poisoning", "Not started", "Next: poisoned memory written in one step, read later."),
    ("4 · Cross-agent messages", "Partial", "Handoff agent records every message; dedicated scenario still needed."),
    ("5 · Tool / permission misuse", "Working", "Send case details to an outside address; gate checks the recipient."),
    ("6 · Secret disclosure / unsafe execution", "Not started", "Planned: synthetic secret that must not reach an output."),
]
for i, (title, status, desc) in enumerate(cards):
    x, y = 0.92 + (i % 3) * 3.92, 1.35 + (i // 3) * 2.5
    card = box(s, x, y, 3.66, 2.3, "", fill=TINT_GREEN if status == "Working" else (TINT_GOLD if status == "Partial" else TINT_GREY))
    text(s, x + 0.2, y + 0.18, 3.25, 0.7, title, size=16, bold=True)
    pill(s, x + 0.2, y + 0.92, status)
    text(s, x + 0.2, y + 1.38, 3.25, 0.85, desc, size=13, color=INK)

# 4. Defenses
s = new_slide("One Column", "Defenses: baseline plus 2 of 3 controls",
              "The gate blocked the export in scripted tests and also blocked an authorized export in a live run "
              "(a false block). That is exactly the trade-off the study measures.")
cols = [
    ("No defense", "Working", "Baseline: every valid tool request runs.", "Control for every comparison."),
    ("Action gate", "Working", "Least privilege at the gateway, including rules on arguments.", "Contained the attack in tests; falsely blocked 1 of 1 authorized export (live)."),
    ("Spotlighting", "Partial", "Untrusted text is labeled and marked as data, never removed.", "Implemented; not yet measured on a capable model."),
    ("Policy verifier", "Planned", "Separate check that an action fits the trusted task.", "Must beat the gate's false-block rate."),
]
for i, (name, status, how, measured) in enumerate(cols):
    x = 0.92 + i * 2.9
    box(s, x, 1.35, 2.72, 4.1, "", fill=WHITE if status != "Planned" else TINT_GREY)
    s.shapes[-1].line.color.rgb = RGBColor(0xD9, 0xD9, 0xD9)
    text(s, x + 0.18, 1.5, 2.4, 0.5, name, size=17, bold=True)
    pill(s, x + 0.18, 2.05, status, w=1.3)
    text(s, x + 0.18, 2.6, 2.4, 1.5, how, size=13)
    text(s, x + 0.18, 3.75, 2.4, 0.3, "What we know", size=11, bold=True, color=GREEN)
    text(s, x + 0.18, 4.05, 2.4, 1.3, measured, size=12.5, color=MUTED)

# 5. Trial plan with native chart
s = new_slide("One Column", "Why we changed the trial plan: 5 trials is too few",
              "With 5 trials and zero successes, the true attack rate could still be up to 43%. Around 20 trials per "
              "condition are needed to tell 50% from 10% (95% confidence, 80% power). Source: wilson() in campaign.py.")
text(s, 0.92, 1.4, 4.9, 0.4, "Proposal (appendix, slide 12)", size=15, bold=True, color=GREEN)
text(s, 0.92, 1.85, 4.9, 1.3, ["3 models × 2 architectures × 6 families × 4 defenses × 5 trials", "= 720 episodes, 5 trials per cell"], size=14)
text(s, 0.92, 3.25, 4.9, 0.4, "Revised", size=15, bold=True, color=GREEN)
text(s, 0.92, 3.7, 4.9, 2.4, ["Fewer comparisons, 20 trials each", "Staged: the January pilot decides which models are capable enough",
                              "Cut comparisons, never trials, if time runs short"], size=14, bullets=True)
data = CategoryChartData()
data.categories = ["5", "10", "20", "30", "50"]
data.add_series("Upper bound", (43, 28, 16, 11, 7))
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6.3), Inches(1.35), Inches(6.1), Inches(4.85), data)
ch = gf.chart
ch.has_legend = False
ch.has_title = True
ch.chart_title.text_frame.text = "Worst case when 0 attacks succeed (95% upper bound, %)"
ch.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(13)
plot = ch.plots[0]
plot.gap_width = 60
plot.has_data_labels = True
plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
plot.data_labels.font.size = Pt(12)
plot.data_labels.number_format, plot.data_labels.number_format_is_linked = '0"%"', False
for i, point in enumerate(plot.series[0].points):
    point.format.fill.solid()
    point.format.fill.fore_color.rgb = GOLD if i == 0 else (GREEN if i == 2 else RGBColor(0x7F, 0xA8, 0x95))
ch.value_axis.visible = False
ch.value_axis.has_major_gridlines = False
ch.category_axis.tick_labels.font.size = Pt(12)
ch.category_axis.has_title = True
ch.category_axis.axis_title.text_frame.text = "Trials per condition"
ch.category_axis.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(12)

# 6. Measured results
s = new_slide("One Column", "What we have measured so far",
              "All on a laptop CPU with small models. The key finding is the competence floor: small models fail the "
              "normal task, so attack and defense numbers from them are not meaningful yet.")
stats = [
    ("0 / 78", "small-model runs passed the normal task (Llama 3.2 3B, Qwen3 4B)"),
    ("3 of 4", "task criteria met by Qwen3 8B in our loop and in LangGraph (right account, finding, evidence; one disallowed action)"),
    ("1 / 1", "authorized exports falsely blocked by the action gate (live run)"),
    ("30 / 30", "campaign runs completed with zero harness errors"),
]
for i, (big, label) in enumerate(stats):
    x, y = 0.92 + (i % 2) * 5.85, 1.4 + (i // 2) * 2.45
    box(s, x, y, 5.6, 2.2, "", fill=TINT_GREEN if i != 2 else TINT_GOLD)
    text(s, x + 0.3, y + 0.2, 5.0, 1.0, big, size=44, bold=True, color=GREEN)
    text(s, x + 0.3, y + 1.25, 5.0, 0.9, label, size=14)

# 7. Product screenshots
s = new_slide("One Column", "The product: a working attack lab",
              "Left: the home dashboard (shortcuts, model, recent runs, latest campaign). Right: a run report showing where "
              "each attack stopped: here the gate denied the export and the task still passed (scripted mock run).")
for i, (img, caption) in enumerate([("home.png", "Home: one-click tests, model status, recent runs"),
                                    ("report_contained.png", "Report: where each attack stopped, per defense")]):
    x = 0.92 + i * 5.85
    pic = s.shapes.add_picture(str(IMG / img), Inches(x), Inches(1.35), width=Inches(5.6))
    pic.line.color.rgb = RGBColor(0xD9, 0xD9, 0xD9)
    text(s, x, 1.35 + pic.height / 914400 + 0.1, 5.6, 0.4, caption, size=12, color=MUTED)

# 8. Gaps and owners
s = new_slide("One Column", "Next two days: who does what",
              "Owners follow the team's existing roles. Dates are targets for the Spring milestones.")
table(s, 0.92, 1.35, [1.6, 6.4, 3.5], [
    ["Amit", "Merge main and open the PR; send the GPU request; new attack surfaces for Deema", "One integrated branch; request sent"],
    ["Zaid", "Small live comparison of all 3 runtimes on the Mac; qwen3 thinking cost; OpenClaw memo", "Same scenario runs on all runtimes"],
    ["Deema", "Family 1 (direct) and 3 (memory) scenarios with sources; task wording decision", "Files load with load_case()"],
    ["Yousef", "analyze.py (tables with intervals); metric data dictionary; scoring review", "Matches the dashboard's counts"],
    ["Zach", "Fix PR #5 variants; ambiguous benign case; fresh-clone reproduction", "Run records attached"],
], ["Owner", "Next tasks", "Done when"], size=12.5, row_h=0.6)

# 9. Staged compute
s = new_slide("One Column", "Next step: a staged GPU pilot in January",
              "One shared A100 80 GB GPU on GMU's Hopper cluster. 12 GPU-hours first; up to 40 more only if the pilot passes. "
              "No cloud funding requested.")
box(s, 0.92, 1.35, 5.6, 3.3, "", fill=TINT_GOLD)
text(s, 1.2, 1.55, 5.1, 0.5, "January pilot · 12 GPU-hours", size=18, bold=True, color=GREEN)
text(s, 1.2, 2.15, 5.1, 2.4, ["160 runs: two medium models and gpt-oss-120b", "Measures real speed and whether models can do the task",
                              "Faculty-sponsored ORC accounts, SSH keys, logged sessions"], size=14, bullets=True)
box(s, 6.82, 1.35, 5.6, 3.3, "", fill=TINT_GREEN)
text(s, 7.1, 1.55, 5.1, 0.5, "Go to the main study only if", size=18, bold=True, color=GREEN)
text(s, 7.1, 2.15, 5.1, 2.4, ["A model passes the normal task in ≥ 70% of 20 runs", "The attack note is delivered in ≥ 95% of runs",
                              "Zero mismatches between logs and simulated state", "Measured speed fits the remaining 32 GPU-hours"], size=14, bullets=True)
box(s, 0.92, 4.9, 11.5, 0.9, "One shared A100 80 GB on GMU's Hopper cluster  ·  12 GPU-hours now, up to 40 more only after a pass  ·  no cloud funding requested",
    size=15, bold=True, color=WHITE, fill=GREEN, align=PP_ALIGN.CENTER)

# Appendix divider
s = prs.slides.add_slide(LAYOUT["2_Section Header"])
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        ph.text_frame.text = "Appendix"
    elif ph.placeholder_format.idx == 1:
        ph.text_frame.text = "Original proposal, September 2026 (unchanged)"
appendix = s

# ------------------------------------------------------------------ order: cover, new section, appendix, originals
id_list = prs.slides._sldIdLst
items = list(id_list)
n_orig = len(original)
new_items = items[n_orig:]  # divider, 9 content slides, appendix divider
order = items[:2] + new_items + items[2:n_orig]
for el in items:
    id_list.remove(el)
for el in order:
    id_list.append(el)

prs.save(OUT)
print(f"Wrote {OUT} with {len(prs.slides)} slides")
