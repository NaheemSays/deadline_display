"""The deadlines workbook.

One layout serves three purposes, so that whatever the app exports can be
imported again: a blank workbook to type into, an export of the current list,
and the file the Excel page's import reads.

Sheets: Deadlines (columns A to F are typed, G to I work themselves out),
Types, Settings, How to use and, in an export, Completed (a record only).
"""
import datetime as dt
import io
import math

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from colours import TAG_COLOURS, WEB_INK, dark

FONT = "Arial"
# every tag colour but White as Excel writes it: the six inks, and each mixed colour as its blend
INK = {name: WEB_INK[name].lstrip("#").upper() for name in TAG_COLOURS if name != "White"}
HEADS = [
    ("Date due", 13, "The current deadline date, typed as dd/mm/yyyy. After an extension this is the new date."),
    ("Case ref", 14, "Your case reference. Stored as text, so a final zero is kept."),
    ("Deadline", 38, "A short description. About 35 characters fit on the small screen."),
    ("Type", 25, "Pick from the list. The Types sheet holds the list."),
    ("Original date", 14, "Only when an extension has been agreed: the date the deadline was first due."),
    ("Completed", 11, "Choose Yes to leave a row out when the workbook is imported."),
    ("Day", 7, "Automatic. The weekday of the date due, as a check on the date."),
    ("Days left", 10, "Automatic. Days until the date due. A minus figure is overdue."),
    ("Shows as", 12, "Automatic. How the screens will treat this row."),
]
COLS = "ABCDEFGHI"
THIN = Side(style="thin", color="D0D0D0")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTRE = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")


def fnt(size=10, bold=False, color="000000"):
    return Font(name=FONT, size=size, bold=bold, color=color)


def fill(hexcolor):
    return PatternFill(start_color=hexcolor, end_color=hexcolor, fill_type="solid")


GREY = fill("F2F2F2")


def serial(y, m, d):
    return (dt.date(y, m, d) - dt.date(1899, 12, 30)).days


def shows_as(r):
    """The band a row is in, as the app's own pages name it: up to the next working day, then the
    days counted as this week, then the days counted as next week (all three on the Settings sheet)."""
    return ('=IF(A{r}="","",IF(F{r}="Yes","Hidden",IF(A{r}<TODAY(),"Overdue",'
            'IF(A{r}=TODAY(),"Today",IF(A{r}<=Settings!$B$4,"Next working day",'
            'IF(A{r}<=Settings!$B$4+Settings!$B$2,"This week",'
            'IF(A{r}<=Settings!$B$4+Settings!$B$2+Settings!$B$3,"Next week","Later")))))))').format(r=r)


def head_row(ws, titles, row=1):
    for i, (title, width) in enumerate(titles):
        c = ws.cell(row=row, column=i + 1, value=title)
        c.font = fnt(10, bold=True, color="FFFFFF")
        c.fill = fill("1C1C1C")
        c.alignment = CENTRE
        c.border = BOX
        ws.column_dimensions[COLS[i]].width = width
    ws.row_dimensions[row].height = 22


def rule(ws, cells, formula, **look):
    ws.conditional_formatting.add(cells, FormulaRule(formula=[formula], **look))


def validation(ws, cells, title, message, style="stop", **kind):
    dv = DataValidation(allow_blank=True, **kind)
    dv.errorStyle, dv.errorTitle, dv.error, dv.showErrorMessage = style, title, message, True
    dv.add(cells)
    ws.add_data_validation(dv)


