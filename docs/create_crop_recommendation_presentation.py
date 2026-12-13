from pathlib import Path

import numpy as np
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt


OUT = Path(r"C:\Users\acer\Desktop\School\Agri_Directs\docs\crop-recommendation-system-presentation.pptx")

NAVY = RGBColor(25, 62, 82)
GREEN = RGBColor(45, 106, 79)
LIGHT_GREEN = RGBColor(223, 243, 230)
BLUE = RGBColor(49, 92, 155)
LIGHT_BLUE = RGBColor(235, 242, 250)
GOLD = RGBColor(219, 169, 70)
LIGHT_GOLD = RGBColor(250, 244, 225)
RED = RGBColor(171, 82, 67)
LIGHT_RED = RGBColor(251, 238, 234)
WHITE = RGBColor(255, 255, 255)
BLACK = RGBColor(33, 43, 39)
GRAY = RGBColor(96, 112, 105)
LIGHT_GRAY = RGBColor(244, 247, 245)
MID_GRAY = RGBColor(214, 223, 218)

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)


def add_text(slide, text, x, y, w, h, size=20, color=BLACK, bold=False,
             align=PP_ALIGN.LEFT, font="Aptos", valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = valign
    p = frame.paragraphs[0]
    p.text = text
    p.alignment = align
    p.font.name = font
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = color
    return box


def add_rich_text(slide, runs, x, y, w, h, size=18, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    p = frame.paragraphs[0]
    p.alignment = align
    for text, bold, color in runs:
        r = p.add_run()
        r.text = text
        r.font.name = "Aptos"
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
    return box


def add_bullets(slide, bullets, x, y, w, h, size=18, color=BLACK, bullet_indent=0.24):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.clear()
    for i, item in enumerate(bullets):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        p.text = item
        p.level = 0
        p.font.name = "Aptos"
        p.font.size = Pt(size)
        p.font.color.rgb = color
        p.space_after = Pt(9)
        p.text = item
    return box


def add_footer(slide, number, source=""):
    slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(7.22), Inches(13.333), Inches(0.28)).fill.solid()
    footer = slide.shapes[-1]
    footer.fill.fore_color.rgb = NAVY
    footer.line.fill.background()
    add_text(slide, source, 0.45, 7.225, 11.6, 0.20, 8, WHITE)
    add_text(slide, str(number), 12.45, 7.225, 0.4, 0.20, 8, WHITE, True, PP_ALIGN.RIGHT)


def add_title(slide, title, subtitle=None):
    add_text(slide, title, 0.65, 0.42, 12.0, 0.55, 28, NAVY, True)
    slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(1.04), Inches(1.1), Inches(0.07)).fill.solid()
    underline = slide.shapes[-1]
    underline.fill.fore_color.rgb = GOLD
    underline.line.fill.background()
    if subtitle:
        add_text(slide, subtitle, 0.65, 1.12, 12.0, 0.42, 13, GRAY)


def card(slide, x, y, w, h, title, body, accent=GREEN, fill=LIGHT_GREEN):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = accent
    add_text(slide, title, x + 0.18, y + 0.16, w - 0.36, 0.32, 17, accent, True)
    add_text(slide, body, x + 0.18, y + 0.55, w - 0.36, h - 0.68, 14, BLACK)


def add_table(slide, x, y, w, h, data, widths=None, header=True, font_size=12):
    rows, cols = len(data), len(data[0])
    table = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(h)).table
    if widths:
        for i, width in enumerate(widths):
            table.columns[i].width = Inches(width)
    for r in range(rows):
        for c in range(cols):
            cell = table.cell(r, c)
            cell.text = str(data[r][c])
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.04)
            cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if header and r == 0 else (WHITE if r % 2 else LIGHT_GRAY)
            cell.border_color = MID_GRAY if hasattr(cell, "border_color") else MID_GRAY
            p = cell.text_frame.paragraphs[0]
            p.font.name = "Aptos"
            p.font.size = Pt(font_size)
            p.font.bold = bool(header and r == 0)
            p.font.color.rgb = WHITE if header and r == 0 else BLACK
            p.alignment = PP_ALIGN.CENTER
    return table


def arrow(slide, x1, y1, x2, y2, color=GREEN):
    line = slide.shapes.add_shape(MSO_SHAPE.LINE_INVERSE, Inches(x1), Inches(y1), Inches(x2 - x1), Inches(y2 - y1))
    line.line.color.rgb = color
    line.line.width = Pt(2)
    line.line.end_arrowhead = True


