"""Redraw the S-curve slide in the course's format (stages, dashed dividers, Volume/Time axes).
Edits ONLY the S-curve chart on the given slide; every other shape and slide is left as is.
Usage: python scurve_slide.py <in.pptx> <out.pptx> <slide_number>"""
import math, sys, copy
from lxml import etree
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

src, dst, num = sys.argv[1], sys.argv[2], int(sys.argv[3])
prs = Presentation(src)
s = prs.slides[num - 1]
chart = next(sh for sh in s.shapes if sh.has_chart)
X0, Y0, W0, H0 = (Emu(v).inches for v in (chart.left, chart.top, chart.width, chart.height))
chart._element.getparent().remove(chart._element)

INK, MUTED, SHADE, OLD, NEW = RGBColor(0x1D,0x1A,0x16), RGBColor(0x6B,0x64,0x5B), RGBColor(0xEE,0xEB,0xE6), RGBColor(0x6E,0x68,0x60), RGBColor(0xE8,0x55,0x3A)
A = "http://schemas.openxmlformats.org/drawingml/2006/main"

# plot area inside the old chart's box: room on the left for "Volume", on top for stage names, below for "Time"
px, py = X0 + 0.55, Y0 + 0.5
pw, ph = W0 - 0.65, H0 - 1.05
def P(u, v):                     # u: 0..1 across, v: 0..1 up  ->  inches
    return px + u * pw, py + ph - v * ph

def text(t, x, y, w, h, size, bold=False, color=INK, align=PP_ALIGN.CENTER, rot=0, name="label"):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tb.name = name
    tf = tb.text_frame; tf.word_wrap = True; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.alignment = align
    r = p.add_run(); r.text = t; r.font.size = Pt(size); r.font.bold = bold; r.font.color.rgb = color; r.font.name = "Calibri"
    if rot: tb.rotation = rot
    return tb

def polyline(points, color, width, dash=None, name="curve", arrow=False):
    fb = s.shapes.build_freeform(Inches(points[0][0]), Inches(points[0][1]), scale=1.0)
    fb.add_line_segments([(Inches(x), Inches(y)) for x, y in points[1:]], close=False)
    sh = fb.convert_to_shape(); sh.name = name
    sh.fill.background(); sh.line.color.rgb = color; sh.line.width = Pt(width)
    if dash: sh.line.dash_style = dash
    ln = sh.line._get_or_add_ln()
    for tag in ("headEnd", "tailEnd"):
        for old in ln.findall(f"{{{A}}}{tag}"): ln.remove(old)
    if arrow: etree.SubElement(ln, f"{{{A}}}tailEnd", type="triangle", w="med", len="med")
    ln.set("cap", "rnd")
    return sh

# shaded plot area
bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(px), Inches(py), Inches(pw), Inches(ph)); bg.name = "plot area"
bg.fill.solid(); bg.fill.fore_color.rgb = SHADE; bg.line.fill.background(); bg.shadow.inherit = False

# stages with dashed white dividers
cuts = [0, 0.19, 0.33, 0.49, 0.66, 1.0]
names = ["Introduction", "Growth", "Shakeout", "Maturity", "Decline"]
for c in cuts[1:-1]:
    x, _ = P(c, 0)
    polyline([(x, py), (x, py + ph)], RGBColor(0xFF,0xFF,0xFF), 1.75, MSO_LINE_DASH_STYLE.DASH, name="stage divider")
for (a, b), nm in zip(zip(cuts, cuts[1:]), names):
    x1, _ = P(a, 0); x2, _ = P(b, 0)
    text(nm, x1, py - 0.42, x2 - x1, 0.36, 13, bold=True, name=f"stage {nm}")

# curves
logistic = lambda u, mid, k: 1 / (1 + math.exp(-k * (u - mid)))
old_pts = [P(u / 100, 0.02 + 0.5 * logistic(u / 100, 0.33, 15)) for u in range(1, 61)]
top = 0.02 + 0.5 * logistic(0.60, 0.33, 15)
old_fall = [P(0.60 + 0.30 * t / 20, top - 0.30 * (t / 20) ** 2) for t in range(0, 21)]
new_pts = [P(u / 100, 0.08 + 0.80 * (logistic(u / 100, 0.77, 15) - logistic(0.46, 0.77, 15)) / (logistic(1.0, 0.77, 15) - logistic(0.46, 0.77, 15))) for u in range(46, 99)]
polyline(old_pts, OLD, 3.5, name="initial S-curve")
polyline(old_fall, OLD, 3.5, MSO_LINE_DASH_STYLE.DASH, name="initial S-curve decline")
polyline(new_pts, NEW, 3.5, name="new S-curve")

# curve labels (like 'Initial S-curve' / 'New S-curve')
lx, ly = P(0.28, 0.50); text("Manual forms\n+ autofill", lx - 1.6, ly, 1.6, 0.6, 13, bold=True, color=OLD, align=PP_ALIGN.RIGHT, name="initial label")
nx, ny = P(0.80, 0.80); text("AI agents that\napply with you", nx - 1.95, ny - 0.15, 1.8, 0.6, 13, bold=True, color=NEW, align=PP_ALIGN.RIGHT, name="new label")
# where this product sits: early on the new curve
u_here = 0.70
hx, hy = P(u_here, 0.08 + 0.80 * (logistic(u_here, 0.77, 15) - logistic(0.46, 0.77, 15)) / (logistic(1.0, 0.77, 15) - logistic(0.46, 0.77, 15)))
dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(hx - 0.09), Inches(hy - 0.09), Inches(0.18), Inches(0.18)); dot.name = "we are here"
dot.fill.solid(); dot.fill.fore_color.rgb = NEW; dot.line.color.rgb = RGBColor(0xFF,0xFF,0xFF); dot.line.width = Pt(1.5); dot.shadow.inherit = False
text("This product", hx + 0.14, hy - 0.05, 1.2, 0.3, 11, bold=True, color=INK, align=PP_ALIGN.LEFT, name="we are here label")

# axes with arrowheads
polyline([(px, py + ph), (px, py - 0.05)], INK, 3, name="y axis", arrow=True)
polyline([(px, py + ph), (px + pw + 0.05, py + ph)], INK, 3, name="x axis", arrow=True)
text("Volume", px - 0.62, py + ph / 2 - 0.2, 1.0, 0.4, 15, bold=True, rot=270, name="y axis title")
text("Time", px + pw - 0.8, py + ph + 0.06, 0.8, 0.36, 15, bold=True, align=PP_ALIGN.RIGHT, name="x axis title")
prs.save(dst); print("✓", dst)
