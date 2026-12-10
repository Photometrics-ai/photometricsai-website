"""
Civil Lighting Design — issue HTML/text generator.

Builds one issue as an engineering drawing sheet: a zoned border (column
numbers top and bottom, like a real sheet frame), a drawing-number tab,
general notes, each section drawn as a numbered detail with match lines
between them, a parts list (the issue's contents) stacked on top of the
title block, and a title block laid out the way a BS 8888 / ASME sheet
draws one: a row of small labelled cells (Designed by, Checked by,
Approved by - date, Filename, Date, Scale), then the owner, title,
drawing number, edition and sheet.

Everything is live HTML tables, not images. The previous version baked the
title block and masthead into PNGs to guarantee the drafting typeface, but
that made the most structural part of the sheet a picture: unreadable with
images off (Gmail and Outlook block them by default for new senders), not
selectable, and blurry when scaled on phones. Ruled table cells carry the
title-block look on their own; the typeface degrades gracefully to Arial,
which in tracked uppercase reads close to CAD lettering anyway.

Why the whole design goes in the email body: Buttondown's template
variables have no slot for an issue's body, and its raw-HTML "naked mode"
is a Professional-plan feature. On the free plan the body is the only
place the design can live, so this output is pasted (or POSTed) as the
email body and renders inside Buttondown's Classic template, which adds
little chrome of its own. Buttondown appends its own unsubscribe footer,
so the sheet does not add a second one.

Usage: edit ISSUE below, then
    python build_issue.py
Writes issue-preview.html and issue-preview.txt next to this script.
"""

from datetime import date
from html import escape
from pathlib import Path

HERE = Path(__file__).parent

INK = "#1a1a2e"          # linework and lettering
HAIRLINE = "#8a94a3"     # thin internal grid lines
LABEL = "#5a6472"        # small cell labels
BODY_TEXT = "#2a3138"
MUTED = "#718096"
BRAND_INK = "#2A6F9B"    # brand blue, text-safe on white (5.5:1)
PAPER = "#ffffff"
DESK = "#eef1f4"         # background around the sheet

SANS = "Arial,Helvetica,sans-serif"
LETTERING = "'Overpass',Arial,Helvetica,sans-serif"   # tracked caps; Arial fallback

SHEET_W = 640
ZONES = 4                # column zones across the sheet frame

EVARILABS_URL = "https://evarilabs.com"
ORIGINAL_SECTION = "From EvariLABS"


def _caps(text, size, weight=400, color=INK, spacing=1.2, extra=""):
    return (f'<span style="font-family:{LETTERING};font-size:{size}px;font-weight:{weight};'
            f'letter-spacing:{spacing}px;text-transform:uppercase;color:{color};{extra}">{text}</span>')


def _zone_row(position):
    """Column numbers along the sheet frame, separated by short ticks."""
    border = "border-bottom" if position == "top" else "border-top"
    cells = []
    for i in range(1, ZONES + 1):
        left = "" if i == 1 else f"border-left:1px solid {INK};"
        cells.append(
            f'<td align="center" width="{100 // ZONES}%" style="height:16px;{left}font-family:{LETTERING};font-size:9px;'
            f'color:{INK};letter-spacing:1px;line-height:16px;">{i}</td>')
    return (f'<tr><td colspan="3" style="{border}:1px solid {INK};padding:0;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            f'<tr>{"".join(cells)}</tr></table></td></tr>')


def _drawing_tab(drawing_no):
    """Drawing-number tab in the top-left corner, as repeated on real sheets
    so the number is visible when sheets are filed or rolled."""
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
            f'style="border:1px solid {INK};"><tr>'
            f'<td style="padding:4px 10px;">{_caps(drawing_no, 11, 700, spacing=1.5)}</td>'
            f'</tr></table>')