def build(types, week_days=5, rows=(), completed=None, exported=None, next_days=7, office_days=(0, 1, 2, 3, 4),
          holidays=()):
    """Return the workbook as bytes.

    types      dicts with name, family, fill (background), edge (outline) and label
    week_days  the days counted as this week, which follow the next working day
    next_days  the days counted as next week, which follow those
    office_days  the days of the week the office works, as numbers with Monday as 0
    holidays   the bank holidays the workbook should know of (dates), for finding the next working day
    rows       live deadlines: dicts with date, ref, text, type and orig (dates or None)
    completed  None for a blank workbook; otherwise rows for the Completed record sheet:
               (date, ref, text, type, orig, completed on, completed by)
    exported   when the copy was taken (a datetime), for the note on the How to use sheet
    """
    rows = list(rows)
    last = max(501, len(rows) + 201)             # last row laid out for typing on the Deadlines sheet
    types_last = max(60, len(types) + 21)
    wb = Workbook()

    # ---- Deadlines
    ws = wb.active
    ws.title = "Deadlines"
    for i, (title, width, note) in enumerate(HEADS):
        c = ws.cell(row=1, column=i + 1, value=title)
        c.font = fnt(10, bold=True, color="FFFFFF")
        c.fill = fill("7A7A7A" if i >= 6 else "1C1C1C")
        c.alignment = CENTRE
        c.border = BOX
        cm = Comment(note, "Deadline board")
        cm.width, cm.height = 260, 70
        c.comment = cm
        ws.column_dimensions[COLS[i]].width = width
    ws.row_dimensions[1].height = 22
    for r in range(2, last + 1):
        ws.cell(row=r, column=7, value='=IF(A{r}="","",TEXT(A{r},"ddd"))'.format(r=r))
        ws.cell(row=r, column=8, value='=IF(OR(A{r}="",F{r}="Yes"),"",A{r}-TODAY())'.format(r=r))
        ws.cell(row=r, column=9, value=shows_as(r))
        for col in range(1, 10):
            c = ws.cell(row=r, column=col)
            c.border = BOX
            c.font = fnt(10, color="595959" if col >= 7 else "000000")
            if col >= 7:
                c.fill = GREY
            c.alignment = LEFT if col == 3 else CENTRE
        ws.cell(row=r, column=1).number_format = "dd/mm/yyyy"
        ws.cell(row=r, column=2).number_format = "@"
        ws.cell(row=r, column=5).number_format = "dd/mm/yyyy"
        ws.cell(row=r, column=8).number_format = "0"
    for r, item in enumerate(rows, start=2):
        ws.cell(row=r, column=1, value=item["date"])
        ws.cell(row=r, column=2, value=str(item["ref"]))
        ws.cell(row=r, column=3, value=item["text"])
        ws.cell(row=r, column=4, value=item["type"])
        if item.get("orig"):
            ws.cell(row=r, column=5, value=item["orig"])

    validation(ws, "A2:A%d" % last, "Date needed", "Enter the date as dd/mm/yyyy, for example 11/12/2026.",
               type="date", operator="between", formula1=str(serial(2020, 1, 1)), formula2=str(serial(2099, 12, 31)))
    validation(ws, "C2:C%d" % last, "Long description",
               "More than about 35 characters will be cut short on the small screen. Keep it anyway?",
               style="warning", type="textLength", operator="lessThanOrEqual", formula1="35")
    validation(ws, "D2:D%d" % last, "Pick a type", "Choose a type from the list. The Types sheet holds the list.",
               type="list", formula1="TypeList")
    validation(ws, "E2:E%d" % last, "Check the original date",
               "The original date is normally a date earlier than the Date due. Keep it anyway?",
               style="warning", type="custom", formula1="AND(ISNUMBER(E2),E2<$A2)")
    validation(ws, "F2:F%d" % last, "Completed", "Choose Yes, or leave the cell empty.", type="list", formula1='"Yes"')

    type_cells = "D2:D%d" % last
    rule(ws, "A2:I%d" % last, '$F2="Yes"', font=Font(color="9A9A9A", strike=True), stopIfTrue=True)

    def has(column, colour):
        """A formula: this row's type has that colour in that column of the Types sheet."""
        return 'INDEX(Types!$%s$2:$%s$%d,MATCH($D2,Types!$A$2:$A$%d,0))="%s"' % (
            column, column, types_last, types_last, colour)

    # The Type cell takes the tag's background. A white tag has its lettering in the outline colour instead.
    for name, hexcolor in INK.items():
        rule(ws, type_cells, has("C", name), fill=fill(hexcolor),
             font=Font(color="FFFFFF" if dark(name) else "1C1C1C", bold=True))
    for name in TAG_COLOURS:
        rule(ws, type_cells, "AND(%s,%s)" % (has("C", "White"), has("D", name)),
             font=Font(color=INK[name] if name in INK and dark(name) else "1C1C1C", bold=True))
    overdue = 'AND($A2<>"",$A2<TODAY(),$F2<>"Yes")'
    for cells in ("A2:A%d" % last, "H2:I%d" % last):
        rule(ws, cells, overdue, font=Font(color="B4281E", bold=True))
    rule(ws, "I2:I%d" % last, 'OR($I2="Today",$I2="Next working day")', font=Font(color="000000", bold=True))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:I%d" % last
    ws.print_title_rows = "1:1"

    # ---- Types
    ts = wb.create_sheet("Types")
    head_row(ts, [("Type", 26), ("Family", 28), ("Background", 13), ("Outline", 13), ("Short label", 16)])
    for r in range(2, types_last + 1):
        t = types[r - 2] if r - 2 < len(types) else {}
        for col, key in enumerate(("name", "family", "fill", "edge", "label"), start=1):
            c = ts.cell(row=r, column=col, value=t.get(key))
            c.font = fnt(10)
            c.border = BOX
            c.alignment = LEFT if col <= 2 else CENTRE
    for column, title in (("C", "Background"), ("D", "Outline")):
        validation(ts, "%s2:%s%d" % (column, column, types_last), title,
                   "Pick a colour from the list: one of the small screen's six, or a mix of two of them.",
                   type="list", formula1='"%s"' % ",".join(TAG_COLOURS))
        for name, hexcolor in INK.items():
            rule(ts, "%s2:%s%d" % (column, column, types_last), '$%s2="%s"' % (column, name), fill=fill(hexcolor),
                 font=Font(color="FFFFFF" if dark(name) else "1C1C1C", bold=True))
    validation(ts, "E2:E%d" % types_last, "Long label",
               "Labels longer than 13 characters may not fit the tag on the small screen. Keep it anyway?",
               style="warning", type="textLength", operator="lessThanOrEqual", formula1="13")
    ts.column_dimensions["F"].width = 3
    ts.column_dimensions["G"].width = 110
    notes = [
        ("Notes", True),
        ("Background and Outline are the two colours of the type tag on the screens. The first six in the list are the small screen's own colours.", False),
        ("The others are mixed colours: two of the six side by side, pixel by pixel, on the small screen, shown here as the blend the eye sees.", False),
        ("Give both the same colour for a solid tag. White with a Black outline is the plain outlined tag.", False),
        ("Short label is the wording on the tag on the small screen: 13 characters at most.", False),
        ("Family gathers types under one heading where a type is picked in the app.", False),
        ("To add a type, fill in the next empty row. Importing the workbook adds it to the app.", False),
        ("Keep the list free of gaps: an empty row in the middle hides the types below it from the drop-down.", False),
        ("Types already in the app are changed on its Types page, not here.", False),
    ]
    for i, (text, bold) in enumerate(notes, start=1):
        c = ts.cell(row=i, column=7, value=text)
        c.font = fnt(10, bold=bold)
        c.alignment = Alignment(vertical="center")
    ts.freeze_panes = "A2"
    name = DefinedName("TypeList", attr_text="OFFSET(Types!$A$2,0,0,COUNTA(Types!$A$2:$A$%d),1)" % types_last)
    try:
        wb.defined_names["TypeList"] = name          # openpyxl 3.1 and later
    except TypeError:
        wb.defined_names.append(name)                # openpyxl 3.0

    # ---- Settings
    ss = wb.create_sheet("Settings")
    head_row(ss, [("Setting", 42), ("Value", 10), ("What it does", 95)])
    holidays = sorted(holidays)
    last_holiday = max(2, len(holidays) + 1)
    days_off = "Settings!$E$2:$E$%d" % last_holiday
    if set(office_days) == {0, 1, 2, 3, 4}:
        next_day = "=WORKDAY(TODAY(),1,%s)" % days_off
    else:
        # an office that works other days: a 1 marks each day of the week, Monday first, that it does not
        next_day = '=WORKDAY.INTL(TODAY(),1,"%s",%s)' % (
            "".join("0" if day in office_days else "1" for day in range(7)), days_off)
    settings = (
        ("Days counted as this week, after the next working day", int(week_days),
         "A deadline due in this many days after the next working day shows as This week. Used only by the Shows "
         "as column of this workbook. The screens take their own figure from the app's settings in Home Assistant."),
        ("Days counted as next week", int(next_days),
         "A deadline due in this many days after those shows as Next week. Used only by the Shows as column of "
         "this workbook, in the same way."),
        ("Next working day", next_day,
         "Automatic. The first day after today that is an office day and not one of the bank holidays listed in "
         "column E. A deadline due by then shows as Next working day."))
    for row, (name, value, what) in enumerate(settings, start=2):
        for column, content in zip("ABC", (name, value, what)):
            cell = ss["%s%d" % (column, row)]
            cell.value = content
            cell.font = fnt(10, bold=(column == "B"))
            cell.border = BOX
            cell.alignment = CENTRE if column == "B" else Alignment(vertical="center", wrap_text=True)
        ss.row_dimensions[row].height = 30
    ss["B4"].number_format = "ddd dd/mm/yyyy"
    ss["B4"].fill = GREY
    ss.column_dimensions["B"].width = 16
    validation(ss, "B2:B3", "Days", "Enter a whole number of days from 0 to 31.",
               type="whole", operator="between", formula1="0", formula2="31")
    ss.column_dimensions["D"].width = 3
    ss.column_dimensions["E"].width = 34
    head = ss.cell(row=1, column=5, value="Bank holidays (England and Wales)")
    head.font = fnt(10, bold=True, color="FFFFFF")
    head.fill = fill("1C1C1C")
    head.alignment = CENTRE
    head.border = BOX
    for row, day in enumerate(holidays, start=2):
        cell = ss.cell(row=row, column=5, value=day)
        cell.number_format = "ddd dd/mm/yyyy"
        cell.font = fnt(10)
        cell.border = BOX
        cell.alignment = CENTRE

    # ---- How to use
    hs = wb.create_sheet("How to use")
    for i, (_, width, _) in enumerate(HEADS):
        hs.column_dimensions[COLS[i]].width = width

    def para(row, text, bold=False, size=10):
        hs.merge_cells(start_row=row, start_column=1, end_row=row, end_column=9)
        c = hs.cell(row=row, column=1, value=text)
        c.font = fnt(size, bold=bold)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        hs.row_dimensions[row].height = max(15, 14 * math.ceil(len(text) / 150)) if size == 10 else 22

    para(1, "How to use this workbook", bold=True, size=14)
    if completed is None:
        para(2, "A blank workbook for loading deadlines into the Deadline board app in Home Assistant.")
    else:
        para(2, "A copy of the deadline list taken on %s. The Deadlines sheet holds the live deadlines and the "
                "Completed sheet is a record of those dealt with." % (exported or dt.datetime.now()).strftime("%d/%m/%Y at %H:%M"))
    para(4, "Where to type", bold=True)
    para(5, "Type in columns A to F of the Deadlines sheet. The grey columns G to I fill themselves in.")
    para(7, "Steps", bold=True)
    steps = [
        "1. Add one row per deadline. The order does not matter: the screens sort by date.",
        "2. Date due is the current deadline. If an extension has been agreed, put the new date in Date due and the "
        "date it was first due in Original date.",
        "3. Case ref is stored as text, so a reference such as 123456.010 keeps its final zero.",
        "4. Keep Deadline to about 35 characters so that it fits on the small screen.",
        "5. Pick Type from the drop-down list.",
        "6. Save the workbook. In Home Assistant open Deadlines, then Excel and backup, choose this file and select "
        "Import.",
        "7. Importing only adds. Rows already in the list, and rows with Yes under Completed, are left out.",
        "8. To change, extend or complete a deadline that is already in the list, use the Deadlines page, not this "
        "workbook. A changed row would be imported as a second deadline.",
    ]
    for i, text in enumerate(steps):
        para(8 + i, text)
    para(17, "Example row", bold=True)
    ex_h, ex = 18, 19
    for i, (title, _, _) in enumerate(HEADS):
        c = hs.cell(row=ex_h, column=i + 1, value=title)
        c.font = fnt(10, bold=True, color="FFFFFF")
        c.fill = fill("7A7A7A" if i >= 6 else "1C1C1C")
        c.alignment = CENTRE
        c.border = BOX
    hs.cell(row=ex, column=1, value=dt.date(2026, 12, 11)).number_format = "dd/mm/yyyy"
    hs.cell(row=ex, column=2, value="123456.010").number_format = "@"
    hs.cell(row=ex, column=3, value="Exchange witness statements")
    hs.cell(row=ex, column=4, value="Witness statements")
    hs.cell(row=ex, column=5, value=dt.date(2026, 11, 27)).number_format = "dd/mm/yyyy"
    hs.cell(row=ex, column=7, value='=IF(A{r}="","",TEXT(A{r},"ddd"))'.format(r=ex))
    hs.cell(row=ex, column=8, value='=IF(OR(A{r}="",F{r}="Yes"),"",A{r}-TODAY())'.format(r=ex)).number_format = "0"
    hs.cell(row=ex, column=9, value=shows_as(ex))
    for col in range(1, 10):
        c = hs.cell(row=ex, column=col)
        c.border = BOX
        c.font = fnt(10, color="595959" if col >= 7 else "000000")
        c.alignment = LEFT if col == 3 else CENTRE
        if col >= 7:
            c.fill = GREY
    hs.cell(row=ex, column=4).fill = fill(INK["Green"])
    hs.cell(row=ex, column=4).font = fnt(10, bold=True, color="FFFFFF")
    hs.sheet_view.showGridLines = False

    # ---- Completed (exports only): a record, never imported
    sheets = [ws, ts, ss, hs]
    if completed is not None:
        cs = wb.create_sheet("Completed")
        head_row(cs, [("Date due", 13), ("Case ref", 14), ("Deadline", 38), ("Type", 25), ("Original date", 14),
                      ("Completed on", 18), ("Completed by", 22)])
        for r, values in enumerate(completed, start=2):
            for col, v in enumerate(values, start=1):
                c = cs.cell(row=r, column=col, value=v)
                c.font = fnt(10)
                c.border = BOX
                c.alignment = LEFT if col in (3, 7) else CENTRE
                if col in (1, 5):
                    c.number_format = "dd/mm/yyyy"
                elif col == 2:
                    c.number_format = "@"
        cs.freeze_panes = "A2"
        sheets.append(cs)

    for sheet in sheets:
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    wb.active = 0
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
