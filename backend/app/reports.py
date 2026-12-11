"""CSV and PDF export of a task result."""
import io
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def to_csv(result: dict) -> bytes:
    t = result.get("table", {})
    return pd.DataFrame(t.get("rows", []), columns=t.get("columns")).to_csv(index=False).encode("utf-8-sig")


def to_pdf(task: dict) -> bytes:
    r, buf, st = task["result"], io.BytesIO(), getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28)
    esc = lambda x: str(x if x is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    el = [Paragraph(esc(r.get("title", "Task report")), st["Title"]),
          Paragraph(f"<b>Instruction:</b> {esc(task['instruction'])}", st["Normal"]),
          Paragraph(f"<b>Status:</b> {esc(r['status'])} &nbsp; <b>Verification score:</b> "
                    f"{esc(r['verification'].get('score', 'n/a'))}", st["Normal"]), Spacer(1, 10),
          Paragraph("Summary", st["Heading2"]), Paragraph(esc(r.get("summary")), st["BodyText"])]
    if r.get("comparison"):
        el += [Paragraph("Comparison", st["Heading2"]), Paragraph(esc(r["comparison"]), st["BodyText"])]
    cols, rows = r["table"]["columns"], r["table"]["rows"]
    if rows:
        small = st["BodyText"].clone("small", fontSize=7, leading=9)
        data = [[Paragraph(f"<b>{esc(c)}</b>", small) for c in cols]] + \
               [[Paragraph(esc(row.get(c))[:220], small) for c in cols] for row in rows]
        t = Table(data, repeatRows=1, colWidths=[(doc.width) / len(cols)] * len(cols))
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe8f3")),
                               ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        el += [Paragraph("Extracted data", st["Heading2"]), t]
    for head, items in (("Key findings", r.get("findings")), ("Limitations", (r.get("limitations") or []) + r.get("failures", [])),
                        ("Sources", r.get("sources"))):
        if items:
            el.append(Paragraph(head, st["Heading2"]))
            el += [Paragraph("• " + esc(i), st["BodyText"]) for i in items]
    doc.build(el)
    return buf.getvalue()