def _masthead(issue_str, publish_date):
    return f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td valign="top">{_drawing_tab(f"CLD-{issue_str}")}</td>
            <td valign="top" align="right">{_caps(f"ISSUE {issue_str} &nbsp;&middot;&nbsp; {publish_date.strftime('%B %Y')}", 10, 400, LABEL, 1.5)}</td>
          </tr>
        </table>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 4px;">
          <tr><td align="center" style="font-family:{LETTERING};font-size:30px;font-weight:700;letter-spacing:5px;color:{INK};line-height:1.15;text-transform:uppercase;">
            Civil Lighting Design
          </td></tr>
        </table>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 6px;">
          <tr><td style="border-bottom:3px solid {INK};font-size:0;line-height:0;height:6px;">&nbsp;</td></tr>
          <tr><td style="border-bottom:1px solid {INK};font-size:0;line-height:0;height:3px;">&nbsp;</td></tr>
        </table>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 30px;">
          <tr><td align="center">{_caps("Infrastructure &nbsp;&middot;&nbsp; Standards &nbsp;&middot;&nbsp; Safety &nbsp;&middot;&nbsp; Tools", 10, 400, LABEL, 2)}</td></tr>
        </table>"""


def _general_notes(notes):
    rows = "".join(
        f'<tr><td valign="top" style="width:24px;padding:0 0 8px;font-family:{LETTERING};font-size:13px;'
        f'font-weight:700;color:{INK};">{i}.</td>'
        f'<td valign="top" style="padding:0 0 8px;font-family:{SANS};font-size:14px;line-height:1.6;'
        f'color:{BODY_TEXT};">{note}</td></tr>'
        for i, note in enumerate(notes, 1))
    return f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 8px;">
          <tr><td style="padding:0 0 10px;">{_caps("General notes", 12, 700, spacing=2, extra="border-bottom:1px solid " + INK + ";padding-bottom:2px;")}</td></tr>
          <tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{rows}</table></td></tr>
        </table>"""


