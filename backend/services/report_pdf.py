"""RF18: PDF tabular dos relatórios gerenciais, com a identidade dos documentos do SIGG-TCC."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def render(report, issued_at):
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    body = ParagraphStyle("ReportBody", parent=styles["BodyText"], fontSize=9, leading=13)
    title = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        alignment=0,
        spaceAfter=4,
        textColor=colors.black,
    )
    cell = ParagraphStyle("ReportCell", parent=body, fontSize=8, leading=10)
    number = ParagraphStyle("ReportNumber", parent=cell, alignment=TA_RIGHT)
    head = ParagraphStyle("ReportHead", parent=cell, fontName="Helvetica-Bold")
    head_number = ParagraphStyle("ReportHeadNumber", parent=head, alignment=TA_RIGHT)

    def para(value, style=body):
        return Paragraph(escape(str(value)), style)

    page = landscape(A4)
    document = SimpleDocTemplate(
        buffer,
        pagesize=page,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=20 * mm,
        title=report["titulo"],
        author="SIGG-TCC - NUCOMP/UEA",
    )
    filters = " · ".join(f"{name}: {value}" for name, value in report["filtros"].items())
    story = [
        para("Universidade do Estado do Amazonas - UEA · Escola Superior de Tecnologia - EST"),
        para(report["titulo"], title),
        para(report["descricao"]),
        para(filters),
        Spacer(1, 5 * mm),
    ]
    columns = report["colunas"]
    if report["linhas"]:
        total = sum(item["peso"] for item in columns)
        rows = [[para(c["rotulo"], head_number if c["numerico"] else head) for c in columns]]
        rows += [
            [
                para(value, number if c["numerico"] else cell)
                for c, value in zip(columns, line, strict=True)
            ]
            for line in report["linhas"]
        ]
        table = Table(
            rows,
            colWidths=[document.width * c["peso"] / total for c in columns],
            repeatRows=1,
            hAlign="LEFT",
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf1e9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d1c8")),
                ]
            )
        )
        story += [table, Spacer(1, 4 * mm), para(f"{len(report['linhas'])} registro(s).")]
    else:
        story.append(para("Nenhum registro para os filtros selecionados."))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#536057"))
        canvas.drawString(16 * mm, 11 * mm, f"SIGG-TCC - NUCOMP/UEA · Emitido em {issued_at}")
        canvas.drawRightString(page[0] - 16 * mm, 11 * mm, f"Página {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
