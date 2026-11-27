import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
from statistics import fmean
from xml.sax.saxutils import escape

FORMATS = {
    "csv": ("text/csv; charset=utf-8", 20000),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 20000),
    "pdf": ("application/pdf", 750),
}


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def sections(filters, readings, alerts):
    groups = {}
    fault_rows = []
    measurement_rows = []
    for row in readings:
        sensor = row["sensor_id"], row["device"], row["sensor"], row["unit"]
        values, counts = groups.setdefault(sensor, ([], dict(Reliable=0, Suspicious=0, Unavailable=0)))
        counts[row["status"]] += 1
        if row["value"] is not None:
            values.append(row["value"])
            measurement_rows.append((utc(row["observed_at"]), row["device"], row["sensor"],
                                     row["sensor_id"], row["value"], row["unit"], row["status"]))
        if row["status"] != "Reliable":
            fault_rows.append((utc(row["observed_at"]), row["device"], row["sensor"], row["status"],
                               row["code"], row["detail"]))
    summary = [
        (*sensor, *counts.values(), round(min(values), 4) if values else None,
         round(fmean(values), 4) if values else None, round(max(values), 4) if values else None)
        for sensor, (values, counts) in sorted(groups.items())
    ]
    return [
        ("Report filters", ("Field", "Value"), [
            ("Start UTC", utc(filters["start"])), ("End UTC (exclusive)", utc(filters["end"])),
            ("Device", filters["device_id"] or "All owned devices"),
            ("Sensor ID", filters["sensor_id"] or "All matching sensors"),
            ("Reliability", filters["status"] or "All statuses"),
        ]),
        ("Summary", ("Sensor ID", "Device", "Sensor", "Unit", "Reliable", "Suspicious", "Unavailable",
                     "Minimum", "Mean", "Maximum"), summary),
        ("Measurements", ("Time UTC", "Device", "Sensor", "Sensor ID", "Value", "Unit", "Reliability"),
         measurement_rows),
        ("Fault events", ("Time UTC", "Device", "Sensor", "Reliability", "Code", "Explanation"), fault_rows),
        ("Security alerts", ("Time UTC", "Device", "Code", "Explanation"),
         [(utc(row["occurred_at"]), row["device"], row["code"], row["detail"]) for row in alerts]),
    ]


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def encode_csv(data):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    headers = ("Section", "Time UTC", "Device", "Sensor", "Sensor ID", "Unit", "Reliability", "Code",
               "Value", "Reliable", "Suspicious", "Unavailable", "Minimum", "Mean", "Maximum", "Detail")
    writer.writerow(headers)
    report_filters, summary, measurements, faults, alerts = (section[2] for section in data)
    rows = [
        ("Report filters", None, None, None, None, None, None, field, None, None, None, None,
         None, None, None, value) for field, value in report_filters
    ]
    rows.extend(("Summary", None, device, sensor, sid, unit, None, None, None, good, bad, missing,
                 low, mean, high, None)
                for sid, device, sensor, unit, good, bad, missing, low, mean, high in summary)
    rows.extend(("Measurements", at, device, sensor, sid, unit, status, None, value, None, None, None,
                 None, None, None, None) for at, device, sensor, sid, value, unit, status in measurements)
    rows.extend(("Fault events", at, device, sensor, None, None, status, code, None, None, None, None,
                 None, None, None, detail) for at, device, sensor, status, code, detail in faults)
    rows.extend(("Security alerts", at, device, None, None, None, None, code, None, None, None, None,
                 None, None, None, detail) for at, device, code, detail in alerts)
    writer.writerows([safe_cell(cell) for cell in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def encode_xlsx(data):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill

    workbook = Workbook(write_only=True)
    for name, headers, rows in data:
        sheet = workbook.create_sheet(name)
        sheet.freeze_panes = "A2"
        fields = []
        for field in headers:
            cell = WriteOnlyCell(sheet, value=field)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1C5949")
            fields.append(cell)
        sheet.append(fields)
        for row in rows:
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def encode_pdf(data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=32, rightMargin=32,
                                 topMargin=32, bottomMargin=32, title="AgriConnect Sensor Report")
    styles = getSampleStyleSheet()
    cell_style = styles["BodyText"].clone("Report Cell", fontSize=8, leading=10)
    story = [Paragraph("AgriConnect Sensor Report", styles["Title"])]
    for name, headers, rows in data:
        story.append(Paragraph(name, styles["Heading2"]))
        if not rows:
            story.append(Paragraph("No matching records.", styles["BodyText"]))
            continue
        cells = [[Paragraph(escape(str(cell)) if cell is not None else "", cell_style) for cell in row]
                 for row in (headers, *rows)]
        widths = [document.width / len(headers)] * len(headers)
        if headers[-1] == "Explanation":
            widths = [document.width * 0.62 / (len(headers) - 1)] * (len(headers) - 1)
            widths.append(document.width * 0.38)
        table = LongTable(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dcebe2")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f8f5")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.extend((table, Spacer(1, 8)))
    document.build(story)
    return output.getvalue()


ENCODERS = {"csv": encode_csv, "xlsx": encode_xlsx, "pdf": encode_pdf}
