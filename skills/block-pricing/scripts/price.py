# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1", "pillow>=10"]
# ///
"""Price a block from block.json, measurements.json and config.json.

Usage:
  uv run price.py DIR

Reads from DIR:
  block.json         from block.py
  measurements.json  walks, steps and landings for each property (optional; defaults by use)
  config.json        calibration, tiers and the paper's own text (optional; defaults below)

Writes to DIR:
  estimate.json      every figure the paper prints
  calculator.xlsx    the live calculator (formulas, yellow inputs)
  paper.html, paper.pdf
"""
import json, os, sys, shutil, subprocess, html, datetime, base64
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
FT = 3.28084

WEIGHTS = dict(front=1.0, walk=1.5, tread=2.0, land=0.7)
# Guesses for walks, steps and landings when nobody has measured. Mark them G.
# Multi-unit buildings scale with their title count. SKILL.md prints the same table.
MULTI = [(6, dict(walk_m=10, treads=6, landing_m2=3)), (30, dict(walk_m=20, treads=12, landing_m2=4)), (10**9, dict(walk_m=25, treads=16, landing_m2=6))]
HOUSE = dict(walk_m=8, treads=4, landing_m2=2)
COMMERCIAL = dict(walk_m=5, treads=2, landing_m2=3)


def default_for(p):
    use = p.get("use") or ""; code = p.get("use_code") or ""
    if use in ("House", "Semi-detached or rowhouse"):
        return HOUSE
    if code.startswith("C") or (p.get("assessment_class") or "").startswith("Non"):
        return COMMERCIAL
    return next(d for n, d in MULTI if p.get("titles", 1) <= n)
DEFAULT_CONFIG = {
    "calibration": {"list_price": None, "reference": None, "availability_share": 0.35,
                    "availability": None, "rate": None},
    "tiers": [
        {"label": "On its own", "min_n": 1, "availability_factor": 1.00, "rate_factor": 1.00},
        {"label": "2 to 3 neighbours", "min_n": 2, "availability_factor": 0.60, "rate_factor": 0.97},
        {"label": "4 to 5 neighbours", "min_n": 4, "availability_factor": 0.35, "rate_factor": 0.93},
        {"label": "6 or more", "min_n": 6, "availability_factor": 0.20, "rate_factor": 0.90},
    ],
    "events": 40, "gst": 0.05, "frontage_scale": "auto",
    "paper": {},
}


