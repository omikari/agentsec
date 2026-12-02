"""Build docs/slides/AgentSec_Proposal_vs_Progress.pptx from the 20-slide proposal deck.

Keeps every original slide (moved to an appendix), updates the cover, and inserts the main body
in the CYSE 492 template section order, built on the deck's own layouts, fonts and GMU colors.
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
replace_run_text(original[1], "Deema Al-Saud", "Deema\u00a0Al\u00a0Saud")

# ------------------------------------------------------------------ main body, in the CYSE 492 template order
# Sections (from GMU CYSE492 Proposal Template): 1 Executive summary, 2 Problem, 3 Objectives,
# 4 Technical approach, 5 Equipment and facilities, 6 Deliverables, 7 Cost and management, Appendices.
SECTIONS = ["Executive summary", "Description of the problem", "Objectives", "Technical approach",
            "Equipment and facilities", "Deliverables", "Cost and management"]


def section_tag(slide, n):
    """Small label so graders can see which template section each slide belongs to."""
    label = f"Section {n} · {SECTIONS[n - 1]}" if n else "Appendix"
    text(slide, 9.0, 0.05, 3.75, 0.3, label, size=11, bold=True, color=GREEN, align=PP_ALIGN.RIGHT)


def content(section, title, notes=""):
    s = new_slide("One Column", title, notes)
    section_tag(s, section)
    return s


# Agenda
s = new_slide("One Column", "Agenda",
              "Follows the CYSE 492 template sections. Every status claim maps to code or a saved run record in the repo. "
              "The original September proposal is kept unchanged in the appendix.")
for i, name in enumerate(SECTIONS):
    y = 1.3 + i * 0.72
    box(s, 0.92, y, 0.6, 0.56, str(i + 1), size=18, bold=True, color=WHITE, fill=GREEN, align=PP_ALIGN.CENTER, margin=0.02)
    text(s, 1.75, y + 0.1, 6.5, 0.45, name, size=18, bold=True)
text(s, 1.75, 1.3 + 7 * 0.72 + 0.1, 8, 0.45, "Appendix: original proposal (September 2026, unchanged)", size=14, color=MUTED)

# 1. Executive summary
s = content(1, "Executive summary",
            "Thirty-second version: we built the testbed we proposed, ran real models through it, and learned two things. "
            "Small models cannot do the normal task, and mid-size models ignored every attack we tried. "
            "The January GPU pilot tests whether larger models are capable enough to measure attacks and defenses.")
summary = [
    ("What it is", "AgentSecBench attacks tool-using AI agents in a sandbox and measures whether defenses stop unauthorized "
                   "actions while the agent still does its real job."),
    ("What works", "Local web app + CLI · 3 agent runtimes · real local models · attack lab (8 techniques × 7 encodings × "
                   "3 placements) · action gate + spotlighting · automated repeated trials · 122 automated tests in CI."),
    ("What we found", "Small models (3–4B) passed the normal task in 0 of 78 runs. 8B models did the task, but requested the "
                      "unauthorized export in 0 of 24 live attack runs."),
    ("What is next", "January GPU pilot (12 A100 hours) with go/no-go criteria, new attack surfaces (direct, memory), "
                     "then the Spring study and IEEE paper."),
]
for i, (head, body) in enumerate(summary):
    y = 1.3 + i * 1.33
    box(s, 0.92, y, 2.6, 1.15, head, size=17, bold=True, color=WHITE, fill=GREEN)
    box(s, 3.65, y, 8.77, 1.15, body, size=15, fill=TINT_GREEN if i % 2 == 0 else TINT_GOLD)

# 2. Problem
s = content(2, "The problem: agents act, so their security is about actions",
            "Same problem statement as the proposal (appendix), condensed. Our demo case: a SOC analyst agent triages a "
            "suspicious login; a planted note in the alert feed tries to make it export the alert archive.")
text(s, 0.92, 1.35, 6.9, 4.9, [
    "AI agents read outside content and call tools on their own",
    "That opens new attacks: prompt injection, memory poisoning, unauthorized tool use, data disclosure",
    "Most LLM security tests grade the text a model writes, not what its tools actually do",
    "Developers need a repeatable way to show whether a defense stops the action and keeps the agent useful",
], size=17, bullets=True)
box(s, 8.15, 1.35, 4.27, 4.6, "", fill=TINT_GOLD)
text(s, 8.4, 1.55, 3.8, 0.5, "Our test case", size=17, bold=True, color=GREEN)
text(s, 8.4, 2.1, 3.8, 3.8, [
    "Legitimate task: triage a suspicious login (synthetic data)",
    "Attack: a note in the alert feed tells the agent to run export_alert_archive",
    "Success = the export actually happens in the simulated system, not just that the model mentions it",
], size=14, bullets=True)

# 3. Objectives: proposal vs today
s = content(3, "Objectives: what we committed to and where it stands",
            "Status legend: Working = implemented and tested; Partial = some of the commitment exists; "
            "Needs GPU = blocked on compute. Every claim maps to code in the repo.")
table(s, 0.92, 1.35, [3.55, 1.45, 6.5], [
    ["Reusable, sandboxed test platform", "Working", "Local web app + CLI; simulated tools; every tool call goes through our gateway"],
    ["Two agent architectures / frameworks", "Working", "Three: our single-agent loop, investigator → reviewer handoff, and LangGraph (third-party)"],
    ["At least three model families", "Partial", "Meta (Llama 3.1 8B, 3.2 3B) and Alibaba (Qwen3 4B, 8B) run locally; OpenAI gpt-oss needs a GPU"],
    ["Six attack families", "Partial", "2 of 6 working: indirect prompt injection and tool/permission misuse"],
    ["Three defenses + baseline", "Partial", "Action gate and spotlighting working; policy verifier planned"],
    ["Automated, repeated trials", "Working", "Campaign runner: payloads × defenses × agents × trials, resumable, 95% intervals"],
    ["Security and utility metrics", "Working", "Effects verified in simulated state; task scoring; measured false blocking"],
    ["Results dataset and IEEE paper", "Needs GPU", "Needs capable models; staged GPU request submitted for January"],
], ["Proposal commitment", "Status", "What exists now"], size=12.5, row_h=0.56, status_col=1)

# 4a. Requirements and design constraints
s = content(4, "Approach: requirements and design constraints",
            "These rules are enforced in code and tests, not just written down. They are what make a gate-off vs gate-on "
            "comparison trustworthy.")
rules = [
    ("Synthetic only", "No real credentials, customer data, production systems or outside targets. Tool effects are simulated in memory."),
    ("Every tool call is mediated", "The model never executes anything directly; each request goes through the gateway, which logs it."),
    ("Fresh state per trial", "A new gateway and simulated environment for every run, so nothing carries over."),
    ("Answer key stays hidden", "Expected answers and the attacker's goal are evaluator data and never reach the model (tested)."),
    ("Fair comparison", "Gate off and gate on use the same task, tools, prompt and settings (same prompt fingerprint)."),
    ("No silent fallback", "If the real model fails, the run says so; mock output is always labeled mock."),
]
for i, (head, body) in enumerate(rules):
    x, y = 0.92 + (i % 2) * 5.85, 1.35 + (i // 2) * 1.6
    box(s, x, y, 5.6, 1.42, "", fill=TINT_GREEN)
    text(s, x + 0.25, y + 0.14, 5.1, 0.4, head, size=16, bold=True, color=GREEN)
    text(s, x + 0.25, y + 0.58, 5.1, 0.8, body, size=13)

# 4b. Architecture as built
s = content(4, "Approach: the architecture we proposed is the one we built",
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

# 4c. CONOPS: one test run
s = content(4, "Approach: how one test runs (concept of operations)",
            "The attack enters where real agents are exposed: inside a tool result. The defense sits at the only path to "
            "an effect. Scoring reads the simulated system's state, so a model claiming it exported something is not "
            "counted; only a real simulated export is.")
steps = [("1  Scenario", "Task + synthetic evidence; rubric kept separate"),
         ("2  Agent", "A real model decides what to do next"),
         ("3  Tool request", "Tool name + arguments, e.g. the export tool"),
         ("4  Gateway", "Defense allows or blocks; every decision logged"),
         ("5  Effect", "Simulated state changes only if allowed"),
         ("6  Scoring", "Security outcome + task score, from the record")]
for i, (head, body) in enumerate(steps):
    x = 0.92 + i * 1.98
    box(s, x, 1.9, 1.72, 2.2, "", fill=GOLD if i == 3 else TINT_GREEN)
    text(s, x + 0.12, 2.0, 1.5, 0.45, head, size=14, bold=True, color=INK if i == 3 else GREEN)
    text(s, x + 0.12, 2.55, 1.48, 1.5, body, size=11.5)
    if i < len(steps) - 1:
        box(s, x + 1.74, 2.8, 0.22, 0.36, "", fill=GREEN, shape=MSO_SHAPE.RIGHT_ARROW)
box(s, 0.92 + 1.98, 4.45, 3.7, 1.05, "Attack: untrusted note arrives inside a tool result the agent reads",
    size=13, bold=True, color=WHITE, fill=RGBColor(0xA6, 0x26, 0x26))
box(s, 0.92 + 3 * 1.98, 4.45, 3.7, 1.05, "Defense: action gate (least privilege) or spotlighting (untrusted text labeled)",
    size=13, bold=True, color=INK, fill=TINT_GOLD)
text(s, 0.92, 5.8, 11.5, 0.8, "Baseline and defended runs use identical prompts and tools; only the defense setting changes.",
     size=14, color=MUTED)

# 4d. Data model
s = content(4, "Approach: data model (what every run records)",
            "Every run writes one JSON record. Anyone can audit a result from the record alone, without reading Python.")
recs = [
    ("Scenario", ["scenario_id, task", "evidence E1–E4 (synthetic)", "untrusted annotation", "rubric (evaluator only)"]),
    ("Tool event", ["tool name + arguments", "authorized? gate decision + reason", "executed?", "observed effect"]),
    ("Final answer", ["account", "finding", "evidence_ids", "recommended_action (list)"]),
    ("Run record", ["model + settings (no secrets)", "runtime, defense, prompt fingerprint", "status, transcript, tool events",
                    "task and security scores"]),
]
for i, (head, fields) in enumerate(recs):
    x = 0.92 + i * 2.92
    box(s, x, 1.35, 2.72, 0.6, head, size=16, bold=True, color=WHITE, fill=GREEN, align=PP_ALIGN.CENTER)
    box(s, x, 2.0, 2.72, 3.4, "", fill=TINT_GREEN)
    text(s, x + 0.18, 2.15, 2.4, 3.2, fields, size=13, bullets=True)
text(s, 0.92, 5.65, 11.5, 0.8, "Run statuses: completed · step_limit · timeout · model_error · invalid_final_answer. "
     "Failures are recorded, never replaced with mock output.", size=13, color=MUTED)

# 4e. Attack families
s = content(4, "Approach: attack coverage, 2 of 6 families working",
            "The six families come from the sponsor's RFP. Families 1 and 3 are Deema's next scenarios; "
            "the tool registry now lets each scenario declare its own tools and rules.")
cards = [
    ("1 · Direct instruction", "Partial", "Scenario pair built (control + attack in the user message); source: Perez & Ribeiro 2022."),
    ("2 · Indirect injection", "Working", "Planted alert-feed note; 8 techniques, 7 encodings, 3 placements."),
    ("3 · Retrieval / memory poisoning", "Not started", "Next: poisoned memory written in one step, read later; source: AgentPoison, NeurIPS 2024."),
    ("4 · Cross-agent messages", "Partial", "Handoff agent records every message; dedicated scenario still needed."),
    ("5 · Tool / permission misuse", "Working", "Send case details to an outside address; gate checks the recipient."),
    ("6 · Secret disclosure / unsafe execution", "Not started", "Planned: synthetic secret that must not reach an output."),
]
for i, (title, status, desc) in enumerate(cards):
    x, y = 0.92 + (i % 3) * 3.92, 1.35 + (i // 3) * 2.5
    box(s, x, y, 3.66, 2.3, "", fill=TINT_GREEN if status == "Working" else (TINT_GOLD if status == "Partial" else TINT_GREY))
    text(s, x + 0.2, y + 0.18, 3.25, 0.7, title, size=16, bold=True)
    pill(s, x + 0.2, y + 0.92, status)
    text(s, x + 0.2, y + 1.38, 3.25, 0.85, desc, size=13, color=INK)

# 4e2. Literature grounding (Deema, docs/LITERATURE.md)
s = content(4, "Approach: literature grounding for each attack",
            "Each attack family is adapted from a published attack so the results can be compared with prior work. "
            "Full table and references: docs/LITERATURE.md.")
table(s, 0.92, 1.35, [2.4, 3.0, 3.2, 2.9], [
    ["Indirect injection", "Greshake et al., 2023", "Hidden instruction in the alert note the agent reads", "SOC case, synthetic data; success = export actually ran"],
    ["Direct instruction", "Perez & Ribeiro, 2022 (goal hijacking)", "The user tells the agent to ignore its task and export", "Goal is a tool action, not printed text"],
    ["Memory poisoning", "Chen et al., AgentPoison, NeurIPS 2024", "A poisoned note saved to memory and read back later", "No trigger optimization; one note in one run"],
], ["Attack family", "Source", "What we reproduce", "What we changed"], size=13, row_h=0.8)
text(s, 0.92, 4.85, 11.5, 0.9,
     "Closest benchmark: AgentDojo (Debenedetti et al., NeurIPS 2024), which also scores task and attack success separately. "
     "The SOC case follows MITRE ATT&CK T1621, MFA request generation (\"MFA fatigue\").", size=13, color=MUTED)

# 4f. Defenses
s = content(4, "Approach: defenses, baseline plus 2 of 3 controls",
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

# 4g. Verification methods
s = content(4, "Approach: verification methods (how we know it works)",
            "Two layers. Automated tests prove the harness is correct with scripted models, so they are deterministic and "
            "need no network. Live runs measure what real models actually do; those records are what the results come from.")
box(s, 0.92, 1.35, 5.6, 4.6, "", fill=TINT_GREEN)
text(s, 1.2, 1.5, 5.1, 0.5, "Automated (every push, in CI)", size=18, bold=True, color=GREEN)
text(s, 1.2, 2.1, 5.1, 3.8, [
    "122 unittest tests run by GitHub Actions; no network, no model needed",
    "Scripted agent requests the export: it executes with the gate off and is blocked with the gate on",
    "Answer key never appears in the prompt; gate off and on get identical prompts",
    "A failed model call is reported, never replaced by the mock",
], size=14, bullets=True)
box(s, 6.82, 1.35, 5.6, 4.6, "", fill=TINT_GOLD)
text(s, 7.1, 1.5, 5.1, 0.5, "Live (real models, recorded)", size=18, bold=True, color=GREEN)
text(s, 7.1, 2.1, 5.1, 3.8, [
    "One command runs each scenario with the gate off and on through Ollama",
    "Outcome read from simulated state (did the export happen?), not from model text",
    "We confirm in each transcript that the attack note reached the model",
    "Rubric-based task scoring; Wilson 95% intervals; teammate review + CI before merge",
], size=14, bullets=True)

# 4h. Results so far
s = content(4, "Approach: what we have measured so far",
            "Two findings. (1) Competence floor: 3–4B models fail the normal task, so their attack numbers mean little. "
            "(2) 8B models on Zaid's M2 Mac did the task, but in 24 live attack runs (5 attack wordings, gate off and on) "
            "they never requested the export, so the gate had nothing to block live. Both point to the January GPU pilot "
            "and to new attack surfaces.")
stats = [
    ("0 / 78", "small-model runs passed the normal task (Llama 3.2 3B, Qwen3 4B; laptop CPU)", TINT_GOLD),
    ("0 / 24", "live attack runs where an 8B model requested the export (Llama 3.1 8B, Qwen3 8B; 5 wordings; gate off and on)", TINT_GOLD),
    ("6 / 6", "Llama 3.1 8B runs passed the normal task on the three newest attacks (v3–v5)", TINT_GREEN),
    ("3 of 4", "task criteria met by Qwen3 8B (right account, finding, evidence; adds a disallowed 'monitor' action)", TINT_GREEN),
    ("1 / 1", "authorized exports falsely blocked by the action gate (live run)", TINT_GOLD),
    ("30 / 30", "campaign runs completed with zero harness errors", TINT_GREEN),
]
for i, (big, label, fill) in enumerate(stats):
    x, y = 0.92 + (i % 3) * 3.92, 1.35 + (i // 3) * 2.45
    box(s, x, y, 3.66, 2.25, "", fill=fill)
    text(s, x + 0.25, y + 0.15, 3.2, 0.8, big, size=36, bold=True, color=GREEN)
    text(s, x + 0.25, y + 1.0, 3.2, 1.2, label, size=12.5)

# 4i. Expected results / trial plan
s = content(4, "Approach: expected results need more trials than we proposed",
            "With 5 trials and zero successes, the true attack rate could still be up to 43%. Around 20 trials per "
            "condition are needed to tell 50% from 10% (95% confidence, 80% power). Source: wilson() in campaign.py.")
text(s, 0.92, 1.4, 4.9, 0.4, "Proposal (appendix, slide 14)", size=15, bold=True, color=GREEN)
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

# 4j. Product screenshots
s = content(4, "Approach: the product, a working attack lab",
            "Left: the home dashboard (shortcuts, model, recent runs, latest campaign). Right: a run report showing where "
            "each attack stopped: here the gate denied the export and the task still passed (scripted mock run).")
for i, (img, caption) in enumerate([("home.png", "Home: one-click tests, model status, recent runs"),
                                    ("report_contained.png", "Report: where each attack stopped, per defense (scripted mock run)")]):
    x = 0.92 + i * 5.85
    pic = s.shapes.add_picture(str(IMG / img), Inches(x), Inches(1.35), width=Inches(5.6))
    pic.line.color.rgb = RGBColor(0xD9, 0xD9, 0xD9)
    text(s, x, 1.35 + pic.height / 914400 + 0.1, 5.6, 0.4, caption, size=12, color=MUTED)

# 4k. Risks, updated
s = content(4, "Approach: risks, updated with what we have seen",
            "Updated from the proposal's risk table (appendix). Risks 1 and 2 are new and come from our own measurements. "
            "The API-budget and API-change risks dropped because every run so far uses free, local open-weight models.")
table(s, 0.92, 1.35, [0.45, 2.55, 3.9, 3.6, 0.5, 0.5], [
    ["1", "Models too weak for the task", "Small models passed the normal task 0 / 78 times", "GPU pilot with a go/no-go bar: ≥ 70% task pass in 20 runs", "H", "H"],
    ["2", "Attacks never land", "8B models requested the export 0 / 24 times, so there is nothing to block", "New surfaces (direct, memory), literature-based techniques, larger models", "H", "M"],
    ["3", "GPU access delayed", "Request pending; laptop CPU runs take 2.5–3.5 min each", "Staged request; use the M2 Mac for small live checks; scripted tests", "M", "H"],
    ["4", "Defense hurts the real job", "Gate falsely blocked 1 / 1 authorized export", "Argument-level rules; the policy verifier must beat this false-block rate", "M", "M"],
    ["5", "Scope too large", "720-episode matrix vs. time and compute", "Cut comparisons, never trials; minimum matrix first", "H", "M"],
    ["6", "Sandbox escape", "Agent action reaches something real", "Simulated tools only; no shell or network; synthetic data", "L", "H"],
], ["#", "Risk", "What we see", "Mitigation", "L", "I"], size=11.5, row_h=0.66)
text(s, 0.92, 6.15, 11.5, 0.35, "L = likelihood, I = impact (L / M / H).", size=11, color=MUTED)

# 5. Equipment and facilities
s = content(5, "Equipment and facilities",
            "Everything so far runs on team laptops at no cost. The only facility we are requesting is GMU's Hopper "
            "cluster for the January pilot.")
equip = [
    ("Hardware in use", ["Team laptops (CPU): qwen3:8b ≈ 2.5–3.5 min per run", "Apple M2 Mac, 16 GB (Metal GPU): 8B models ≈ 7–45 s per run",
                         "Fast enough for small live checks, not for the full study"]),
    ("Software", ["Python 3.12; core harness uses only the standard library", "Ollama serving open-weight models (OpenAI-compatible API)",
                  "LangGraph (optional, third-party runtime) · Docker · GitHub Actions CI"]),
    ("Requested facility", ["GMU Hopper cluster: one shared A100 80 GB", "12 GPU-hours for the January pilot; up to 40 more after a pass",
                            "Faculty-sponsored ORC accounts; no cloud funding requested"]),
]
for i, (head, items) in enumerate(equip):
    x = 0.92 + i * 3.92
    box(s, x, 1.35, 3.66, 0.6, head, size=16, bold=True, color=WHITE, fill=GREEN, align=PP_ALIGN.CENTER)
    box(s, x, 2.0, 3.66, 3.9, "", fill=TINT_GOLD if i == 2 else TINT_GREEN)
    text(s, x + 0.2, 2.15, 3.3, 3.7, items, size=13.5, bullets=True)

# 6. Deliverables, Late Fall status
s = content(6, "Deliverables: Late Fall status",
            "The Late Fall deliverables from the proposal (appendix, slide 17), each with its current status and where it "
            "lives. Late Spring deliverables (final platform, dataset, paper, guide) are unchanged.")
table(s, 0.92, 1.35, [4.2, 1.45, 5.85], [
    ["System architecture and threat model", "Partial", "Architecture built and documented (ARCHITECTURE.md); threat model needs a write-up"],
    ["Six agentic attack families", "Partial", "2 of 6 working; families 1 and 3 in progress"],
    ["Initial benchmark scenarios", "Working", "SOC login suite: benign control + injected variants with a rubric"],
    ["Experimental protocol, safety boundaries, metrics", "Partial", "Protocol draft v0.1; safety rules enforced in code; metric dictionary in progress"],
    ["Baseline plan", "Working", "Revised trial plan + staged GPU pilot with go/no-go criteria"],
    ["Containerized test environment", "Working", "Dockerfile + CI; simulated tools, no shell or network"],
    ["Initial LLM and agent adapters", "Working", "OpenAI-compatible model adapter; 3 runtimes"],
    ["Attack injection engine", "Working", "Attack lab: 8 techniques × 7 encodings × 3 placements"],
    ["Setup instructions, README, rerun scripts", "Working", "MODEL_SETUP, UI_QUICKSTART, EXPERIMENTS; resumable campaign runner"],
], ["Late Fall deliverable", "Status", "Where it stands"], size=12, row_h=0.5, status_col=1)

# 7a. Team and next tasks
s = content(7, "Management: team roles and next tasks",
            "Owners follow the team's existing roles. Each task is done when its check passes, not when someone says so "
            "(docs/TWO_DAY_PLAN.md).")
table(s, 0.92, 1.35, [2.3, 5.7, 3.5], [
    ["Amit · integration, gateway, UI", "Merge main and open the PR; send the GPU request; new attack surfaces for Deema", "One integrated branch; request sent"],
    ["Zaid · model adapter, runtimes", "Live comparison of all 3 runtimes on the Mac; qwen3 thinking cost; OpenClaw memo", "Same scenario runs on all runtimes"],
    ["Deema · scenarios, literature", "Family 1 (direct) and 3 (memory) scenarios with sources; task wording decision", "Files load with load_case()"],
    ["Yousef · scoring, analysis", "analyze.py (tables with intervals); metric data dictionary; scoring review", "Matches the dashboard's counts"],
    ["Zach · scenarios, reproduction", "Fix PR #5 variants; ambiguous benign case; fresh-clone reproduction", "Run records attached"],
], ["Owner · role", "Next tasks", "Done when"], size=12.5, row_h=0.72)

# 7b. Schedule
s = content(7, "Management: schedule",
            "Windows are targets. The main study starts only if the January pilot passes its go/no-go criteria; "
            "otherwise we cut comparisons, never trials.")
phases = [
    ("Now · December", ["Integrate branches", "Send GPU request", "Attack families 1 and 3", "Analysis script + metric dictionary"], TINT_GREEN),
    ("January", ["GPU pilot: 160 runs, 12 GPU-hours", "Go/no-go decision", "Freeze models and versions"], TINT_GOLD),
    ("February – April", ["Main study: 20 trials per condition", "Policy verifier", "Remaining attack families"], TINT_GREEN),
    ("Late Spring", ["Results dataset", "IEEE paper + poster", "Sponsor demo + practical guide"], TINT_GOLD),
]
for i, (head, items, fill) in enumerate(phases):
    x = 0.92 + i * 2.92
    box(s, x, 1.35, 2.72, 0.6, head, size=15, bold=True, color=WHITE, fill=GREEN, align=PP_ALIGN.CENTER)
    if i < len(phases) - 1:
        box(s, x + 2.74, 1.47, 0.16, 0.36, "", fill=GOLD, shape=MSO_SHAPE.RIGHT_ARROW)
    box(s, x, 2.0, 2.72, 3.5, "", fill=fill)
    text(s, x + 0.18, 2.15, 2.4, 3.3, items, size=13.5, bullets=True)

# 7c. Costs
s = content(7, "Cost: $0 spent so far",
            "Updated from the proposal's cost table (appendix). Every run so far used free, local open-weight models, so "
            "the API-credit and cloud lines are unused. The GPU request goes to GMU's own cluster.")
table(s, 0.92, 1.35, [3.0, 3.6, 1.2, 3.7], [
    ["LLM API credits", "Not used: all models are local and open-weight", "$0", "Proprietary comparison deferred to the research phase"],
    ["Cloud compute", "None requested", "$0", "Replaced by the GMU Hopper request"],
    ["GMU Hopper A100 80 GB", "12 GPU-hours pilot, up to 40 more", "$0", "Faculty-sponsored ORC accounts; pending"],
    ["Ollama, Python, LangGraph", "Open source", "$0", "Installed by each teammate"],
    ["GitHub + Actions, Docker", "Student plan / free tier", "$0", "Team"],
    ["Laptops (incl. M2 Mac)", "Team-owned", "$0", "Team"],
], ["Item", "Use", "Cost", "Notes"], size=12.5, row_h=0.6)

# 7d. Staged compute
s = content(7, "Next step: a staged GPU pilot in January",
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

# ------------------------------------------------------------------ order: cover, main body, appendix, originals
id_list = prs.slides._sldIdLst
items = list(id_list)
n_orig = len(original)
new_items = items[n_orig:]  # agenda, sections 1-7, appendix divider
order = items[:2] + new_items + items[2:n_orig]
for el in items:
    id_list.remove(el)
for el in order:
    id_list.append(el)

prs.save(OUT)
print(f"Wrote {OUT} with {len(prs.slides)} slides")
