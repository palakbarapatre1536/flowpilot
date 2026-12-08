"""Report export: CSV and PDF."""
import csv, io
from xml.sax.saxutils import escape


def _safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # block CSV formula injection


def _summary_rows(a):
    return [("File name", a["filename"]), ("Analysis date", a["analyzed_at"]), ("Total records", a["total_records"]),
            ("Valid records", a["valid_records"]), ("Exceptions detected", a["exceptions_count"]),
            ("Overall status", a["overall_status"]),
            ("Review state", "Finalized " + (a["finalized_at"] or "") if a["finalized"] else "Draft - not finalized"),
            ("Status note", a["status_note"]), ("Final comment", a.get("final_comment") or "")]


def to_csv(a):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["FlowPilot Status Report"])
    for k, v in _summary_rows(a):
        w.writerow([k, _safe(v)])
    w.writerow([])
    w.writerow(["Major findings"])
    for o in a["observations"]:
        w.writerow([_safe(o)])
    w.writerow([])
    w.writerow(["Recommended actions"])
    for r in a["recommended_actions"]:
        w.writerow([_safe(r)])
    w.writerow([])
    w.writerow(["Row", "Column", "Issue", "Severity", "Explanation", "Status", "Decision", "Comment"])
    for e in a["exceptions"]:
        w.writerow([e["row"], _safe(e["column"]), e["issue"], e["severity"], _safe(e["explanation"]), e["status"], e["decision"], _safe(e["comment"])])
    return out.getvalue()


def to_pdf(a):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    P = lambda t, s=st["BodyText"]: Paragraph(escape(str(t)), s)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36, title="FlowPilot Status Report")
    el = [Paragraph("FlowPilot Status Report", st["Title"])]
    t = Table([[P(k), P(v)] for k, v in _summary_rows(a)], colWidths=[120, 400])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EAF1FF")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el += [t, Spacer(1, 12), Paragraph("Major findings", st["Heading2"])]
    el += [P("- " + o) for o in a["observations"]] + [Paragraph("Recommended actions", st["Heading2"])]
    el += [P("- " + r) for r in a["recommended_actions"]] + [Paragraph("Exceptions", st["Heading2"])]
    shown = a["exceptions"][:300]
    data = [["Row", "Issue", "Severity", "Explanation", "Status"]] + [
        [e["row"], P(e["issue"], small), e["severity"], P(e["explanation"], small), e["decision"] if e["status"] == "Pending" and e["decision"] != "None" else e["status"]] for e in shown]
    ex = Table(data, colWidths=[32, 90, 52, 280, 66], repeatRows=1)
    ex.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1D4ED8")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el.append(ex)
    if len(a["exceptions"]) > len(shown):
        el.append(P(f"Showing first {len(shown)} of {len(a['exceptions'])} exceptions. Download the CSV for the full list.", small))
    doc.build(el)
    return buf.getvalue()
