# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown>=3.5", "pillow>=10"]
# ///
"""Fill the Block Snow Service Agreement for one block.

Usage:
  uv run agreement.py RUN

Reads RUN/block.json, RUN/estimate.json (run price.py first), RUN/map.png and the
"agreement" section of RUN/config.json. Writes RUN/agreement.md, RUN/agreement.html
and RUN/agreement.pdf.
"""
import json, os, sys, re, base64, io, shutil, subprocess, datetime
import markdown
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.1.0"
DEFAULTS = dict(
    contractor="[Contractor legal name, operating as trade name]", block_name=None,
    season_start="November 1, [year]", season_end="April 30, [year]",
    offer_date="[date]", closing_date="[date]", withdraw_by="[date, before the season starts]",
    threshold=3, confirm_days=10, events=40, installments=6, first_invoice="November 1",
    payment_days=30, suspend_days=14, record_days=2, return_hours=12, cgl="$5,000,000",
    renewal_days=60, leave_days=60, trigger="any measurable snowfall",
    onsite_hours=12, finish_hours=24, storm_hours=8,
    extra_rates=[["Additional labour outside the shared scope", "[rate] per person-hour"],
                 ["Parkade ramp or driveway, per season", "Quoted per property"],
                 ["Snow haul-away", "Quoted before the work"]],
)


def money(x): return f"${x:,.0f}"