def deep(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = deep(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return out


def money(x, cents=False): return f"${x:,.2f}" if cents else f"${x:,.0f}"


def dollars(x):
    # Round half up to whole dollars, as a spreadsheet's ROUND does, so the paper,
    # the calculator and the agreement print the same price and every total adds up.
    from decimal import Decimal, ROUND_HALF_UP
    return int(Decimal(str(round(x, 6))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
def esc(s): return html.escape(str(s))


def main():
    d = sys.argv[1]
    B = json.load(open(os.path.join(d, "block.json")))
    M = json.load(open(os.path.join(d, "measurements.json"))) if os.path.exists(os.path.join(d, "measurements.json")) else {}
    C = deep(DEFAULT_CONFIG, json.load(open(os.path.join(d, "config.json")))) if os.path.exists(os.path.join(d, "config.json")) else DEFAULT_CONFIG
    names = C["paper"].get("names", {})

    # One basis for frontage. If the reference property has a tape frontage, scale every
    # City frontage by the same ratio, unless config sets frontage_scale to a number.
    ref_n = str(C["calibration"].get("reference") or "")
    k = C.get("frontage_scale", "auto")
    if k == "auto":
        rm = M.get(ref_n, {}); rb = next((p for p in B["properties"] if str(p["n"]) == ref_n), None)
        k = round(rm["frontage_m"] / rb["frontage_m"], 3) if rb and rm.get("frontage_m") and rb["frontage_m"] else 1.0
    k = float(k)
    props = []
    for p in B["properties"]:
        m = M.get(str(p["n"]), {})
        dflt = default_for(p)
        own = "frontage_m" in m
        q = dict(n=p["n"], address=p["address"], who=names.get(str(p["n"]), f"{p['use']}" + (f", condo plan {p['condo_plan']}" if p["condo_plan"] else "")),
                 condo_plan=p.get("condo_plan", ""), city_front=p["frontage_m"],
                 front=round(m["frontage_m"] if own else p["frontage_m"] * k, 1),
                 front_basis=m.get("frontage_basis", "Tape") if own else ("City parcel line" + (f" × {k:.3f}" if k != 1 else "")),
                 by_street=p["frontage_by_street"],
                 walk=m.get("walk_m", dflt["walk_m"]), treads=m.get("treads", dflt["treads"]), land=m.get("landing_m2", dflt["landing_m2"]),
                 basis=m.get("basis", "Walks, steps and landings guessed by building type"), mark=m.get("mark", "G"),
                 signed=m.get("signed", True))
        q["em"] = round(WEIGHTS["front"] * q["front"] + WEIGHTS["walk"] * q["walk"] + WEIGHTS["tread"] * q["treads"] + WEIGHTS["land"] * q["land"], 1)
        props.append(q)

    cal = C["calibration"]
    if cal.get("list_price") and cal.get("reference"):
        ref = next(p for p in props if str(p["n"]) == str(cal["reference"]))
        A1 = round(cal["availability_share"] * cal["list_price"], -1)
        r1 = round((cal["list_price"] - A1) / ref["em"], 2)
    else:
        if cal.get("availability") is None or cal.get("rate") is None:
            sys.exit("Set calibration in config.json: list_price and reference, or availability and rate.")
        ref = None; A1 = cal["availability"]; r1 = cal["rate"]
    tiers = [dict(label=t["label"], min_n=t["min_n"], A=round(A1 * t["availability_factor"], -1), r=round(r1 * t["rate_factor"], 2)) for t in C["tiers"]]
    price = lambda p, t: dollars(t["A"] + t["r"] * p["em"])
    alone = sum(price(p, tiers[0]) for p in props)
    top = tiers[-1]; block = sum(price(p, top) for p in props)
    est = dict(read=B["read"], frontage_scale=k, frontage_m=round(sum(p["front"] for p in props), 1), em=round(sum(p["em"] for p in props), 1),
               guessed_em=round(sum(p["em"] - p["front"] for p in props if p["mark"] == "G"), 1),
               tiers=tiers, alone=round(alone), block_top=round(block), saving=round(1 - block / alone, 3),
               per_event_top=round(block / C["events"]), block_by_tier=[round(sum(price(p, t) for p in props)) for t in tiers], properties=[dict(p, alone=round(price(p, tiers[0]), 2), top=round(price(p, top), 2)) for p in props],
               reference=ref and dict(n=ref["n"], em=round(ref["em"], 1), list_price=cal["list_price"], tiers=[round(price(ref, t), 2) for t in tiers]))
    json.dump(est, open(os.path.join(d, "estimate.json"), "w"), indent=1)
    xlsx(os.path.join(d, "calculator.xlsx"), B, props, tiers, C, ref, cal)
    paper(d, B, props, tiers, C, est, ref, cal)
    print(json.dumps(dict(frontage_m=est["frontage_m"], em=est["em"], alone=est["alone"], block_top=est["block_top"], saving=est["saving"],
                          files=["estimate.json", "calculator.xlsx", "paper.html", "paper.pdf"]), indent=1))


def xlsx(out, B, props, tiers, C, ref, cal):
    wb = Workbook(); H = Font(bold=True, size=14); Bo = Font(bold=True)
    inp = PatternFill("solid", fgColor="FFF4CC"); hdr = PatternFill("solid", fgColor="DDE8DD")
    mfmt = '$#,##0;[Red]-$#,##0'; m2 = '$#,##0.00'
    ws = wb.active; ws.title = "How to use"
    lines = ["Block snow pricing calculator", "", "A working draft. Every rate in it is a proposal for the contractor to correct.", "",
             "1. On the Rates sheet, set the weights and the tier table. Yellow cells are inputs.",
             "2. On the Block sheet, list each property on one loop. Enter its measurements and mark Signed Y or N.",
             "3. The sheet counts the signed properties, picks the tier, and prices each property at that tier.",
             "4. Every signed property pays the tier that the whole group reaches.", "",
             "Equivalent metres (EM) turn every surface into one measure:",
             "EM = frontage weight x public sidewalk m + walkway weight x walkway m + tread weight x steps + landing weight x landing m2",
             "Measure walks from the edge of the public sidewalk to the door, including any part on City land.", "",
             "Season price for one property = availability charge for the tier + EM x rate per EM for the tier. GST is extra.", ""]
    if ref and C["paper"].get("audience", "contractor") == "contractor":
        lines += [f"The rates are calibrated to one quote: {money(cal['list_price'])} for one winter at {ref['address']} on its own.",
                  f"The calibration assumes {cal['availability_share']:.0%} of a single-property price is the cost of coming to the site at all. Replace it with the contractor's own figure."]
    lines += ["", "To use it for another block, copy the Block sheet, clear the rows and enter the new properties."]
    for i, l in enumerate(lines, 1): ws.cell(i, 1, l)
    ws["A1"].font = H; ws.column_dimensions["A"].width = 130
    r = wb.create_sheet("Rates"); r["A1"] = "Rates and tiers"; r["A1"].font = H
    r["A3"] = "Weights (equivalent metres per unit)"; r["A3"].font = Bo
    for i, (a, b, c) in enumerate([("Public sidewalk frontage", "per metre", WEIGHTS["front"]), ("Walkway, sidewalk to entrances and bins", "per metre", WEIGHTS["walk"]),
                                   ("Steps", "per tread", WEIGHTS["tread"]), ("Landings and entry pads", "per square metre", WEIGHTS["land"])], 4):
        r.cell(i, 1, a); r.cell(i, 2, b); r.cell(i, 3, c).fill = inp
    r["A10"] = "Neighbour tiers"; r["A10"].font = Bo
    for j, h in enumerate(["Tier", "Signed properties, at least", "Availability charge per property, per season", "Rate per EM, per season"], 1):
        c = r.cell(11, j, h); c.font = Bo; c.fill = hdr; c.alignment = Alignment(wrap_text=True)
    for i, t in enumerate(tiers, 12):
        r.cell(i, 1, t["label"])
        for j, v, f in [(2, t["min_n"], None), (3, t["A"], mfmt), (4, t["r"], m2)]:
            c = r.cell(i, j, v); c.fill = inp
            if f: c.number_format = f
    last_tier = 11 + len(tiers)
    r["A18"] = "GST"; r["C18"] = C["gst"]; r["C18"].fill = inp; r["C18"].number_format = "0%"
    r["A19"] = "Service events in the season price"; r["C19"] = C["events"]; r["C19"].fill = inp
    for col, w in zip("ABCD", [44, 22, 26, 18]): r.column_dimensions[col].width = w
    r.row_dimensions[11].height = 45
    b = wb.create_sheet("Block"); b["A1"] = "Block: " + ", ".join(B["frontage_by_street"].keys()); b["A1"].font = H
    b["A2"] = "Frontage from City parcel lines. Walks, steps and landings as marked in the Basis column."
    heads = ["#", "Property", "Who", "Signed (Y/N)", "Public sidewalk frontage (m)", "Walkways (m)", "Steps (treads)", "Landings (m2)", "EM",
             "Price on its own", "Price at the block tier", "Saving", "Basis"]
    for j, h in enumerate(heads, 1):
        c = b.cell(4, j, h); c.font = Bo; c.fill = hdr; c.alignment = Alignment(wrap_text=True, vertical="top")
    b.row_dimensions[4].height = 45
    dv = DataValidation(type="list", formula1='"Y,N"', allow_blank=True); b.add_data_validation(dv)
    first = 5; end = first + len(props) + 4
    for k, i in enumerate(range(first, end + 1)):
        p = props[k] if k < len(props) else None
        if p:
            b.cell(i, 1, p["n"]); b.cell(i, 2, p["address"]); b.cell(i, 3, p["who"])
            b.cell(i, 13, f"{p['front_basis']}. {p['basis']} ({p['mark']})")
        s = b.cell(i, 4, ("Y" if p["signed"] else "N") if p else None); s.fill = inp; dv.add(s)
        for j, v in zip(range(5, 9), [p["front"], p["walk"], p["treads"], p["land"]] if p else [None] * 4):
            c = b.cell(i, j, v); c.fill = inp
        b.cell(i, 9, f'=IF(E{i}="","",ROUND(Rates!$C$4*E{i}+Rates!$C$5*F{i}+Rates!$C$6*G{i}+Rates!$C$7*H{i},1))').number_format = "0.0"
        b.cell(i, 10, f'=IF(E{i}="","",ROUND(Rates!$C$12+Rates!$D$12*I{i},0))').number_format = mfmt
        b.cell(i, 11, f'=IF(D{i}="Y",ROUND($P$5+$Q$5*I{i},0),"")').number_format = mfmt
        b.cell(i, 12, f'=IF(D{i}="Y",1-K{i}/J{i},"")').number_format = "0%"
    row = end + 2
    b.cell(row, 1, "Summary").font = Bo
    tbl = f"Rates!$B$12:$D${last_tier}"
    items = [("Signed properties", f'=COUNTIF(D{first}:D{end},"Y")', None),
             ("Tier reached", f'=IF(D{row+1}=0,"none",INDEX(Rates!$A$12:$A${last_tier},MATCH(D{row+1},Rates!$B$12:$B${last_tier},1)))', None),
             ("Block season total, excl. GST", f"=SUM(K{first}:K{end})", mfmt),
             ("Same properties each on their own", f'=SUMIF(D{first}:D{end},"Y",J{first}:J{end})', mfmt),
             ("Saving to the group", f'=IF(D{row+4}=0,"",1-D{row+3}/D{row+4})', "0%"),
             ("Contractor revenue per service event", f"=D{row+3}/Rates!$C$19", mfmt),
             ("Public sidewalk frontage, signed (m)", f'=SUMIF(D{first}:D{end},"Y",E{first}:E{end})', "0")]
    for k, (lab, f, nf) in enumerate(items, 1):
        b.cell(row + k, 2, lab); c = b.cell(row + k, 4, f)
        if nf: c.number_format = nf
    b["P4"] = "Tier availability charge"; b["Q4"] = "Tier rate per EM"; b["P4"].font = b["Q4"].font = Bo
    b["P5"] = f"=IF(D{row+1}=0,0,VLOOKUP(D{row+1},{tbl},2,TRUE))"; b["P5"].number_format = mfmt
    b["Q5"] = f"=IF(D{row+1}=0,0,VLOOKUP(D{row+1},{tbl},3,TRUE))"; b["Q5"].number_format = m2
    for col, w in zip("ABCDEFGHIJKLMPQ", [4, 22, 30, 9, 13, 11, 10, 10, 8, 12, 13, 9, 80, 14, 12]):
        b.column_dimensions[col].width = w
    b.freeze_panes = "D5"
    wb.save(out)


def paper(d, B, props, tiers, C, est, ref, cal):
    P = C["paper"]; T = tiers
    owners = P.get("audience", "contractor") != "contractor"
    k = est["frontage_scale"]
    with open(os.path.join(HERE, "..", "templates", "terms.json")) as f: terms = json.load(f)
    terms = P.get("terms", terms)
    ov = P.get("terms_overrides", {})
    terms = [[a, ov.get(a, b)] for a, b in terms]
    img = None
    if os.path.exists(os.path.join(d, "map.png")):
        from PIL import Image
        import io
        im = Image.open(os.path.join(d, "map.png")).convert("RGB"); im.thumbnail((1600, 1600))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=82); img = base64.b64encode(buf.getvalue()).decode()
    streets = list(B["frontage_by_street"].keys())
    def short(s): return s.title().replace(" Nw", " NW").replace(" Ne", " NE").replace(" Sw", " SW").replace(" Se", " SE").replace(" Bv ", " Blvd ").replace(" Av ", " Ave ")
    rows_meas = "".join(
        f"<tr><td class=n>{p['n']}</td><td class=a>{esc(short(p['address']))}</td><td>{esc(p['who'])}</td>" + "".join(f"<td class=n>{p['by_street'].get(s, 0) or ''}</td>" for s in streets)
        + f"<td class=n><b>{sum(p['by_street'].values()):.1f}</b></td></tr>" for p in props)
    tot_city = sum(sum(p["by_street"].values()) for p in props)
    rows_meas += "<tr class=t><td></td><td>Block</td><td></td>" + "".join(f"<td class=n>{B['frontage_by_street'][s]:.1f}</td>" for s in streets) + f"<td class=n>{tot_city:.1f}</td></tr>"
    rows_terms = "".join(f"<tr><td class=k>{esc(a)}</td><td>{esc(b)}</td></tr>" for a, b in terms)
    show_ref = ref and not owners
    rows_tier = "".join(f"<tr><td>{esc(t['label'])}</td><td class=n>{money(t['A'])}</td><td class=n>{money(t['r'], True)}</td>"
                        + (f"<td class=n>{money(est['reference']['tiers'][i])}</td><td class=n>{(1 - est['reference']['tiers'][i] / est['reference']['tiers'][0]) * 100:.0f}%</td>" if show_ref else "")
                        + f"<td class=n>{money(est['block_by_tier'][i])}</td></tr>" for i, t in enumerate(T))
    own_tape = [p for p in props if not p["front_basis"].startswith("City")]
    scale_note = ""
    if own_tape or k != 1:
        bits = [f"#{p['n']} was measured by tape at {p['front']:.1f} m, where its parcel line reads {p['city_front']:.1f} m." for p in own_tape]
        if k != 1:
            bits.append(f"To keep every property on the same basis, the prices use each other property's parcel-line frontage × {k:.3f}, the tape's ratio at #{ref['n'] if ref else ''}.")
        scale_note = "<p class=note>" + " ".join(bits) + "</p>"
    rows_blk = "".join(f"<tr><td class=n>{p['n']}</td><td class=a>{esc(short(p['address']))}</td><td class=n>{p['front']:.1f}</td><td class=n>{p['walk']:g}</td><td class=n>{p['treads']}</td><td class=n>{p['land']:g}</td><td class=n>{p['em']:.0f}</td><td class=c>{p['mark']}</td><td class=n>{money(p['alone'])}</td><td class=n>{money(p['top'])}</td></tr>" for p in est["properties"])
    rows_blk += f"<tr class=t><td></td><td>Block</td><td class=n>{est['frontage_m']:.1f}</td><td></td><td></td><td></td><td class=n>{est['em']:.0f}</td><td></td><td class=n>{money(est['alone'])}</td><td class=n>{money(est['block_top'])}</td></tr>"
    paras = lambda xs: "".join(f"<p>{x}</p>" for x in xs)
    calib = (f"<p>The rates start from one quote. {esc(P.get('calibration_source', 'The contractor quoted'))} {money(cal['list_price'])} for one winter at {esc(short(ref['address']))} on its own, "
             f"which measures {ref['em']:.1f} EM. I assumed that {cal['availability_share']:.0%} of a single-property price is the cost of coming to the site. "
             f"That gives an availability charge of {money(T[0]['A'])} and {money(T[0]['r'], True)} per EM on its own. Replace both with your own figures.</p>") if ref else ""
    ref_front = (ref["front"] / ref["em"] * 100) if ref else None
    q = P.get("questions", ["What share of a single-property price is the cost of coming to the site?",
                            "Do the tier steps match your costs? Would you rather tier by frontage signed than by number of properties?",
                            "What is the smallest group that makes the block worth running as one route?",
                            "Is 40 events the right allowance for a block, or would you rather price the block per event?"])
    doc = f"""<!doctype html><html><head><meta charset=utf-8><title>{esc(P.get('title', 'Pricing the block'))}</title><style>
@page {{ size: Letter; margin: 0.7in 0.75in; }}
body {{ font-family: 'Inter','Helvetica Neue',Arial,sans-serif; font-size: 10.2pt; line-height: 1.45; color:#1d2421; }}
h1 {{ font-size: 22pt; margin:0 0 3pt; color:#20412f; letter-spacing:-0.2pt }}
.sub {{ color:#566; margin:0 0 14pt; font-size:9.8pt }}
h2 {{ font-size: 13pt; color:#20412f; border-bottom:1.5px solid #a9c3b0; padding-bottom:2pt; margin:16pt 0 6pt; page-break-after:avoid }}
table {{ border-collapse: collapse; width:100%; margin:6pt 0 8pt; font-size:9.2pt; page-break-inside:avoid }} table.brk {{ page-break-inside:auto }} tr {{ page-break-inside:avoid }}
th {{ text-align:left; background:#e5eee7; padding:4pt 5pt; font-weight:600; vertical-align:bottom }}
td {{ padding:3.3pt 5pt; border-bottom:1px solid #dfe6e1; vertical-align:top }}
td.n, th.n {{ text-align:right; white-space:nowrap }} td.a {{ white-space:nowrap }} td.c, th.c {{ text-align:center }}
tr.t td {{ font-weight:600; border-top:1.5px solid #8aa; }}
td.k {{ font-weight:600; width:23%; }}
.note {{ font-size:8.6pt; color:#566 }}
.box {{ background:#f3f7f4; border-left:3px solid #6f9c7d; padding:6pt 9pt; margin:8pt 0; page-break-inside:avoid }}
ol li {{ margin-bottom:3pt }}
figure {{ margin:8pt 0 4pt; page-break-inside:avoid }} figure img {{ display:block; max-width:100%; max-height:{P.get('map_height', '4.1in')}; margin:0 auto; border-radius:3px }} figcaption {{ text-align:center }} figcaption {{ font-size:8.6pt; color:#566; margin-top:3pt }}
.formula {{ font-family: 'JetBrains Mono','DejaVu Sans Mono',monospace; font-size:9.3pt; background:#f3f7f4; padding:5pt 8pt; margin:6pt 0 }}
</style></head><body>
<h1>{esc(P.get('title', 'Pricing the block'))}</h1>
<p class=sub>{P.get('subtitle', 'A working draft. It commits no building and no contractor.')}</p>
{paras(P.get('intro', []))}
<h2>1. The block, measured</h2>
<p>{P.get('measure_lead', "Frontage is the length of each property's parcel line along a public street, from the City of Calgary's parcel and street data. Lanes are left out.")}</p>
{f'<figure><img src="data:image/jpeg;base64,{img}"><figcaption>The block. Yellow marks the street frontage. Numbers match the tables.</figcaption></figure>' if img else ''}
<table class=brk><thead><tr><th class=n>#</th><th>Property</th><th>Who</th>{''.join(f'<th class=n>{esc(short(s))} (m)</th>' for s in streets)}<th class=n>Frontage (m)</th></tr></thead>{rows_meas}</table>
<p>These are the City's parcel lines. That is about {tot_city:,.0f} m of street frontage, or {tot_city * FT:,.0f} ft. At 5 ft wide it comes to about {tot_city * FT * 5:,.0f} sq ft of public sidewalk.</p>
{scale_note}
{paras(P.get('measure_notes', []))}
<h2>2. What each property signs</h2>
<table class=brk>{rows_terms}</table>
<h2>3. How the price works</h2>
<p>A contractor's cost on a block has two parts. One is getting a crew and its equipment to a site at all. The other is the work once it is there. A building on its own pays both in full. Neighbours on one loop share the first, so the price should fall as more of them sign.</p>
<p>The rate card has two numbers for each tier, an availability charge per property and a rate per equivalent metre. Equivalent metres turn every surface into one measure.</p>
<div class=formula>EM = sidewalk m &times; {WEIGHTS['front']} + walkway m &times; {WEIGHTS['walk']} + steps &times; {WEIGHTS['tread']} + landing m&sup2; &times; {WEIGHTS['land']}<br>Season price = availability charge + EM &times; rate per EM</div>
{'' if owners else calib}
<table><tr><th>Tier</th><th class=n>Availability charge</th><th class=n>Rate per EM</th>{'<th class=n>' + esc(short(ref['address'])) + '</th><th class=n>Saving</th>' if show_ref else ''}<th class=n>Whole block at this tier</th></tr>{rows_tier}</table>
<p>Every signed property pays the tier the group reaches. That is what makes the neighbour discount work, because the first building to sign has a reason to bring in the next one.</p>
<p>Here is the whole block, each property on its own and at the top tier. Frontage here is the length used for prices. The mark column says how each row's walks, steps and landings were found. K is measured by tape, E is read off the aerial photos, and G is a guess by building type.{f" At {esc(short(ref['address']))} the frontage is only {ref_front:.0f}% of the equivalent metres, so these rows matter." if show_ref else ''}</p>
<table class=brk><thead><tr><th class=n>#</th><th>Property</th><th class=n>Frontage (m)</th><th class=n>Walks (m)</th><th class=n>Steps</th><th class=n>Landings (m&sup2;)</th><th class=n>EM</th><th class=c>Mark</th><th class=n>On its own</th><th class=n>{esc(T[-1]['label'])}</th></tr></thead>{rows_blk}</table>
<p class=note>Prices are for one winter, before GST.</p>
<p>At the top tier the block would pay {money(est['block_top'])} a winter instead of {money(est['alone'])}, about {est['saving'] * 100:.0f}% less. Over {C['events']} events that is about {money(est['per_event_top'])} an event for the whole block.{' ' + P['per_event_note'] if P.get('per_event_note') else ''}</p>
{paras(P.get('price_notes', []))}
<h2>4. A template for any block</h2>
<ol>
<li><b>Pick a loop.</b> One crew in one pass, with properties that share the same sidewalks. A block, a short street or a cul-de-sac.</li>
<li><b>Measure from the City's parcel data and an aerial photo.</b> Count the walks from the sidewalk to each door as well as the frontage, and check one property with a tape to see how far off the desk figures run.</li>
<li><b>Fill in the calculator.</b> List each property with its frontage, walks, steps and landings. It prices each one on its own and at every tier.</li>
<li><b>Send the tier table to every property on the loop at once,</b> with the closing date and each property's price at each tier.</li>
<li><b>Set a threshold</b> that makes the route worth running. Below it nothing starts and nobody pays.</li>
<li><b>Ask the first signers to bring in their neighbours.</b> Everyone's price drops as the group grows.</li>
<li><b>Measure each signed property by tape,</b> sign, and start.</li>
</ol>
<p>Two variations are worth testing. Tiers could be set by the share of the loop's frontage signed rather than by the number of properties, which favours the corner lots that carry the most sidewalk. A small credit to the property that brings in a neighbour would reward the recruiting directly.</p>
{paras(P.get('template_notes', []))}
<p>The spreadsheet, <i>{esc(P.get('calculator_name', 'calculator.xlsx'))}</i>, holds this block and five empty rows. Copy the Block sheet for a new loop. Yellow cells are inputs.</p>
<h2>5. Questions for you</h2>
<ol>{''.join(f'<li>{x}</li>' for x in q)}</ol>
<p class=note>Sources. Parcels from the City of Calgary's Current Year Property Assessments (Parcel) dataset and streets from its Street Centreline dataset, read on {datetime.date.fromisoformat(B['read']).strftime('%B %-d, %Y')}. Aerial photos from Esri World Imagery (Esri, Maxar, Earthstar Geographics). {P.get('sources_extra', '')}</p>
</body></html>"""
    hp = os.path.join(d, "paper.html"); open(hp, "w").write(doc)
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if chrome:
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={os.path.join(d, 'paper.pdf')}", hp],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
