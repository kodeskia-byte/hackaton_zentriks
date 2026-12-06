"""Informe PDF de la sala de reuniones: lo que dijo cada agente Z, recomendaciones y datos medidos."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.meeting import P95_TARGET_MS, SUCCESS_TARGET, ms, pct

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "agents"
INK = colors.HexColor("#06163B")
ACCENT = colors.HexColor("#1B17FF")
ICE = colors.HexColor("#EEF2FB")
MUTED = colors.HexColor("#5B6478")
LINE = colors.HexColor("#D5DBEA")
PRIORITY = {"alta": colors.HexColor("#DC2626"), "media": colors.HexColor("#D97706"), "baja": colors.HexColor("#2563EB")}
STATUS = {"PASS": colors.HexColor("#15803D"), "FAIL": colors.HexColor("#DC2626"), "INCONCLUSIVE": colors.HexColor("#D97706")}


def _styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=INK, alignment=TA_LEFT, spaceAfter=4),
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontSize=11, leading=15, textColor=MUTED),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=INK, spaceBefore=10, spaceAfter=6),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=INK, spaceAfter=2),
        "body": ParagraphStyle("body", parent=base["Normal"], fontSize=10, leading=14, textColor=INK),
        "small": ParagraphStyle("small", parent=base["Normal"], fontSize=8.5, leading=11, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=8.5, leading=10.5, textColor=INK),
        "bullet": ParagraphStyle("bullet", parent=base["Normal"], fontSize=10, leading=14, textColor=INK, leftIndent=10, bulletIndent=0),
        "role": ParagraphStyle("role", parent=base["Normal"], fontSize=9, leading=12, textColor=MUTED),
        "kpi": ParagraphStyle("kpi", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=INK),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")), style)


def _when(value: str | None) -> str:
    if not value:
        return "N/A"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return value[:16]


def _kpis(summary: dict, s: dict) -> Table:
    gate = summary.get("gate") or {}
    cells = [
        ("Ejecuciones", str(summary["runs_total"])),
        ("Éxito promedio", pct(summary.get("mean_success"))),
        ("Gate PASS", str(gate.get("PASS", 0))),
        ("Gate FAIL", str(gate.get("FAIL", 0))),
    ]
    data = [[_p(v, s["kpi"]) for _, v in cells], [_p(k, s["small"]) for k, _ in cells]]
    table = Table(data, colWidths=[42 * mm] * 4)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), ICE),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, 0), 8),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
    ]))
    return table


def _chart(rows: list[dict]) -> Drawing | None:
    measured = [r for r in rows if r.get("mode") != "flow" and r.get("success") is not None][:14]
    if len(measured) < 1:
        return None
    measured = list(reversed(measured))  # cronológico
    width, height = 170 * mm, 62 * mm
    drawing = Drawing(width, height)
    chart = VerticalBarChart()
    chart.x, chart.y = 28, 22
    chart.width, chart.height = width - 40, height - 40
    chart.data = [[round(r["success"] * 100, 1) for r in measured]]
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 100, 25
    chart.valueAxis.labels.fontSize = 7
    chart.categoryAxis.categoryNames = [str(r.get("name") or "")[:10] for r in measured]
    chart.categoryAxis.labels.fontSize = 6
    chart.categoryAxis.labels.angle = 25
    chart.categoryAxis.labels.dy = -6
    chart.bars[0].fillColor = ACCENT
    chart.bars[0].strokeColor = None
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.barLabelFormat = "%.0f"
    chart.barLabels.fontName = "Helvetica"
    chart.barLabels.fontSize = 6.5
    chart.barLabels.nudge = 6
    for index, row in enumerate(measured):
        if row["success"] < SUCCESS_TARGET:
            chart.bars[(0, index)].fillColor = colors.HexColor("#F87171")
    drawing.add(chart)
    target_y = chart.y + chart.height * SUCCESS_TARGET
    drawing.add(Line(chart.x, target_y, chart.x + chart.width, target_y, strokeColor=colors.HexColor("#15803D"), strokeDashArray=[3, 2], strokeWidth=0.8))
    drawing.add(String(chart.x + chart.width - 70, target_y + 3, f"objetivo {pct(SUCCESS_TARGET)}", fontName="Helvetica", fontSize=7, fillColor=colors.HexColor("#15803D")))
    drawing.add(String(0, height - 8, "Éxito funcional por ejecución (%)", fontName="Helvetica", fontSize=8, fillColor=MUTED))
    return drawing


def _agent_block(agent: dict, s: dict) -> KeepTogether:
    photo = ASSETS / agent.get("photo", "")
    avatar = Image(str(photo), width=26 * mm, height=26 * mm) if photo.is_file() else Spacer(26 * mm, 26 * mm)
    color = colors.HexColor(agent.get("color", "#1B17FF"))
    text = [
        Paragraph(f'<font color="{agent.get("color", "#1B17FF")}">{escape(agent["name"])}</font>', s["h2"]),
        _p(agent["role"], s["role"]),
        Spacer(1, 4),
        Paragraph(f"<b>{escape(agent['headline'])}</b>", s["body"]),
        Spacer(1, 3),
    ]
    text += [Paragraph(escape(item), s["bullet"], bulletText="•") for item in agent.get("findings", []) if item != agent["headline"]]
    table = Table([[avatar, text]], colWidths=[30 * mm, 140 * mm])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBEFORE", (1, 0), (1, 0), 2, color),
        ("LEFTPADDING", (1, 0), (1, 0), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    return KeepTogether([table, Spacer(1, 4)])


def _recommendations(recs: list[dict], s: dict) -> Table:
    head = ParagraphStyle("head", parent=s["cell"], textColor=colors.white, fontName="Helvetica-Bold")
    data = [[_p("Prioridad", head), _p("Agente", head), _p("Recomendación", head)]]
    for item in recs:
        data.append([
            Paragraph(f'<font color="{_hex(PRIORITY[item["priority"]])}"><b>{item["priority"].upper()}</b></font>', s["cell"]),
            _p(item["agent"], s["cell"]),
            _p(item["text"], s["cell"]),
        ])
    table = Table(data, colWidths=[22 * mm, 26 * mm, 122 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ICE]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table


def _runs_table(rows: list[dict], s: dict) -> Table:
    head = ["Ejecución", "Fecha", "Tipo", "Estado", "Éxito", "p95", "Tareas", "Chaos", "Gate"]
    data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle("h", parent=s["cell"], textColor=colors.white)) for h in head]]
    for row in rows[:40]:
        gate = row.get("gate") or "-"
        data.append([
            _p(str(row.get("name") or "")[:34], s["cell"]),
            _p(_when(row.get("created_at")), s["cell"]),
            _p("flujo" if row.get("mode") == "flow" else "carga", s["cell"]),
            _p(row.get("status"), s["cell"]),
            _p(pct(row.get("success")), s["cell"]),
            _p(ms(row.get("p95_ms")), s["cell"]),
            _p(row.get("tasks") if row.get("tasks") is not None else "-", s["cell"]),
            _p(row.get("chaos") or "-", s["cell"]),
            Paragraph(f'<font color="{_hex(STATUS.get(gate, MUTED))}"><b>{escape(gate)}</b></font>', s["cell"]),
        ])
    table = Table(data, colWidths=[38 * mm, 22 * mm, 13 * mm, 18 * mm, 14 * mm, 15 * mm, 13 * mm, 18 * mm, 19 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ICE]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table


def _hex(color) -> str:
    return "#" + color.hexval()[2:]


def _transcript(items: list[dict], s: dict) -> list:
    out = []
    for item in items[:80]:
        speaker = escape(str(item.get("speaker") or "")[:40])
        text = escape(str(item.get("text") or "")[:1200])
        out.append(Paragraph(f"<b>{speaker}:</b> {text}", s["body"]))
        out.append(Spacer(1, 3))
    return out


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.line(20 * mm, 14 * mm, A4[0] - 20 * mm, 14 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, 10 * mm, "Zentral Agent · Sala de agentes Z · Resultado de reglas locales, no es una certificación")
    canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Página {doc.page}")
    canvas.restoreState()


def build_report(briefing: dict, transcript: list[dict] | None = None) -> bytes:
    s = _styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm, title="Informe de la sala de agentes Z", author="Zentral Agent")
    summary = briefing["summary"]
    story: list = [
        _p("Informe de la sala de agentes Z", s["title"]),
        _p(f"Generado el {_when(briefing['generated_at'])} UTC · Período analizado: {_when(summary.get('from'))} a {_when(summary.get('to'))}"
           + (f" · Agente: {summary['agent_id']}" if summary.get("agent_id") else ""), s["subtitle"]),
        Spacer(1, 10),
        _kpis(summary, s),
        Spacer(1, 10),
        _p("Resumen ejecutivo", s["h1"]),
        _p(briefing["overview"], s["body"]),
        Spacer(1, 4),
    ]
    story += [Paragraph(f"<b>{escape(a['name'])}:</b> {escape(a['headline'])}", s["bullet"], bulletText="•") for a in briefing["agents"]]
    chart = _chart(briefing["runs"])
    if chart is not None:
        story += [Spacer(1, 8), chart]
    story += [Spacer(1, 6), _p("Recomendaciones", s["h1"]), _recommendations(briefing["recommendations"], s)]
    story += [PageBreak(), _p("Análisis de cada agente", s["h1"])]
    story += [_agent_block(agent, s) for agent in briefing["agents"]]
    if briefing["runs"]:
        story += [Spacer(1, 6), _p("Ejecuciones analizadas", s["h1"]),
                  _p(f"Objetivos de referencia: éxito funcional ≥ {pct(SUCCESS_TARGET)} y p95 ≤ {ms(P95_TARGET_MS)}.".replace("≥", ">=").replace("≤", "<="), s["small"]),
                  Spacer(1, 4), _runs_table(briefing["runs"], s)]
        if len(briefing["runs"]) > 40:
            story.append(_p(f"Se muestran 40 de {len(briefing['runs'])} ejecuciones.", s["small"]))
    if transcript:
        story += [PageBreak(), _p("Transcripción de la reunión", s["h1"])] + _transcript(transcript, s)
    story += [Spacer(1, 10), _p("Metodología", s["h2"]), _p(briefing["method"], s["small"])]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
