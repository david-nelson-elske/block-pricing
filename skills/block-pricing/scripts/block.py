# /// script
# requires-python = ">=3.10"
# dependencies = ["shapely>=2.0", "pillow>=10"]
# ///
"""Find a Calgary block from one address, list its properties, measure their
street frontage, and draw an aerial map.

Usage:
  uv run block.py "800 MACLEOD TR SE" --out DIR
  uv run block.py --latlon 51.0570,-114.1363 --out DIR

Writes to DIR:
  block.json      the block, its properties and their frontage by street
  roster.md       a first roster of who is on the block
  map.png         aerial photo with parcel lines, numbers and frontage
  crops/N.png     one aerial crop for each property, for reading walks and steps
"""
import argparse, json, math, os, sys, urllib.parse, urllib.request, io, datetime
from collections import defaultdict
from shapely.geometry import shape, Point, Polygon, MultiPolygon, LineString, mapping
from shapely.ops import unary_union, polygonize, nearest_points
import warnings; warnings.filterwarnings('ignore', category=DeprecationWarning)
from shapely.ops import transform
from PIL import Image, ImageDraw, ImageFont

PARCELS = "https://data.calgary.ca/resource/4bsw-nn7w.json"   # Current Year Property Assessments (Parcel)
STREETS = "https://data.calgary.ca/resource/4dx8-rtm5.json"   # Street Centreline
TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
UA = {"User-Agent": "block-pricing/0.1"}
FT = 3.28084

# City sub_property_use codes seen on residential and commercial blocks. Unknown codes print as-is.
USE = {"R110": "House", "R120": "Semi-detached or rowhouse", "R201": "Condominium", "R210": "Condominium",
       "R401": "Apartment, rented", "R510": "Apartment", "R520": "Apartment", "R940": "Residential, other",
       "C101": "Commercial", "C102": "Commercial", "C201": "Commercial, retail", "C211": "Commercial, retail", "A006": "Vacant or utility"}


def get(url, params):
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(f"{url}?{q}", headers=UA), timeout=60) as r:
        return json.load(r)


def box_wkt(lat, lon, half_m):
    dlat = half_m / 111000; dlon = half_m / (111320 * math.cos(math.radians(lat)))
    a, b, c, d = lon - dlon, lat - dlat, lon + dlon, lat + dlat
    return f"POLYGON(({a} {b}, {c} {b}, {c} {d}, {a} {d}, {a} {b}))"


def find_seed(address):
    q = " ".join(address.upper().split()).replace("'", "''")
    rows = get(PARCELS, {"$where": f"upper(address) = '{q}' or upper(address) like '% {q}'", "$limit": 5,
                         "$select": "address,multipolygon"})
    rows = [r for r in rows if "multipolygon" in r]
    if not rows:
        sys.exit(f"No parcel found for '{address}'. Use the City's form, such as 800 MACLEOD TR SE.")
    g = shape(rows[0]["multipolygon"])
    p = g.representative_point()
    return p.y, p.x