# Exact AHP calculations
matrix = np.array([
    [1.0, 3.0, 5.0, 2.0, 4.0],
    [1/3, 1.0, 3.0, 1.0, 2.0],
    [1/5, 1/3, 1.0, 1/2, 1.0],
    [1/2, 1.0, 2.0, 1.0, 2.0],
    [1/4, 1/2, 1.0, 1/2, 1.0],
])
column_sums = matrix.sum(axis=0)
normalized = matrix / column_sums
weights = normalized.mean(axis=1)
weights = weights / weights.sum()
eigen_ratio = (matrix @ weights) / weights
lambda_max = eigen_ratio.mean()
n = matrix.shape[0]
ci = (lambda_max - n) / (n - 1)
ri = 1.12
cr = ci / ri

criteria = ["Demand strength", "Supply stability", "Seasonal fit", "Price opportunity", "Risk balance"]

# Illustrative TOPSIS dataset
dataset = np.array([
    [1.0, 0.80, 1.0, 0.00, 0.75],
    [0.80, 0.60, 0.50, 1.00, 0.50],
    [0.60, 0.90, 0.50, 0.50, 0.80],
], dtype=float)
norms = np.linalg.norm(dataset, axis=0)
norms[norms == 0] = 1
weighted = dataset / norms * weights
positive = weighted.max(axis=0)
negative = weighted.min(axis=0)
d_plus = np.linalg.norm(weighted - positive, axis=1)
d_minus = np.linalg.norm(weighted - negative, axis=1)
topsis = d_minus / (d_plus + d_minus)

slide_no = 1

# 1 Title
slide = prs.slides.add_slide(prs.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb = LIGHT_GRAY
shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(7.5))
shape.fill.solid()
shape.fill.fore_color.rgb = NAVY
shape.line.fill.background()
add_text(slide, "CROP RECOMMENDATION SYSTEM", 0.85, 1.45, 11.7, 0.7, 34, WHITE, True, PP_ALIGN.CENTER)
add_text(slide, "AHP-Weighted TOPSIS Market-Ranking Model", 0.85, 2.22, 11.7, 0.55, 23, RGBColor(188, 220, 200), True, PP_ALIGN.CENTER)
add_text(slide, "Weights, complete calculations, worked examples, implementation, and limitations", 1.3, 3.22, 10.7, 0.55, 18, WHITE, False, PP_ALIGN.CENTER)
shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(5.45), Inches(4.05), Inches(2.43), Inches(0.08))
shape.fill.solid()
shape.fill.fore_color.rgb = GOLD
shape.line.fill.background()
add_text(slide, "Agri-Direct • Academic Presentation", 1.3, 5.35, 10.7, 0.38, 16, RGBColor(210, 224, 216), False, PP_ALIGN.CENTER)
add_footer(slide, slide_no)
slide_no += 1

# 2 Purpose
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Executive Summary", "What the system recommends and how it decides")
card(slide, 0.65, 1.65, 3.85, 1.45, "Purpose", "Rank active commodities using five normalized market criteria.", GREEN, LIGHT_GREEN)
card(slide, 4.74, 1.65, 3.85, 1.45, "Weight Method", "Use an AHP pairwise-comparison matrix to derive criterion weights.", BLUE, LIGHT_BLUE)
card(slide, 8.83, 1.65, 3.85, 1.45, "Ranking Method", "Use TOPSIS to rank crops relative to positive and negative ideal alternatives.", RED, LIGHT_RED)
add_text(slide, "Final weights", 0.65, 3.55, 3.0, 0.35, 18, NAVY, True)
weight_data = [["Criterion", "Weight", "Share"]]
for name, weight in zip(criteria, weights):
    weight_data.append([name, f"{weight:.4f}", f"{weight*100:.2f}%"])
add_table(slide, 0.65, 4.0, 7.2, 2.45, weight_data, [3.5, 1.6, 1.6], font_size=11)
add_rich_text(slide, [
    ("Key result: ", True, NAVY),
    ("Demand strength has the largest weight because the system prioritizes market demand.", False, BLACK),
], 8.25, 4.12, 4.35, 1.25, 17)
add_bullets(slide, [
    "No soil, NPK, pH, rainfall, or temperature inputs.",
    "No training dataset is used to learn weights.",
    "Weights represent expert judgments encoded in the AHP matrix.",
], 8.25, 5.2, 4.35, 1.45, 14)
add_footer(slide, slide_no, "Source: app/services/market_intelligence/criteria_builder.py")
slide_no += 1