def dollars(x):
    # The same half-up rounding as price.py, so each price matches the paper and the calculator.
    from decimal import Decimal, ROUND_HALF_UP
    return int(Decimal(str(round(x, 6))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def money2(x): return f"${x:,.2f}"


def short(s):
    s = s.title()
    for a, b in [(" Nw", " NW"), (" Ne", " NE"), (" Sw", " SW"), (" Se", " SE"), (" Bv ", " Blvd "), (" Av ", " Ave ")]:
        s = s.replace(a, b)
    return s


def main():
    d = sys.argv[1]
    B = json.load(open(os.path.join(d, "block.json")))
    E = json.load(open(os.path.join(d, "estimate.json")))
    C = json.load(open(os.path.join(d, "config.json"))) if os.path.exists(os.path.join(d, "config.json")) else {}
    A = dict(DEFAULTS, **C.get("agreement", {}))
    names = C.get("paper", {}).get("names", {})
    streets = [short(s) for s in B["frontage_by_street"]]
    A["block_name"] = A["block_name"] or ("The block bounded by " + ", ".join(streets[:-1]) + " and " + streets[-1] if len(streets) > 1 else streets[0])
    A["block_name"] = A["block_name"][0].lower() + A["block_name"][1:] if A["block_name"].lower().startswith("the ") else A["block_name"]
    A["block_name_cap"] = A["block_name"][0].upper() + A["block_name"][1:]
    A["version"] = VERSION
    props = E["properties"]; tiers = E["tiers"]
    plans = {q["n"]: q.get("condo_plan", "") for q in B["properties"]}

    sched = []
    # A. The block
    img = ""
    if os.path.exists(os.path.join(d, "map.png")):
        im = Image.open(os.path.join(d, "map.png")).convert("RGB"); im.thumbnail((1500, 1500))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=80)
        img = f'<img class="map" src="data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}">'
    rows = "\n".join(f"| {p['n']} | {short(p['address'])} | {names.get(str(p['n']), '')} | {p['front']:.1f} |" for p in props)
    sched.append(f"""## Schedule A. The block

{A['block_name_cap']}, Calgary. The map shows each property by number. Yellow marks the public sidewalk frontage.

{img}

| # | Property | Name | Frontage (m) |
| ---: | --- | --- | ---: |
{rows}
""")
    # B. Scope and standard
    sched.append(f"""## Schedule B. Shared scope and service standard

**B1. Shared scope.** For each Participant:

- the public sidewalk along its frontage, across its full width
- the walks from the edge of the public sidewalk to each entrance and to the waste bins, including the part on City land
- steps and stair treads on those walks
- landings and entry pads at those entrances
- ice control on all of these surfaces

**B2. Outside the shared scope.** Parkade ramps, driveways, parking lots, courtyards, lanes, roof snow and snow haul-away. A Participant may order these under section 6.3.

**B3. Standard.**

| Item | Standard |
| --- | --- |
| Trigger | Service starts at {A['trigger']}. |
| On site | Within {A['onsite_hours']} hours of a snowfall ending. |
| Finished | All shared scope within {A['finish_hours']} hours of a snowfall ending. |
| Long storms | One pass every {A['storm_hours']} hours while snow continues. |
| Surface | Public sidewalk cleared to bare surface. Walks, steps and landings cleared to a safe walking surface. |
| Ice | Ice melt on all shared scope where ice is present or likely, including freeze-thaw days with no new snow. |
| Snow placement | On the Participant's own land, clear of doors, steps, hydrants, bins and drains. |
| Record | As section 7 sets out. |
""")
    # C. Measurements
    rows = "\n".join(f"| {p['n']} | {short(p['address'])} | {p['front']:.1f} | {p['walk']:g} | {p['treads']} | {p['land']:g} | {p['em']:.1f} | {p['mark']} |" for p in props)
    sched.append(f"""## Schedule C. Measurements and equivalent metres

EM = 1.0 × frontage (m) + 1.5 × walks (m) + 2.0 × stair treads + 0.7 × landings (m²).

Mark K is a tape measurement. Mark E is read off an aerial photo. Mark G is an estimate by building type. Before the Confirmation Notice, the Contractor measures each Participant by tape, with the Participant invited. The tape figures replace every E and G figure in this schedule.

| # | Property | Frontage (m) | Walks (m) | Treads | Landings (m²) | EM | Mark |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | :---: |
{rows}
""")
    # D. Rate card
    trow = "\n".join(f"| {t['label']} | {t['min_n']} | {money(t['A'])} | {money2(t['r'])} |" for t in tiers)
    xrow = "\n".join(f"| {a} | {b} |" for a, b in A["extra_rates"])
    head = "| # | Property | " + " | ".join(t["label"] for t in tiers) + " |\n| ---: | --- | " + " | ".join("---:" for _ in tiers) + " |"
    prow = "\n".join(f"| {p['n']} | {short(p['address'])} | " + " | ".join(money(dollars(t['A'] + t['r'] * p['em'])) for t in tiers) + " |" for p in props)
    sched.append(f"""## Schedule D. Rate card

**D1. Tiers.** Prices are for one season and do not include GST.

| Tier | Participants, at least | Availability charge per Participant | Rate per EM |
| --- | ---: | ---: | ---: |
{trow}

**D2. Season price for each property at each tier,** from the measurements in Schedule C.

{head}
{prow}

**D3. Services outside the shared scope.**

| Service | Rate |
| --- | --- |
{xrow}
""")
    # E. Participation forms
    forms = []
    for p in props:
        tp = " · ".join(f"{t['label']}: {money(dollars(t['A'] + t['r'] * p['em']))}" for t in tiers)
        forms.append(f"""<div class="form" markdown="1">

### Participation Form: {short(p['address'])}

Property #{p['n']} on Schedule A. Equivalent metres: {p['em']:.1f}.

Season price by tier, before GST: {tp}.

The Participant named below joins the Block Snow Service Agreement for {A['block_name']} with {A['contractor']}, on its terms. The Participant understands that it pays the tier that the group reaches on the closing date, and that its price can only go down after it signs.

| | |
| --- | --- |
| Participant (legal name of the owner or corporation) | |
| Condominium plan or title number | {('Condominium plan ' + plans.get(p['n'], '')) if plans.get(p['n']) else ''} |
| Contact for notices: name, email, phone | |
| Contact for invoices, if different | |
| Who signs, and their authority (see Schedule H) | |
| Signature | |
| Date | |

</div>""")
    sched.append("## Schedule E. Participation Forms\n\nOne form for each property on the block. A property joins by signing its form.\n\n" + "\n".join(forms))
    # F. Confirmation notice
    sched.append(f"""## Schedule F. Confirmation Notice

To each Participant in the Block Snow Service Agreement for {A['block_name']}.

1. The closing date was ____________. ______ properties joined.
2. The tier reached is ______________. The threshold of {A['threshold']} properties is met.
3. The agreement starts today, ____________, for every Participant listed below.

| Participant | Property | EM (by tape) | Season price before GST |
| --- | --- | ---: | ---: |
| | | | |

Signed for {A['contractor']}: ______________________ Date: ____________
""")
    # G. Withdrawal notice
    sched.append(f"""## Schedule G. Notice of withdrawal before the first season

To {A['contractor']}.

Under section 14, ______________________ (Participant) withdraws from the Block Snow Service Agreement for {A['block_name']}. The Participant's season price is more than it pays now for the same scope.

Signature: ______________________ Name and authority: ______________________ Date: ____________
""")
    # H. Signing guide
    sched.append(open(os.path.join(HERE, "..", "templates", "signing-guide.md")).read())

    body = open(os.path.join(HERE, "..", "templates", "agreement.md")).read()
    A["schedules"] = "\n\n".join(sched)
    for k, v in A.items():
        body = body.replace("{{" + k + "}}", str(v))
    left = re.findall(r"\{\{(\w+)\}\}", body)
    if left:
        sys.exit("Unfilled fields: " + ", ".join(sorted(set(left))))
    open(os.path.join(d, "agreement.md"), "w").write(body)
    html = markdown.markdown(body, extensions=["tables", "md_in_html"])
    css = """@page { size: Letter; margin: 0.75in 0.8in; }
body { font-family: 'Inter','Helvetica Neue',Arial,sans-serif; font-size: 10pt; line-height: 1.45; color:#1d2421 }
h1 { font-size: 20pt; color:#20412f; margin:0 0 8pt }
h2 { font-size: 12.5pt; color:#20412f; border-bottom:1.5px solid #a9c3b0; padding-bottom:2pt; margin:16pt 0 6pt; page-break-after:avoid }
h3 { font-size: 11pt; color:#20412f; margin:10pt 0 4pt }
blockquote { background:#fbf6e6; border-left:3px solid #d1b45a; margin:8pt 0; padding:4pt 10pt; font-size:9.3pt }
table { border-collapse: collapse; width:100%; margin:6pt 0 8pt; font-size:9pt; page-break-inside:avoid }
th { text-align:left; background:#e5eee7; padding:4pt 5pt } td { padding:4pt 5pt; border-bottom:1px solid #dfe6e1; vertical-align:top }
.form + .form { page-break-before: always } .form td:first-child { width:45%; color:#455 } .form td { height:20pt }
img.map { display:block; max-width:100%; max-height:4.6in; margin:6pt auto }
p { margin: 4pt 0 }"""
    title = f"Block Snow Service Agreement, {A['block_name']}"
    html = html.replace("<h2>Schedule", '<h2 class="sched">Schedule')
    css += "\nh2.sched { page-break-before: always }"
    doc = f"<!doctype html><html><head><meta charset=utf-8><title>{title}</title><style>{css}</style></head><body>{html}</body></html>"
    hp = os.path.join(d, "agreement.html"); open(hp, "w").write(doc)
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if chrome:
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={os.path.join(d, 'agreement.pdf')}", hp],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    print(json.dumps(dict(files=["agreement.md", "agreement.html", "agreement.pdf"], properties=len(props)), indent=1))


if __name__ == "__main__":
    main()
