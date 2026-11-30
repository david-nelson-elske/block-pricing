---
name: block-pricing
description: Estimate and price shared snow clearing for one Calgary block from one address. The skill finds the parcels on the block, measures their street frontage, draws an aerial map, lists who is on the block, and prices each property on its own and with a neighbour discount. It writes a paper (PDF), a live calculator (xlsx) and a draft service agreement with a signing form for each property. Use it when someone asks to price a block, a street or a group of neighbours for snow or grounds work, asks "who is on this block", or wants a group-buy offer for a contractor.
---

# Block pricing

Version 0.2.0, 2026-11-30. Calgary only. The data comes from City of Calgary open data and Esri World Imagery.

## Terms

| Term | Meaning in this skill |
| --- | --- |
| block | The land that public streets enclose. Lanes do not divide a block |
| property | One parcel on the block. A condominium is one property, with many titles |
| frontage | The length of a parcel line along a public street, in metres |
| walk | A paved path from the edge of the public sidewalk to a door or to the bins |
| step | One stair tread |
| landing | A flat pad at a door or at the top of steps, in square metres |
| EM | Equivalent metres. EM = 1.0 × frontage + 1.5 × walk + 2.0 × steps + 0.7 × landing |
| tier | One row of the price table. The number of signed properties selects the tier |
| quote | One price from a contractor for one property on its own |
| run folder | The folder that holds the files for one block |
| mark | K for a tape measurement or a source figure. E for a figure read from a photo. G for a guess |

## What you need

- An address on the block, in the City's form. Example: `800 MACLEOD TR SE`. The City writes BV, AV, ST, DR, CR, PL.
- Optional: one quote for one property on the block, with that property's measurements. The rates use the quote for calibration.
- `uv` and an internet connection.
- Google Chrome or Chromium for the PDF. Without one, the skill writes HTML only.

## Procedure

1. Make a new run folder.
2. Run the block script:

   ```sh
   uv run ~/.claude/skills/block-pricing/scripts/block.py "800 MACLEOD TR SE" --out RUN
   ```

3. Read the result. It gives the number of properties, the frontage and the method.
4. If the method is "parcel closing", tell the user that the streets do not enclose the block. Check the map with extra care.
5. Open `RUN/map.png`. Make sure that the red lines are the parcels that the user means.
6. Make sure that the yellow line follows the street sides of the block.
7. Open `RUN/roster.md`. This file is the first draft of who is on the block.
8. For each property, open `RUN/crops/N.png`. N is the number on the map.
9. Read the walks, the steps and the landings from each crop. Use the 5 m bar or `RUN/crops/scale.json` for the scale.
10. Measure each walk from the edge of the public sidewalk to the door. Include the part on City land.
11. If trees or shadows hide the ground, do not estimate. Keep the default values and mark the row G.
12. Write `RUN/measurements.json`. The format is below.
13. Write `RUN/config.json`. The format is below.
14. Run the price script:

    ```sh
    uv run ~/.claude/skills/block-pricing/scripts/price.py RUN
    ```

15. Render each page of `RUN/paper.pdf` as an image. Look at each page. Fix bad page breaks and overflow.
16. Compare each figure in the paper with `RUN/estimate.json`.
17. Recalculate the calculator in LibreOffice. Compare its totals with `RUN/estimate.json`:

    ```sh
    soffice --headless --convert-to csv:"Text - txt - csv (StarCalc)":44,34,76,1,,0,false,true,false,false,false,-1 --outdir RUN/check RUN/calculator.xlsx
    ```

18. If the user wants the agreement, add an `agreement` section to `RUN/config.json`. Then run the agreement script:

    ```sh
    uv run ~/.claude/skills/block-pricing/scripts/agreement.py RUN
    ```

19. Render the first page, one Participation Form and Schedule D of `RUN/agreement.pdf`. Look at each page.
20. Tell the user that the agreement is a template. A lawyer must review it before anyone signs.
21. Give the number of properties, the frontage, the price at each tier and the rows marked G.

## Warnings

WARNING: Do not calibrate with a quote for one type of building and then price a different type. The availability charge is per property. A condominium quote makes each house on a street of houses too expensive. Get a quote for one house, or set `availability` and `rate` by hand.

WARNING: The data has no owner names. Do not look up owners. Do not add a person's name to the roster unless the user gives it.