# 3 Architecture
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "System Architecture", "From live inventory records to ranked crop recommendations")
steps = [
    ("1", "Inventory Records", "Crop name, quantity, date"),
    ("2", "Five Metrics", "Demand • stability • season • price • risk"),
    ("3", "AHP Weights", "Calculated from pairwise matrix"),
    ("4", "TOPSIS", "Normalize, weight, rank"),
    ("5", "Recommendation", "Score 0–1; display ×100"),
]
xs = [0.55, 3.08, 5.61, 8.14, 10.67]
for i, (num, title, body) in enumerate(steps):
    card(slide, xs[i], 2.05, 2.1, 2.15, f"{num}. {title}", body,
         GREEN if i != 3 else BLUE, LIGHT_GREEN if i != 3 else LIGHT_BLUE)
    if i < 4:
        arrow(slide, xs[i]+2.08, 3.12, xs[i+1]-0.05, 3.12)
card(slide, 2.2, 5.05, 8.93, 1.15, "Output", "A ranked list containing crop, TOPSIS score, seasonal fit, reference price, price basis, and a reason.", GREEN, LIGHT_GREEN)
add_footer(slide, slide_no, "Source: crop_recommendation.py; __init__.py")
slide_no += 1

# 4 Criteria
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "The Five Decision Criteria", "Each criterion produces a value approximately in the range 0–1")
card(slide, 0.65, 1.58, 3.82, 1.42, "1. Demand Strength", "Total quantity normalized against the crop's own average quantity.", GREEN, LIGHT_GREEN)
card(slide, 4.76, 1.58, 3.82, 1.42, "2. Supply Stability", "Measures consistency between the minimum and maximum harvest quantities.", BLUE, LIGHT_BLUE)
card(slide, 8.87, 1.58, 3.82, 1.42, "3. Seasonal Fit", "Compares current-season supply with historical supply across Philippine climate seasons.", GOLD, LIGHT_GOLD)
card(slide, 2.7, 3.35, 3.82, 1.42, "4. Price Opportunity", "Higher normalized reference price receives a higher opportunity score.", RED, LIGHT_RED)
card(slide, 6.81, 3.35, 3.82, 1.42, "5. Risk Balance", "Rewards alignment between relative supply and historical quantity risk.", GREEN, LIGHT_GREEN)
add_text(slide, "All criteria are configured as TOPSIS “max” criteria.", 3.4, 5.35, 6.5, 0.42, 17, NAVY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: crop_recommendation.py lines 132–162")
slide_no += 1

# 5 AHP Pairwise Matrix
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "AHP Pairwise-Comparison Matrix", "The matrix encodes the relative importance of each criterion")
labels = ["Demand", "Stability", "Seasonal", "Price", "Risk"]
data = [["Criterion"] + labels]
for i, label in enumerate(labels):
    data.append([label] + [("1/3" if i == 1 and c == 0 else "1/5" if i == 2 and c == 0 else "1/2" if i == 3 and c == 0 else "1/4" if i == 4 and c == 0 else f"{matrix[i,c]:.4g}") for c in range(5)])
add_table(slide, 0.95, 1.58, 7.25, 3.55, data, [1.85] + [1.08]*5, font_size=11)
card(slide, 8.55, 1.58, 4.15, 1.45, "Row 1 Example", "Demand = 3× stability, 5× seasonal fit, 2× price, and 4× risk.", GREEN, LIGHT_GREEN)
card(slide, 8.55, 3.22, 4.15, 1.45, "Reciprocal Rule", "If A is k times B, then B compared with A is 1/k.", BLUE, LIGHT_BLUE)
add_bullets(slide, [
    "AHP scale: 1 = equal; 3 = moderate; 5 = strong.",
    "Fraction values such as 1/3 and 1/5 represent lower importance.",
], 8.55, 4.95, 4.15, 1.15, 14)
add_footer(slide, slide_no, "Source: criteria_builder.py lines 21–28")
slide_no += 1

# 6 AHP normalization
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "AHP Calculation — Step 1", "Divide every entry by its column total")
sum_data = [["Column", "Demand", "Stability", "Seasonal", "Price", "Risk"],
            ["Column sum"] + [f"{x:.4f}" for x in column_sums],
            ["Demand entry / sum"] + [f"{matrix[0,c]/column_sums[c]:.4f}" for c in range(5)]]