def _matchline(next_label):
    """Dashed match line across the drawing area with the standard
    'MATCH LINE — SEE ...' callout under it."""
    return f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:26px 0 22px;">
          <tr>
            <td style="width:2px;border-left:2px solid {INK};height:12px;font-size:0;line-height:0;">&nbsp;</td>
            <td style="border-bottom:2px dashed {INK};font-size:0;line-height:0;height:6px;">&nbsp;</td>
            <td style="width:2px;border-right:2px solid {INK};height:12px;font-size:0;line-height:0;">&nbsp;</td>
          </tr>
          <tr><td colspan="3" align="center" style="padding-top:6px;">{_caps(f"Match line &mdash; see {next_label}", 9, 400, LABEL, 2)}</td></tr>
        </table>"""


def _bubble(number):
    """Detail callout bubble. Outlook ignores border-radius and draws a
    square tag instead, which is still a valid drafting callout."""
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td align="center" valign="middle" width="30" height="30" style="width:30px;height:30px;'
            f'border:2px solid {INK};border-radius:50%;font-family:{LETTERING};font-size:13px;'
            f'font-weight:700;color:{INK};line-height:26px;">{number}</td></tr></table>')


def _detail(letter, section):
    """One section drawn as a detail: bubble + underlined view title +
    'SCALE: NTS', then each story as a numbered note."""
    stories = []
    for i, story in enumerate(section["stories"], 1):
        source = ""
        if story.get("source") and section["name"] != ORIGINAL_SECTION:
            # Existing conditions are lettered in italic on a real sheet; reporting on
            # someone else's work gets the same treatment.
            source = (f'<br><span style="font-family:{SANS};font-size:12px;font-style:italic;'
                      f'color:{MUTED};">Source: {story["source"]}</span>')
        headline = story["headline"]
        if story.get("url"):
            headline = f'<a href="{story["url"]}" style="color:{BRAND_INK};text-decoration:none;">{headline}</a>'
        stories.append(f"""
          <tr>
            <td valign="top" style="width:34px;padding:12px 0 12px;font-family:{LETTERING};font-size:12px;font-weight:700;color:{LABEL};letter-spacing:1px;">{letter}{i}</td>
            <td valign="top" style="padding:12px 0 12px;{'' if i == 1 else f'border-top:1px solid {HAIRLINE};'}">
              <div style="font-family:{SANS};font-size:15px;font-weight:700;line-height:1.35;color:{INK};margin:0 0 4px;">{headline}</div>
              <div style="font-family:{SANS};font-size:14px;line-height:1.6;color:{BODY_TEXT};">{story['body']}{source}</div>
            </td>
          </tr>""")
    return f"""
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 6px;">
          <tr>
            <td valign="middle" style="width:42px;">{_bubble(letter)}</td>
            <td valign="middle" style="padding-left:4px;">
              <div style="font-family:{LETTERING};font-size:15px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:{INK};border-bottom:2px solid {INK};padding-bottom:2px;display:inline-block;">Detail {letter} &mdash; {section['name']}</div>
              <div style="padding-top:3px;">{_caps("Scale: NTS", 9, 400, LABEL, 1.5)}</div>
            </td>
          </tr>
        </table>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{''.join(stories)}
        </table>"""


def _cell(label, value, width=None, value_size=12, value_weight=700, extra=""):
    w = f'width="{width}" ' if width else ""
    return (f'<td {w}valign="top" style="border:1px solid {INK};padding:4px 6px 6px;{extra}">'
            f'<div style="font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};'
            f'line-height:1.3;white-space:nowrap;">{label}</div>'
            f'<div style="font-family:{LETTERING};font-size:{value_size}px;font-weight:{value_weight};'
            f'letter-spacing:0.8px;text-transform:uppercase;color:{INK};line-height:1.3;padding-top:2px;">{value}</div>'
            f'</td>')


def _parts_list(sections):
    """The issue's contents, drawn as a parts list. As on a real drawing,
    items stack upward from the header row, which sits directly on top of
    the title block."""
    items = []
    for letter, section in zip("ABCDEFGH", sections):
        for i, story in enumerate(section["stories"], 1):
            items.append((f"{letter}{i}", story["headline"], section["name"]))
    rows = []
    for ref, title, sec in reversed(items):
        rows.append(
            f'<tr>'
            f'<td width="12%" style="border:1px solid {INK};border-bottom:0;padding:3px 6px;font-family:{LETTERING};font-size:10px;font-weight:700;color:{INK};">{ref}</td>'
            f'<td width="58%" style="border:1px solid {INK};border-bottom:0;padding:3px 6px;font-family:{SANS};font-size:11px;color:{BODY_TEXT};">{title}</td>'
            f'<td width="30%" style="border:1px solid {INK};border-bottom:0;padding:3px 6px;font-family:{LETTERING};font-size:9px;letter-spacing:0.6px;text-transform:uppercase;color:{LABEL};">{sec}</td>'
            f'</tr>')
    header = (
        f'<tr>'
        f'<td style="border:1px solid {INK};padding:3px 6px;font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};">Item ref</td>'
        f'<td style="border:1px solid {INK};padding:3px 6px;font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};">Title / description</td>'
        f'<td style="border:1px solid {INK};padding:3px 6px;font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};">Detail</td>'
        f'</tr>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="border-collapse:collapse;">{"".join(rows)}{header}</table>')


def _title_block(tb):
    """Laid out like the reference sheet: six labelled cells across, then
    owner (two rows high) beside title, drawing number, edition, sheet."""
    row1 = "".join([
        _cell("Designed by", tb["designed_by"], "17%"),
        _cell("Checked by", tb["checked_by"], "17%"),
        _cell("Approved by - date", tb["approved_by"], "22%"),
        _cell("Filename", tb["filename"], "16%", value_size=10),
        _cell("Date", tb["date"], "16%"),
        _cell("Scale", tb["scale"], "12%"),
    ])
    owner = (f'<td colspan="3" rowspan="2" align="center" valign="middle" style="border:1px solid {INK};padding:10px 6px;">'
             f'<div style="font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};text-align:left;">Owner</div>'
             f'<div style="font-family:{LETTERING};font-size:22px;font-weight:400;letter-spacing:4px;color:{INK};padding:6px 0;">'
             f'<a href="{EVARILABS_URL}" style="color:{INK};text-decoration:none;">{tb["owner"]}</a></div></td>')
    title = (f'<td colspan="3" align="center" style="border:1px solid {INK};padding:6px 6px 8px;">'
             f'<div style="font-family:{LETTERING};font-size:8px;letter-spacing:0.6px;color:{LABEL};text-align:left;">Title</div>'
             f'<div style="font-family:{LETTERING};font-size:17px;font-weight:700;letter-spacing:2.5px;color:{INK};text-transform:uppercase;padding-top:2px;">{tb["title"]}</div>'
             f'<div style="font-family:{LETTERING};font-size:9px;letter-spacing:1.2px;color:{LABEL};text-transform:uppercase;padding-top:2px;">{tb["subtitle"]}</div></td>')
    row3 = "".join([
        _cell("Drawing number", tb["drawing_no"], value_size=14, extra="text-align:center;"),
        _cell("Edition", tb["edition"]),
        _cell("Sheet", tb["sheet"]),
    ])
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="border-collapse:collapse;border:2px solid {INK};">'
            f'<tr>{row1}</tr><tr>{owner}{title}</tr><tr>{row3}</tr></table>')


def build_email_html(issue):
    n = issue["issue_number"]
    issue_str = f"{n:02d}"
    pub = issue["publish_date"]
    sections = issue["sections"]
    letters = "ABCDEFGH"

    body = [_masthead(issue_str, pub)]
    if issue.get("notes"):
        body.append(_general_notes(issue["notes"]))
    for idx, section in enumerate(sections):
        body.append(_matchline(f"detail {letters[idx]}"))
        body.append(_detail(letters[idx], section))

    tb = {
        "designed_by": issue.get("designed_by", "A. Isaak"),
        "checked_by": issue.get("checked_by", "&mdash;"),
        "approved_by": issue.get("approved_by", "&mdash;"),
        "filename": f"cld-{issue_str}.html",
        "date": pub.strftime("%m/%d/%y"),
        "scale": "NTS",
        "owner": "EvariLABS",
        "title": "Civil Lighting Design",
        "subtitle": f"Issue {issue_str} &mdash; {pub.strftime('%B %Y')}",
        "drawing_no": f"CLD-{issue_str}",
        "edition": issue.get("edition", "A"),
        "sheet": "1/1",
    }

    zone_top, zone_bottom = _zone_row("top"), _zone_row("bottom")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Civil Lighting Design &mdash; Issue {issue_str}</title>
<link href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;700&display=swap" rel="stylesheet">
</head>
<body style="margin:0;padding:0;background-color:{DESK};">
<div style="display:none;font-size:1px;color:{DESK};line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;">{escape(issue.get("preheader", f"Civil Lighting Design, Issue {issue_str}"))}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:{DESK};">
<tr><td align="center" style="padding:20px 8px;">

  <table role="presentation" width="{SHEET_W}" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:{SHEET_W}px;background-color:{PAPER};border:1px solid {INK};">
    {zone_top}
    <tr>
      <td style="width:14px;border-right:1px solid {INK};font-size:0;">&nbsp;</td>
      <td style="padding:8px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:2px solid {INK};">
          <tr><td style="padding:22px 26px 26px;">
{''.join(body)}
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:36px;">
              <tr><td>{_parts_list(sections)}</td></tr>
              <tr><td>{_title_block(tb)}</td></tr>
            </table>
          </td></tr>
        </table>
      </td>
      <td style="width:14px;border-left:1px solid {INK};font-size:0;">&nbsp;</td>
    </tr>
    {zone_bottom}
  </table>

</td></tr>
</table>
</body>
</html>
"""