- Frontage follows the parcel line, not the sidewalk. On the first test block, a tape read 8% more than the parcel line.
- The public sidewalk often sits 1 to 5 m off the parcel line. Count that gap in the walk, not in the frontage.
- Keep the imagery credit on the map and in the paper.
- The rates and the tiers are proposals. Tell the user that the contractor must replace them with real costs.
- If the user is a buyer and the paper goes to one contractor, say so in the paper. The same terms must go to every bidder.

## measurements.json

One entry for each property that has better data than the defaults. The key is the property number on the map.

```json
{
  "5": {"frontage_m": 44.2, "frontage_basis": "Tape",
        "walk_m": 21.3, "treads": 16, "landing_m2": 4.6,
        "basis": "Walks, steps and landing by tape", "mark": "K", "signed": true},
  "1": {"walk_m": 15, "treads": 10, "landing_m2": 8,
        "basis": "Read off the aerial photo", "mark": "E"}
}
```

- Omit `frontage_m` to use the City frontage.
- Omit a property to use the defaults for its building type. The defaults are in `scripts/price.py`. Their mark is G.
- Set `signed` to false for a property that is not in the group.

## config.json

Every key is optional.

```json
{
  "calibration": {"list_price": 3000, "reference": 5, "availability_share": 0.35},
  "tiers": [
    {"label": "On its own", "min_n": 1, "availability_factor": 1.0, "rate_factor": 1.0},
    {"label": "6 or more", "min_n": 6, "availability_factor": 0.2, "rate_factor": 0.9}
  ],
  "events": 40,
  "paper": {
    "title": "Pricing the block",
    "subtitle": "Who it is for and who wrote it",
    "names": {"5": "Building name, 28 units"},
    "intro": ["Paragraph"], "measure_lead": "Paragraph", "measure_notes": ["Paragraph"],
    "per_event_note": "Sentence", "price_notes": ["Paragraph or HTML block"],
    "template_notes": ["Paragraph"], "terms_overrides": {"Threshold": "New text"},
    "questions": ["Question"], "sources_extra": "Sentence", "calculator_name": "file.xlsx"
  }
}
```

- `reference` is the property number that the quote is for. `list_price` is the quote before GST.
- `availability_share` is the part of the quote that pays for the trip to the site. The default is 0.35.
- Without `list_price`, set `availability` and `rate` in `calibration` directly.
- The price script stops if `calibration` has no quote and no rates. Ask the user for a quote.
- A quote is the contractor's private price. Do not put it in this repository.
- The paper text is prose for a person. Follow the writing standard for audience-facing text.

## The agreement section of config.json

Every key is optional. A missing key prints as a blank to fill in by hand.

```json
"agreement": {
  "contractor": "Legal name, operating as trade name",
  "block_name": "the block bounded by A Street, B Avenue and C Street",
  "season_start": "November 1, 2027", "season_end": "April 30, 2028",
  "offer_date": "date", "closing_date": "June 30, 2027", "withdraw_by": "September 30, 2027",
  "threshold": 3, "events": 40, "cgl": "$5,000,000", "trigger": "any measurable snowfall",
  "extra_rates": [["Additional labour", "$X per person-hour"]]
}
```

- The agreement makes each property a separate party. The contractor invoices each property for its own price. No property pays for another.
- Schedule H says who signs for each type of property. It covers condominiums, rental buildings, co-operatives, houses, tenants and commercial properties.
- The drafting notes at the end list the legal questions to check. Do not answer them. Do not remove them.

WARNING: Do not state a legal conclusion to the user. Give the drafting note and tell the user to ask a lawyer.

## Files that the scripts write

| File | Content |
| --- | --- |
| `block.json` | The block, each property, its frontage by street and its parcel outline |
| `roster.md` | Who is on the block: address, use, titles, condominium plan, year built, frontage |
| `map.png` | Aerial photo with parcels, numbers, the frontage in yellow, a scale bar and the credit |
| `crops/N.png` | One aerial crop for each property, with a 5 m bar |
| `estimate.json` | Every figure that the paper prints |
| `calculator.xlsx` | The live calculator. Yellow cells are inputs |
| `paper.html`, `paper.pdf` | The paper |
| `agreement.md`, `agreement.html`, `agreement.pdf` | The filled agreement, with Schedules A to H and one Participation Form for each property |

## Limits

- The skill works only where the City of Calgary publishes the data.
- Esri imagery can be some years old. It can have leaves that hide walks.
- The script names each frontage edge by the nearest street centreline. A corner can go to the wrong street by a few metres.
- A condominium's title count includes titled parking stalls and storage units.