add_table(slide, 0.65, 1.55, 12.0, 1.45, sum_data, [2.2, 1.95, 1.95, 1.95, 1.95, 1.95], font_size=10)
normalized_data = [["Criterion"] + labels + ["Row average"]]
for i, label in enumerate(labels):
    normalized_data.append([label] + [f"{normalized[i,c]:.4f}" for c in range(5)] + [f"{normalized[i].mean():.4f}"])
add_table(slide, 0.65, 3.35, 12.0, 2.55, normalized_data, [2.15, 1.65, 1.65, 1.65, 1.65, 1.65, 1.60], font_size=10)
add_rich_text(slide, [
    ("Formula: ", True, NAVY),
    ("normalized entry = matrix entry ÷ column sum; criterion priority = row average.", False, BLACK),
], 0.65, 6.22, 12.0, 0.42, 16)
add_footer(slide, slide_no, "Source: criteria_builder.py ahp_method() lines 8–26")
slide_no += 1

# 7 AHP weights
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "AHP Calculation — Final Weights", "The row averages are already normalized to sum to one")
weight_data = [["Criterion", "Row Average", "Final Weight", "Percentage"]]
for name, weight in zip(criteria, weights):
    weight_data.append([name, f"{normalized[criteria.index(name)].mean():.4f}", f"{weight:.4f}", f"{weight*100:.2f}%"])
add_table(slide, 0.65, 1.55, 7.55, 3.2, weight_data, [2.55, 1.55, 1.55, 1.55], font_size=12)

chart_data = ChartData()
chart_data.categories = criteria
chart_data.add_series("Weight", [round(v*100, 2) for v in weights])
chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(8.55), Inches(1.55), Inches(4.15), Inches(3.7), chart_data).chart
chart.has_legend = False
chart.category_axis.tick_labels.font.size = Pt(9)
chart.value_axis.minimum_scale = 0
chart.value_axis.maximum_scale = 50
chart.value_axis.major_unit = 10
chart.value_axis.tick_labels.font.size = Pt(9)
chart.value_axis.has_major_gridlines = True
try:
    chart.series[0].format.fill.solid()
    chart.series[0].format.fill.fore_color.rgb = GREEN
except Exception:
    pass
add_text(slide, f"Weight sum = {weights.sum():.4f}", 0.65, 5.15, 3.6, 0.38, 17, NAVY, True)
add_text(slide, "Demand = 43.3782%", 4.32, 5.15, 3.2, 0.38, 17, GREEN, True)
add_text(slide, "Seasonal = 8.5613%", 7.5, 5.15, 3.2, 0.38, 17, GOLD, True)
add_text(slide, "The remaining weights sum to 48.0605%.", 0.65, 5.72, 7.2, 0.38, 15, GRAY)
add_footer(slide, slide_no, "Exact final weights: 0.4337817, 0.1934828, 0.0856135, 0.1914147, 0.0957073")
slide_no += 1

# 8 Consistency
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "AHP Consistency Check", "The pairwise judgments must not be highly inconsistent")
card(slide, 0.65, 1.55, 3.7, 1.35, "1. Maximum Eigenvalue", f"λmax = {lambda_max:.6f}", GREEN, LIGHT_GREEN)
card(slide, 4.81, 1.55, 3.7, 1.35, "2. Consistency Index", f"CI = (λmax - n) / (n - 1) = {ci:.6f}", BLUE, LIGHT_BLUE)
card(slide, 8.97, 1.55, 3.7, 1.35, "3. Consistency Ratio", f"CR = CI / RI = {cr:.6f} = {cr*100:.4f}%", GOLD, LIGHT_GOLD)
add_text(slide, "Calculation values", 0.65, 3.35, 3.0, 0.35, 18, NAVY, True)
cons_data = [
    ["Item", "Value"],
    ["n (criteria)", str(n)],
    ["Random Index (RI)", "1.12"],
    ["Consistency Index (CI)", f"{ci:.6f}"],
    ["Consistency Ratio (CR)", f"{cr:.6f}"],
]
add_table(slide, 0.65, 3.75, 4.7, 2.45, cons_data, [2.8, 1.5], font_size=12)
card(slide, 5.75, 3.75, 6.93, 1.35, "Interpretation", "CR is below 0.10 (10%), so the pairwise matrix is considered acceptably consistent.", GREEN, LIGHT_GREEN)
add_bullets(slide, [
    "The implementation uses RI = 1.12 for n = 5.",
    "The code returns rounded weights of 0.4338, 0.1935, 0.0856, 0.1914, and 0.0957.",
], 5.75, 5.35, 6.93, 1.15, 14)
add_footer(slide, slide_no, "Source: criteria_builder.py ahp_method() and 5-criterion RI table")
slide_no += 1