class Proj:
    def __init__(self, lat0, lon0):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = 111320 * math.cos(math.radians(lat0)); self.ky = 110950
    def fwd(self, x, y, z=None): return ((x - self.lon0) * self.kx, (y - self.lat0) * self.ky)
    def inv(self, x, y, z=None): return (x / self.kx + self.lon0, y / self.ky + self.lat0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("address", nargs="?")
    ap.add_argument("--latlon")
    ap.add_argument("--out", required=True)
    ap.add_argument("--radius", type=float, default=450, help="search half-width in metres")
    ap.add_argument("--zoom", type=int, default=20)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, "crops"), exist_ok=True)
    if a.latlon:
        lat, lon = map(float, a.latlon.split(","))
    elif a.address:
        lat, lon = find_seed(a.address)
    else:
        sys.exit("Give an address or --latlon.")
    P = Proj(lat, lon)
    seed = Point(0, 0)

    # 1. The block: the polygon that the street centrelines, without lanes, draw around the seed.
    streets = get(STREETS, {"$where": f"intersects(line, '{box_wkt(lat, lon, a.radius)}')", "$limit": 2000,
                            "$select": "full_name,ctp_class,line"})
    named, lanes = [], []
    for s in streets:
        if "line" not in s: continue
        parts = [transform(P.fwd, part) for part in shape(s["line"]).geoms]
        if (s.get("ctp_class") or "").startswith("Lane") or not s.get("full_name"):
            lanes += parts
        else:
            named += [(s["full_name"], g) for g in parts]
    polys = list(polygonize(unary_union([g for _, g in named])))
    block = next((p for p in polys if p.contains(seed)), None)
    method = "street centrelines"
    if block is None:
        method = "parcel closing (the streets do not close a loop here)"

    # 2. Parcels on the block.
    rows = get(PARCELS, {"$where": f"intersects(multipolygon, '{box_wkt(lat, lon, 260 if block is None else max(80, math.sqrt(block.area)))}')",
                         "$limit": 5000,
                         "$select": "address,roll_number,assessment_class_description,sub_property_use,land_use_designation,"
                                    "year_of_construction,short_legal,land_size_sm,comm_name,multipolygon"})
    groups = defaultdict(list)
    for r in rows:
        if "multipolygon" not in r: continue
        groups[json.dumps(r["multipolygon"]["coordinates"])].append(r)
    parcels = []
    for k, rs in groups.items():
        g = transform(P.fwd, shape(rs[0]["multipolygon"]))
        parcels.append((g, rs))
    if block is None:
        near = [g for g, _ in parcels if g.distance(seed) < 200]
        closed = unary_union([g.buffer(5) for g in near]).buffer(-5)
        closed = closed if closed.geom_type == "Polygon" else next(p for p in closed.geoms if p.distance(seed) == 0)
        block = closed
    on = [(g, rs) for g, rs in parcels if block.contains(g.representative_point())]
    if not on:
        sys.exit("No parcels found on the block.")

    # 3. Frontage: parcel edges on the outline of the block, after closing lanes and gaps up to 12 m.
    outline = unary_union([g.buffer(6) for g, _ in on]).buffer(-6)
    # every edge of the closed shape, inner streets and cul-de-sacs included
    ring = outline.boundary
    props = []
    for g, rs in on:
        poly = g if g.geom_type == "Polygon" else max(g.geoms, key=lambda p: p.area)
        c = list(poly.exterior.coords)
        ccw = poly.exterior.is_ccw
        by = defaultdict(float); lane = 0.0
        for p0, p1 in zip(c, c[1:]):
            L = math.dist(p0, p1)
            if L < 0.05: continue
            mid = Point((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
            dx, dy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
            probe = Point(mid.x + (dy if ccw else -dy) * 3, mid.y + (-dx if ccw else dx) * 3)
            d_lane = min((g.distance(probe) for g in lanes), default=1e9)
            d_street, nm = min(((g.distance(probe), n) for n, g in named), default=(1e9, "street"))
            if mid.distance(ring) < 0.6 and not (d_lane < 4 and d_lane < d_street):
                by[nm] += L
            elif mid.distance(ring) < 0.6:
                lane += L
            else:
                # an edge that no neighbour shares faces a lane or an open gap
                if all(mid.distance(o) > 0.6 for o, _ in on if o is not g):
                    lane += L
        r0 = rs[0]
        units = sorted({r["address"] for r in rs})
        civic = units[0].split(" ", 1)[1] if len(rs) > 1 and units[0].split(" ")[0].isdigit() and len(units[0].split(" ")) > 4 else units[0]
        legal = r0.get("short_legal") or ""
        plan = legal.split(";")[0] if legal.count(";") == 1 else ""
        props.append(dict(
            address=civic, titles=len(rs), use=USE.get(r0.get("sub_property_use"), r0.get("sub_property_use")),
            use_code=r0.get("sub_property_use"), assessment_class=r0.get("assessment_class_description"),
            land_use=r0.get("land_use_designation"), year_built=(r0.get("year_of_construction") or "").split(".")[0],
            condo_plan=plan if r0.get("sub_property_use", "").startswith("R2") else "",
            legal=legal, community=r0.get("comm_name"), land_m2=round(float(r0.get("land_size_sm") or 0), 1),
            frontage_by_street={k: round(v, 1) for k, v in sorted(by.items(), key=lambda kv: -kv[1])},
            frontage_m=round(sum(by.values()), 1), lane_m=round(lane, 1),
            area_m2=round(poly.area, 1), centroid_m=[round(poly.centroid.x, 1), round(poly.centroid.y, 1)],
            ring_lonlat=[list(P.inv(x, y)) for x, y in c],
        ))
    props.sort(key=lambda p: (-p["centroid_m"][1], p["centroid_m"][0]))
    for i, p in enumerate(props, 1): p["n"] = i
    tot = sum(p["frontage_m"] for p in props)
    streets_by = defaultdict(float)
    for p in props:
        for k, v in p["frontage_by_street"].items(): streets_by[k] += v
    out = dict(seed=dict(lat=lat, lon=lon, query=a.address or a.latlon), method=method,
               read=datetime.date.today().isoformat(), sources=dict(parcels=PARCELS, streets=STREETS, imagery=TILES),
               block_area_m2=round(block.area, 1), frontage_m=round(tot, 1), frontage_ft=round(tot * FT),
               frontage_by_street={k: round(v, 1) for k, v in sorted(streets_by.items(), key=lambda kv: -kv[1])},
               properties=props)
    json.dump(out, open(os.path.join(a.out, "block.json"), "w"), indent=1)

    # 4. Aerial map.
    draw_map(props, ring, P, a.zoom, a.out)

    # 5. Roster.
    L = [f"# Who is on the block\n", f"First draft from City of Calgary open data, read {out['read']}. Owners and managers are not in the data.\n",
         "| # | Address | Use | Titles | Condo plan | Built | Frontage (m) | Streets |", "| ---: | --- | --- | ---: | --- | --- | ---: | --- |"]
    for p in props:
        L.append(f"| {p['n']} | {p['address']} | {p['use']} | {p['titles']} | {p['condo_plan']} | {p['year_built']} | {p['frontage_m']} | "
                 + ", ".join(f"{k} {v}" for k, v in p["frontage_by_street"].items()) + " |")
    L.append(f"\nBlock frontage: {out['frontage_m']} m ({out['frontage_ft']:,} ft). Found by {method}.")
    L.append("\nTitles counts every assessed title, so a condo's count includes parking stalls and storage units where those are titled.")
    open(os.path.join(a.out, "roster.md"), "w").write("\n".join(L) + "\n")
    print(json.dumps(dict(properties=len(props), frontage_m=out["frontage_m"], method=method,
                          files=["block.json", "roster.md", "map.png", "crops/"]), indent=1))


def tile_xy(lon, lat, z):
    n = 2 ** z
    return (lon + 180) / 360 * n, (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n


def draw_map(props, ring, P, z, out):
    xs, ys = [], []
    for p in props:
        for lo, la in p["ring_lonlat"]:
            x, y = tile_xy(lo, la, z); xs.append(x); ys.append(y)
    pad = 1
    X0, X1 = int(min(xs)) - pad, int(max(xs)) + pad
    Y0, Y1 = int(min(ys)) - pad, int(max(ys)) + pad
    im = Image.new("RGB", ((X1 - X0 + 1) * 256, (Y1 - Y0 + 1) * 256))
    cache = os.path.join(out, ".tiles"); os.makedirs(cache, exist_ok=True)
    for x in range(X0, X1 + 1):
        for y in range(Y0, Y1 + 1):
            f = os.path.join(cache, f"{z}_{x}_{y}.jpg")
            if not os.path.exists(f):
                with urllib.request.urlopen(urllib.request.Request(TILES.format(z=z, x=x, y=y), headers=UA), timeout=30) as r:
                    open(f, "wb").write(r.read())
            im.paste(Image.open(f), ((x - X0) * 256, (y - Y0) * 256))
    def px(lo, la):
        x, y = tile_xy(lo, la, z); return ((x - X0) * 256, (y - Y0) * 256)
    mpp = 156543.03392 * math.cos(math.radians(P.lat0)) / 2 ** z
    base = im.copy()
    dr = ImageDraw.Draw(im, "RGBA")
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
        small = ImageFont.truetype("DejaVuSans.ttf", 20)
    except OSError:
        font = small = ImageFont.load_default()
    # frontage in yellow
    for part in (ring.geoms if hasattr(ring, "geoms") else [ring]):
        dr.line([px(*P.inv(x, y)) for x, y in part.coords], fill=(255, 214, 0, 255), width=7)
    for p in props:
        pts = [px(lo, la) for lo, la in p["ring_lonlat"]]
        dr.polygon(pts, fill=(255, 255, 255, 40))
        dr.line(pts, fill=(230, 40, 40, 255), width=3)
    for p in props:
        cx, cy = px(*P.inv(*p["centroid_m"]))
        r = 26
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(20, 60, 40, 235), outline=(255, 255, 255, 255), width=3)
        t = str(p["n"]); w = dr.textlength(t, font=font)
        dr.text((cx - w / 2, cy - 20), t, font=font, fill=(255, 255, 255, 255))
    # crop to the block with a margin, add scale bar and credit
    bx = [px(lo, la)[0] for p in props for lo, la in p["ring_lonlat"]]
    by = [px(lo, la)[1] for p in props for lo, la in p["ring_lonlat"]]
    m = int(25 / mpp)
    box = (max(0, int(min(bx)) - m), max(0, int(min(by)) - m), min(im.size[0], int(max(bx)) + m), min(im.size[1], int(max(by)) + m))
    im = im.crop(box); dr = ImageDraw.Draw(im, "RGBA")
    bar = 20 / mpp; x0, y0 = 30, im.size[1] - 50
    dr.rectangle((x0 - 10, y0 - 34, x0 + bar + 12, y0 + 20), fill=(255, 255, 255, 210))
    dr.line((x0, y0, x0 + bar, y0), fill=(0, 0, 0, 255), width=6)
    dr.text((x0, y0 - 30), "20 m", font=small, fill=(0, 0, 0, 255))
    credit = "Imagery: Esri, Maxar, Earthstar Geographics. Parcels and streets: City of Calgary open data."
    w = dr.textlength(credit, font=small)
    dr.rectangle((im.size[0] - w - 20, im.size[1] - 34, im.size[0], im.size[1]), fill=(255, 255, 255, 200))
    dr.text((im.size[0] - w - 10, im.size[1] - 30), credit, font=small, fill=(0, 0, 0, 255))
    im.save(os.path.join(out, "map.png"))
    # one crop for each property, with a 15 m margin, from the clean photo plus its parcel line
    for p in props:
        pts = [px(lo, la) for lo, la in p["ring_lonlat"]]
        m = int(15 / mpp)
        b = (int(min(x for x, _ in pts)) - m, int(min(y for _, y in pts)) - m, int(max(x for x, _ in pts)) + m, int(max(y for _, y in pts)) + m)
        c = base.copy(); d = ImageDraw.Draw(c); d.line(pts, fill=(230, 40, 40), width=2)
        c = c.crop(b); d = ImageDraw.Draw(c)
        d.line((10, c.size[1] - 14, 10 + 5 / mpp, c.size[1] - 14), fill=(255, 255, 0), width=4)
        d.text((10, c.size[1] - 40), "5 m", font=small, fill=(255, 255, 0))
        c.save(os.path.join(out, "crops", f"{p['n']}.png"))
    meta = dict(m_per_px=mpp, zoom=z)
    json.dump(meta, open(os.path.join(out, "crops", "scale.json"), "w"))


if __name__ == "__main__":
    main()
