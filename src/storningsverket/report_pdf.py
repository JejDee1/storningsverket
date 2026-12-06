"""Write the daily report as a simple printable PDF (reportlab, bundled in the exe)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from storningsverket.report import LEVEL_COLORS, LEVEL_LABELS_SV, alarm_level

_FONT_DIR = Path(__file__).resolve().parent / "data" / "fonts"
_FONTS_READY = False


def _fonts() -> tuple[str, str]:
    global _FONTS_READY
    regular, bold = "Helvetica", "Helvetica-Bold"
    r = _FONT_DIR / "DejaVuSans.ttf"
    b = _FONT_DIR / "DejaVuSans-Bold.ttf"
    if r.is_file() and not _FONTS_READY:
        pdfmetrics.registerFont(TTFont("StvSans", str(r)))
        if b.is_file():
            pdfmetrics.registerFont(TTFont("StvSans-Bold", str(b)))
        _FONTS_READY = True
    if _FONTS_READY:
        return "StvSans", "StvSans-Bold" if b.is_file() else "StvSans"
    return regular, bold


def write_pdf(rep: dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    level = rep.get("alarm_level") or alarm_level(rep)
    color = HexColor(LEVEL_COLORS.get(level, "#3dffc8"))
    styles = getSampleStyleSheet()
    body, heavy = _fonts()
    styles.add(ParagraphStyle(name="SvTitle", fontName=heavy, fontSize=14, textColor=HexColor("#0b1f3a"), spaceAfter=4 * mm, leading=18))
    styles.add(ParagraphStyle(name="SvH", fontName=heavy, fontSize=10, textColor=HexColor("#0b1f3a"), spaceBefore=3 * mm, spaceAfter=1.5 * mm))
    styles.add(ParagraphStyle(name="SvBody", fontName=body, fontSize=9, leading=12, textColor=black))
    styles.add(ParagraphStyle(name="SvSmall", fontName=body, fontSize=8, leading=10, textColor=HexColor("#333333")))
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Störningsverket dygnsrapport {rep.get('day','')}", author="Störningsverket – Pejl m/26")
    story = []
    story.append(Paragraph(f"Störningsverket – Pejl m/26 · dygnsrapport {rep.get('day','')} (UTC)", styles["SvTitle"]))
    story.append(Paragraph(f"Nivå: <b>{LEVEL_LABELS_SV.get(level, level)}</b> — samma skala som LARM på C2-kartan.", styles["SvBody"]))
    # Colour bar
    bar = Table([[""]], colWidths=[180 * mm], rowHeights=[4 * mm])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color), ("BOX", (0, 0), (-1, -1), 0, white)]))
    story.append(Spacer(1, 2 * mm))
    story.append(bar)
    story.append(Spacer(1, 3 * mm))
    text = (rep.get("summary") or "").replace("\n", "<br/>")
    story.append(Paragraph(text, styles["SvBody"]))
    loiter = rep.get("loiter")
    if loiter is not None:
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("Militär uppehållsflygning över 30 min – BEDÖMNING", styles["SvH"]))
        story.append(Paragraph(
            "Lufttankning, signalspaning/telekrig, havsövervakning/ubåtsjakt och liknande spaning. Aktiviteten är en "
            "<b>bedömning</b> enbart utifrån typkod/militärflagga och flygmönster (racetrack, orbit, lågt sökmönster över hav).",
            styles["SvSmall"]))
        if loiter:
            cell = ParagraphStyle(name="SvCell", parent=styles["SvSmall"], fontSize=7, leading=8.6)
            head = ["Anrop / hex / typ", "Område (centrum)", "Tid UTC", "Bedömning (grund)"]
            data = [[Paragraph(f"<b>{h}</b>", cell) for h in head]]
            for r in loiter:
                who = "<br/>".join(x for x in (r.get("flight"), (r.get("icao") or "").upper(), r.get("type")) if x)
                data.append([
                    Paragraph(who, cell),
                    Paragraph(f"{r['region']}<br/>{r['place']}<br/>{r['lat']:.2f}N {r['lon']:.2f}E", cell),
                    Paragraph(f"{r['start'][11:16]}–{r['end'][11:16]}<br/>{r['duration_min']} min", cell),
                    Paragraph(f"<b>Bedömning: {r['activity_sv']}</b><br/>Grund: {r['basis']}", cell),
                ])
            t = Table(data, colWidths=[30 * mm, 48 * mm, 22 * mm, 78 * mm], repeatRows=1)
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.3, HexColor("#8a99a8")),
                ("BACKGROUND", (0, 0), (-1, 0), HexColor("#dfe6ee")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(t)
        else:
            story.append(Paragraph("Ingen militär uppehållsflygning över 30 min i området.", styles["SvBody"]))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(
        "Färgskala som LARM: P1 orange (röd cell eller P1-spoof), P2 gul (gul cell eller spoofing), "
        "P3 dämpad (enstaka låg NIC), cyan = ingen störning. Indikationer, inte bevis. Inte för navigering.",
        styles["SvSmall"],
    ))
    doc.build(story)
    return path