# 9 Formula metrics 1
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Criterion Calculations — Demand and Stability", "The current implementation converts recorded quantities into 0–1 scores")
card(slide, 0.65, 1.55, 5.75, 2.15, "Demand Strength", "average = sum quantities / record count\n\n demand = total / (average × 2)\n demand = min(demand, 1.0)", GREEN, LIGHT_GREEN)
card(slide, 6.93, 1.55, 5.75, 2.15, "Supply Stability", "range = maximum - minimum\n\n stability = 1 - range / max(maximum, 1, average)\n stability = max(stability, 0)", BLUE, LIGHT_BLUE)
example_data = [
    ["Example", "Demand", "Stability"],
    ["Rice: 120 and 140", "260 / (130×2)=1.000", "1 - 20/max(140,130,1)=0.857"],
    ["Corn: 90 and 105", "195/(97.5×2)=1.000", "1 - 15/max(105,97.5,1)=0.857"],
]
add_table(slide, 0.65, 4.15, 12.03, 1.75, example_data, [2.7, 4.65, 4.65], font_size=12)
add_text(slide, "These examples show normalized metric formulas; they are not the final TOPSIS score.", 0.65, 6.15, 12.0, 0.35, 13, GRAY, False, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: crop_recommendation.py lines 138–151")
slide_no += 1

# 10 Formula metrics 2
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Criterion Calculations — Season, Price, and Risk", "Three more criteria complete the crop decision matrix")
card(slide, 0.65, 1.55, 3.82, 2.45, "Seasonal Fit", "Eastern Visayas climate periods:\n• Cool: Jan–Feb\n• Drier hot: Mar–Apr\n• Warm wet-transition: May–Jun\n• Wet: Jul–Dec\n\nfit = current monthly average / (2×overall average), capped at 1.", GOLD, LIGHT_GOLD)
card(slide, 4.76, 1.55, 3.82, 2.45, "Price Opportunity", "Resolve configured price or bounds midpoint.\n\nopportunity = (crop price - minimum) / (maximum - minimum)\n\nMissing or equal prices use 0.5.", RED, LIGHT_RED)
card(slide, 8.87, 1.55, 3.82, 2.45, "Risk Balance", "risk = 1 - |total-average| / max(total, average, 1)\n\nbalance = 1 - |supply_score-risk|\n\nrange is constrained to 0–1.", GREEN, LIGHT_GREEN)
add_text(slide, "Missing seasonal history = 0.5", 0.65, 4.55, 3.82, 0.35, 15, GOLD, True, PP_ALIGN.CENTER)
add_text(slide, "Missing catalog price = 0.5", 4.76, 4.55, 3.82, 0.35, 15, RED, True, PP_ALIGN.CENTER)
add_text(slide, "supply_score = crop supply / highest crop supply", 8.87, 4.45, 3.82, 0.55, 14, GREEN, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: crop_recommendation.py lines 19–80 and 138–156")
slide_no += 1

# 11 TOPSIS process
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "TOPSIS Ranking Process", "Each crop is scored from negative ideal to positive ideal")
process = [
    ("1", "Build matrix", "One row per crop; five metric columns"),
    ("2", "Normalize", "rij = xij / √Σxij²"),
    ("3", "Apply weights", "vij = rij × AHP weight"),
    ("4", "Find ideals", "A+ = maxima; A- = minima"),
    ("5", "Calculate closeness", "Ci = D- / (D+ + D-)"),
]
xs = [0.48, 3.05, 5.62, 8.19, 10.76]
for i, (num, title, body) in enumerate(process):
    card(slide, xs[i], 1.75, 2.08, 2.25, f"{num}. {title}", body,
         GREEN if i < 4 else GOLD,
         LIGHT_GREEN if i < 4 else LIGHT_GOLD)
    if i < 4:
        arrow(slide, xs[i]+2.06, 2.87, xs[i+1]-0.02, 2.87)
add_text(slide, "D+ = √Σ(vij - A+j)²", 1.05, 4.75, 4.65, 0.45, 17, BLUE, True, PP_ALIGN.CENTER)
add_text(slide, "D- = √Σ(vij - A-j)²", 4.34, 4.75, 4.65, 0.45, 17, GREEN, True, PP_ALIGN.CENTER)
add_text(slide, "Final score = D- ÷ (D+ + D-)", 7.63, 4.75, 4.65, 0.45, 17, NAVY, True, PP_ALIGN.CENTER)
add_text(slide, "Score near 1 = close to ideal  •  Score near 0 = close to worst", 2.1, 5.55, 9.1, 0.42, 16, GRAY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: topsis_method() lines 87–123")
slide_no += 1

# 12 Worked TOPSIS
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Worked TOPSIS Example — Raw Criteria", "Illustrative values only; actual values come from inventory, season, price, and supply")
data = [["Crop"] + criteria]
for name, row in zip(["Rice", "Corn", "Tomato"], dataset):
    data.append([name] + [f"{v:.2f}" for v in row])
add_table(slide, 0.65, 1.55, 12.03, 2.05, data, [2.1, 1.99, 1.99, 1.99, 1.99, 1.99], font_size=11)
weighted_data = [["Crop"] + [f"{w:.4f}" for w in weights]]
weighted_data.append(["Weight sum", f"{weights.sum():.4f}", "", "", "", ""])
add_table(slide, 0.65, 4.12, 12.03, 1.15, weighted_data, [2.1, 1.99, 1.99, 1.99, 1.99, 1.99], font_size=10)
add_bullets(slide, [
    "The first matrix uses the same five AHP weights.",
    "Price opportunity is 0.0 for Rice, 1.0 for Corn, and 0.5 for Tomato.",
], 0.65, 5.55, 7.0, 0.95, 14)
add_text(slide, "These are sample normalized values, not project test data.", 7.7, 5.55, 4.98, 0.55, 13, RED, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no)
slide_no += 1

# 13 TOPSIS continuation
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Worked TOPSIS Example — Distance and Score")
weighted_data = [["Crop", "D+", "D-", "TOPSIS score", "Rank"]]
ranking = np.argsort(-topsis)
rank_map = {idx: rank + 1 for rank, idx in enumerate(ranking)}
for i, name in enumerate(["Rice", "Corn", "Tomato"]):
    weighted_data.append([name, f"{d_plus[i]:.6f}", f"{d_minus[i]:.6f}", f"{topsis[i]:.6f}", str(rank_map[i])])
add_table(slide, 0.65, 1.55, 8.15, 2.45, weighted_data, [1.75, 1.35, 1.35, 1.95, 1.75], font_size=12)

chart_data = ChartData()
chart_data.categories = ["Rice", "Corn", "Tomato"]
chart_data.add_series("TOPSIS score", [round(float(v), 4) for v in topsis])
chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(9.05), Inches(1.55), Inches(3.63), Inches(3.45), chart_data).chart
chart.has_legend = False
chart.value_axis.minimum_scale = 0
chart.value_axis.maximum_scale = 1
chart.value_axis.major_unit = 0.2
chart.category_axis.tick_labels.font.size = Pt(11)
chart.value_axis.tick_labels.font.size = Pt(9)
try:
    chart.series[0].format.fill.solid()
    chart.series[0].format.fill.fore_color.rgb = GREEN
except Exception:
    pass

for i, name in enumerate(["Rice", "Corn", "Tomato"]):
    card(slide, 0.65 + i*4.03, 4.45, 3.65, 1.25, f"{name}", f"Score = {topsis[i]:.4f}\nUI score = {topsis[i]*100:.2f}/100", GREEN if rank_map[i] == 1 else BLUE, LIGHT_GREEN if rank_map[i] == 1 else LIGHT_BLUE)
add_footer(slide, slide_no, "Illustrative TOPSIS example; the implementation uses a real crop-metric matrix")
slide_no += 1

# 14 Price example
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Catalog-Price Calculation", "Configured prices change the price-opportunity criterion")
price_data = [
    ["Crop", "Mode", "Configured values", "Effective price", "Basis"],
    ["Rice", "Range/reference", "Reference = ₱20", "₱20", "catalog_reference"],
    ["Corn", "Bounds", "Min=30, Max=50", "₱40", "bounds_midpoint"],
    ["Beans", "Missing", "No price configured", "Not found", "Unavailable"],
]
add_table(slide, 0.65, 1.55, 12.03, 2.15, price_data, [1.6, 2.1, 2.75, 2.55, 3.03], font_size=11)
card(slide, 0.65, 4.08, 3.82, 1.45, "Bounds Midpoint", "(₱30 + ₱50) ÷ 2 = ₱40", GREEN, LIGHT_GREEN)
card(slide, 4.76, 4.08, 3.82, 1.45, "Normalization", "(₱40 - ₱20) ÷ (₱40 - ₱20) = 1.0", BLUE, LIGHT_BLUE)
card(slide, 8.87, 4.08, 3.82, 1.45, "Missing Price", "Neutral value = 0.5", RED, LIGHT_RED)
add_text(slide, "Tested behavior: Corn with a higher effective price receives a higher recommendation score when other values are controlled.", 0.65, 5.95, 12.0, 0.55, 14, NAVY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: price_data.py; test_market_intelligence_pricing.py")
slide_no += 1

# 15 Seasonal classification
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Seasonal-Fit Classification", "Observed supply determines favorable, watch, year-round, or insufficient-history labels")
season_data = [
    ["Season", "Months", "Label"],
    ["Cool", "January–February", "Current-season label"],
    ["Drier hot", "March–April", "Current-season label"],
    ["Warm wet-transition", "May–June", "Current-season label"],
    ["Wet", "July–December", "Current-season label"],
]
add_table(slide, 0.65, 1.55, 5.15, 2.35, season_data, [1.55, 1.95, 1.65], font_size=12)
card(slide, 6.15, 1.55, 6.53, 1.15, "Fit ≥ 0.5", "Favorable", GREEN, LIGHT_GREEN)
card(slide, 6.15, 2.88, 6.53, 1.15, "Fit < 0.5", "Watch", RED, LIGHT_RED)
card(slide, 6.15, 4.21, 6.53, 1.15, "No complete 3-season history", "Insufficient history • score 0.5", GOLD, LIGHT_GOLD)
card(slide, 0.65, 4.55, 5.15, 1.15, "Year-Round Rule", "Every seasonal average is within ±20% of the overall average.", BLUE, LIGHT_BLUE)
add_text(slide, "The Philippines timezone (UTC+8) determines the current month.", 0.65, 6.05, 12.0, 0.35, 14, GRAY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no, "Source: crop_recommendation.py lines 8–80")
slide_no += 1

# 16 Legacy formula
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Legacy Formula — Separate Fallback", "The older market-analysis function uses fixed weights, not AHP")
card(slide, 0.65, 1.55, 3.82, 1.55, "Demand", "45%", GREEN, LIGHT_GREEN)
card(slide, 4.76, 1.55, 3.82, 1.55, "Price/Market Component", "35%", BLUE, LIGHT_BLUE)
card(slide, 8.87, 1.55, 3.82, 1.55, "Seasonality", "20%", GOLD, LIGHT_GOLD)
add_text(slide, "Legacy score = demand×0.45 + price_component×0.35 + seasonal×0.20", 1.05, 3.65, 11.23, 0.55, 20, NAVY, True, PP_ALIGN.CENTER)
add_bullets(slide, [
    "This formula appears in build_market_analysis().",
    "It is used as legacy/fallback market analysis.",
    "It is not the active AHP/TOPSIS recommendation service.",
    "Do not mix these weights with the 43.38%, 19.35%, 8.56%, 19.14%, and 9.57% AHP weights.",
], 1.55, 4.65, 10.23, 1.55, 16)
add_footer(slide, slide_no, "Source: app/algorithms/market_analysis.py lines 121–123")
slide_no += 1

# 17 Validation
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Validation and Tested Behavior", "Repository tests verify several important edge cases")
tests = [
    ("AHP/TOPSIS output", "Recommendations include criteria_weights."),
    ("Season boundaries", "12–2, 3–5, and 6–11 map to climate seasons."),
    ("Insufficient history", "Missing one or more seasons returns 0.5."),
    ("Year-round detection", "Season averages within 20% are labeled year-round."),
    ("Catalog price", "Reference price changes recommendation ranking."),
    ("Bounds midpoint", "Min/Max midpoint becomes the effective price."),
    ("Missing price", "Missing catalog price uses neutral 0.5."),
]
test_data = [["Test Area", "Verified Behavior"]] + [[a, b] for a, b in tests]
add_table(slide, 0.65, 1.55, 12.03, 4.45, test_data, [3.15, 8.88], font_size=11)
add_text(slide, "Run targeted tests: test_market_intelligence_pricing.py and test_market_intelligence_seasonality.py", 1.25, 6.28, 10.83, 0.38, 13, NAVY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no)
slide_no += 1

# 18 Limitations
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Limitations and Safe Interpretation", "The system is decision support, not agronomic or financial certainty")
card(slide, 0.65, 1.55, 5.75, 1.75, "Not an Agronomic Model", "It does not assess soil suitability, NPK, pH, rainfall, temperature, pest risk, or expected yield.", RED, LIGHT_RED)
card(slide, 6.93, 1.55, 5.75, 1.75, "Not Machine Learning", "Weights are expert-assigned with AHP. Historical outcomes do not retrain the model.", RED, LIGHT_RED)
card(slide, 0.65, 3.65, 5.75, 1.75, "Demand Proxy", "Demand is inferred from inventory quantities, not confirmed buyer demand or sales data.", GOLD, LIGHT_GOLD)
card(slide, 6.93, 3.65, 5.75, 1.75, "Forecast Not Used", "forecast_summary is accepted but does not participate in the active TOPSIS ranking.", GOLD, LIGHT_GOLD)
add_text(slide, "Recommended use: combine the ranking with local agronomic knowledge, market advice, and practical field constraints.", 1.25, 5.95, 10.83, 0.55, 16, NAVY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no)
slide_no += 1

# 19 Formula summary
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_title(slide, "Formula Summary", "One-page reference for presentation and report use")
summary_data = [
    ["Method", "Formula"],
    ["AHP normalization", "aij = mij / Σrows mij; wi = mean(normalized row i)"],
    ["Consistency", "CI=(λmax-n)/(n-1); CR=CI/RI"],
    ["Demand", "min(total/(average×2), 1)"],
    ["Stability", "max(0, 1-range/max(maximum,1,average))"],
    ["Season fit", "min(current season average/(2×overall average), 1)"],
    ["Price opportunity", "(crop price-minimum)/(maximum-minimum); neutral=0.5"],
    ["TOPSIS normalization", "rij=xij/√Σxij²"],
    ["TOPSIS weighted matrix", "vij=rij×wi"],
    ["TOPSIS closeness", "Ci=D−/(D++D−); rank descending"],
]
add_table(slide, 0.65, 1.55, 12.03, 4.95, summary_data, [3.15, 8.88], font_size=11)
add_text(slide, "Active weights: Demand 43.38% • Stability 19.35% • Seasonal 8.56% • Price 19.14% • Risk 9.57%", 0.65, 6.68, 12.03, 0.35, 14, NAVY, True, PP_ALIGN.CENTER)
add_footer(slide, slide_no)
slide_no += 1

# 20 Conclusion
slide = prs.slides.add_slide(prs.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb = NAVY
add_text(slide, "Conclusion", 0.85, 0.75, 11.63, 0.55, 30, WHITE, True, PP_ALIGN.CENTER)
card(slide, 0.85, 1.65, 3.72, 2.05, "AHP establishes weights", "Demand: 43.38%\nStability: 19.35%\nSeasonal: 8.56%\nPrice: 19.14%\nRisk: 9.57%", GREEN, LIGHT_GREEN)
card(slide, 4.81, 1.65, 3.72, 2.05, "TOPSIS ranks crops", "Crop alternatives are normalized, weighted, and compared with ideal solutions.", BLUE, LIGHT_BLUE)
card(slide, 8.77, 1.65, 3.72, 2.05, "The result is explainable", "Scores can be traced to demand, stability, season, price, risk, and exact weights.", GOLD, LIGHT_GOLD)
add_text(slide, "The system is complete as a transparent market-ranking method, but its recommendations should be combined with real agricultural expertise.", 1.25, 4.55, 10.83, 1.05, 21, WHITE, True, PP_ALIGN.CENTER)
add_text(slide, "Consistency ratio: 0.009944 • below the 0.10 acceptance threshold", 1.25, 6.15, 10.83, 0.45, 16, RGBColor(188, 220, 200), True, PP_ALIGN.CENTER)
add_footer(slide, slide_no)

prs.save(OUT)
print(OUT)
