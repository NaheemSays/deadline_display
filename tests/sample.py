"""A made-up list for trial pictures of the display. No real matters: the references are invented."""
import datetime as dt

TODAY = dt.date(2026, 12, 4)                      # Friday 4 December 2026
UPDATED = dt.datetime(2026, 12, 4, 17, 52)


def D(day, month=12, year=2026):
    return dt.date(year, month, day)


# date, description, type, original date if the deadline was extended
ROWS = [
    (D(2), "File directions questionnaire", "Directions Questionnaire", D(25, 11)),
    (D(4), "Trial (1 day)", "Trial", None),
    (D(7), "Insurer's liability decision", "Liability decision time", None),
    (D(8), "Stage 2 pack: response due", "Portal deadline", None),
    (D(9), "Unless order: serve schedule", "Court deadline", None),
    (D(11), "Repair and hire invoices: reply due", "VD/Hire", None),
    (D(14), "Small claims hearing", "OIC hearing", None),
    (D(15), "Pay hearing fee", "Court fee", None),
    (D(18), "Exchange witness statements", "Witness statements", D(4)),
    (D(21), "Serve medical report", "Medical", None),
    (D(23), "Limitation expires", "Limitation", None),
    (D(30), "Agree locus plans", "Agree locus plans", None),
    (D(5, 1, 2027), "Stage 3 hearing", "Stage 3 hearing", None),
    (D(8, 1, 2027), "Serve updated schedule of loss", "Updated schedule", None),
    (D(12, 1, 2027), "Questions to the engineer", "Questions to experts", None),
    (D(15, 1, 2027), "Disclosure by list", "Disclosure", None),
    (D(14, 6, 2027), "Trial window opens", "Trial", None),
]


# The standard types as version 1.4 had them, fixed here so that the trial pictures can be drawn again exactly.
TYPES_14 = [
    ('Liability decision time', 'Pre-issue', 'White', 'Blue', 'Liability'),
    ('Portal deadline', 'Pre-issue', 'White', 'Blue', 'Portal'),
    ('Limitation', 'Limitation', 'Red', 'Red', 'Limitation'),
    ('Defence', 'Defence and directions', 'Green', 'Green', 'Defence'),
    ('Directions Questionnaire', 'Defence and directions', 'Green', 'Green', 'DQ'),
    ('Court deadline', 'Defence and directions', 'Green', 'Green', 'Court'),
    ('Trial', 'Trial and hearings', 'Black', 'Black', 'Trial'),
    ('CCMC hearing', 'Trial and hearings', 'Black', 'Black', 'CCMC'),
    ('Application hearing', 'Trial and hearings', 'Black', 'Black', 'App. hearing'),
    ('Stage 3 hearing', 'Trial and hearings', 'Black', 'Black', 'Stage 3'),
    ('OIC hearing', 'Trial and hearings', 'Black', 'Black', 'OIC hearing'),
    ('Other hearing', 'Trial and hearings', 'Black', 'Black', 'Hearing'),
    ('Court fee', 'Fees', 'Blue', 'Blue', 'Fees'),
    ('Hire', 'Hire', 'Blue', 'Blue', 'Hire'),
    ('Witness statements', 'Statements and disclosure', 'Green', 'Green', 'Statements'),
    ('Disclosure', 'Statements and disclosure', 'Green', 'Green', 'Disclosure'),
    ('Medical', 'Experts', 'Yellow', 'Yellow', 'Medical'),
    ('Expert report', 'Experts', 'Yellow', 'Yellow', 'Expert report'),
    ('Questions to experts', 'Experts', 'Yellow', 'Yellow', 'Expert Qs'),
    ('Responses from experts', 'Experts', 'Yellow', 'Yellow', 'Expert reply'),
    ('Joint report', 'Experts', 'Yellow', 'Yellow', 'Joint report'),
    ('Agree locus plans', 'Other', 'White', 'Black', 'Locus plans'),
    ('Updated schedule', 'Other', 'White', 'Black', 'Upd. schedule'),
    ('Other', 'Other', 'White', 'Black', 'Other'),
]


def view(board, style=None, rows=None, footer=True, screen=None, turns=None):
    """The same dictionary that the app's own Board.view() hands to draw_page."""
    types = {}
    for name, family, fill, edge, label in TYPES_14:
        types[name] = (board.ink_of(fill), board.ink_of(edge), label)
    # the proposed rework of "Hire": a pre-issue type, shown like the other pre-issue types
    types["VD/Hire"] = ("paper", "blue", "VD/Hire")
    rows = [dict(date=d, ref="1234%02d.001" % (i + 1), text=text, type=kind, orig=orig, id=i + 1)
            for i, (d, text, kind, orig) in enumerate(rows or ROWS)]
    more = {}
    if screen:                                    # app 1.5 and later: a screen of another size
        more = dict(height=screen["h"] // screen["scale"])
    pages = board.paginate(rows, TODAY, 7, footer=False, **more)
    if len(pages) > 1:
        pages = board.paginate(rows, TODAY, 7, footer=True, **more)
    v = dict(today=TODAY, week_days=7, types=types, pages=pages, rows=rows, dash="", tag_outline=2,
             title="", missing=False, battery_low=False, updated=UPDATED, version=1)
    if style:
        v["style"] = style
    if screen:
        v["screen"] = screen
    if turns:
        v["turns"] = turns
    return v