def build_email_text(issue):
    issue_str = f"{issue['issue_number']:02d}"
    pub = issue["publish_date"]
    lines = [f"CIVIL LIGHTING DESIGN  |  CLD-{issue_str}  |  {pub.strftime('%B %Y').upper()}", ""]
    if issue.get("notes"):
        lines += ["GENERAL NOTES"] + [f"{i}. {n}" for i, n in enumerate(issue["notes"], 1)] + [""]
    for letter, section in zip("ABCDEFGH", issue["sections"]):
        lines += ["-" * 60, f"DETAIL {letter} - {section['name'].upper()}", ""]
        for i, story in enumerate(section["stories"], 1):
            lines += [f"{letter}{i}. {story['headline']}", f"    {story['body']}"]
            if story.get("url"):
                lines += [f"    {story['url']}"]
            if story.get("source") and section["name"] != ORIGINAL_SECTION:
                lines += [f"    Source: {story['source']}"]
            lines += [""]
    lines += ["-" * 60,
              f"Owner: EvariLABS ({EVARILABS_URL})",
              f"Drawing CLD-{issue_str}  |  Edition {issue.get('edition', 'A')}  |  "
              f"Date {pub.strftime('%m/%d/%y')}  |  Scale NTS  |  Sheet 1/1"]
    return "\n".join(lines)


# Sample content for reviewing the layout. Replace before sending.
ISSUE = {
    "issue_number": 1,
    "publish_date": date(2026, 10, 21),
    "preheader": "Sample issue: layout review",
    "notes": [
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor "
        "incididunt ut labore et dolore magna aliqua.",
        "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip.",
    ],
    "sections": [
        {"name": "From EvariLABS", "stories": [
            {"headline": "Lorem ipsum dolor sit amet consectetur",
             "body": "Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu "
                     "fugiat nulla pariatur. Excepteur sint occaecat cupidatat non proident."},
        ]},
        {"name": "Around the Industry", "stories": [
            {"headline": "Ut enim ad minim veniam quis nostrud",
             "body": "Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur.",
             "source": "Example Trade Publication"},
            {"headline": "Excepteur sint occaecat cupidatat",
             "body": "Sed ut perspiciatis unde omnis iste natus error sit voluptatem accusantium doloremque laudantium."},
        ]},
        {"name": "Standards and Committees", "stories": [
            {"headline": "Sed ut perspiciatis unde omnis iste",
             "body": "Nemo enim ipsam voluptatem quia voluptas sit aspernatur aut odit aut fugit.",
             "source": "Example Standards Body"},
        ]},
    ],
}


def main():
    (HERE / "issue-preview.html").write_text(build_email_html(ISSUE), encoding="utf-8")
    (HERE / "issue-preview.txt").write_text(build_email_text(ISSUE), encoding="utf-8")
    print("Wrote issue-preview.html and issue-preview.txt")


if __name__ == "__main__":
    main()
