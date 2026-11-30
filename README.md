# Block pricing

Give it one Calgary address and it finds the block around it, measures how much public sidewalk each property fronts, draws the block on an aerial photo, and lists who is on it. Then it prices snow clearing for each property on its own and as part of a neighbour group, where everyone's price drops as more properties sign.

It came out of one block in northwest Calgary, where seven buildings each hire their own crew to clear one short loop of sidewalk. The idea is that a contractor, a condo board or a community association can run it on any block and get a first estimate in a few minutes, then replace the guesses with a tape measure.

## What it makes

- `roster.md`, the properties on the block with their use, title count, condominium plan and frontage
- `map.png`, the block on an aerial photo with the street frontage marked
- `paper.pdf`, a short paper with the measurements, the terms each property would sign, the price table and the open questions
- `calculator.xlsx`, a live spreadsheet that reprices the block when anyone changes a measurement, a rate or who has signed
- `agreement.pdf`, a draft Block Snow Service Agreement, filled in for the block, with a Participation Form for each property to sign

## How the price works

Every surface turns into equivalent metres. A metre of public sidewalk counts 1.0, a metre of walk to a door 1.5, a stair tread 2.0 and a square metre of landing 0.7. Each property pays an availability charge plus a rate for each equivalent metre. Both fall as more properties sign, because the crew's trip to the block is paid once instead of seven times. Every signed property pays the tier the group reaches, so the first to sign has a reason to bring in the next.

The rates start from one real quote and an assumption about how much of it is the trip. A contractor should replace both with real costs.

## The agreement

Each property signs its own Participation Form and becomes a separate party to one set of terms with the contractor. The contractor invoices each property directly for its own price, and no property is liable for another's. The agreement only starts if enough properties sign by a closing date, and every property pays the tier the group reaches. Schedule H sets out who signs for each kind of property: a condominium corporation on a board resolution, a landlord or its manager, a co-operative, a homeowner, or a tenant with the owner's consent.

It is a template and not legal advice. The drafting notes at the end list the questions a lawyer should check for each block, including condominium authority, access without creating an interest in land, how condominiums recover the cost from owners, occupiers' liability and GST.

## Installing it in Claude Code

```
/plugin marketplace add david-nelson-elske/block-pricing
/plugin install block-pricing@block-pricing-marketplace
```

Then ask Claude to price the block around any Calgary address. It needs [uv](https://docs.astral.sh/uv/) and an internet connection, and Google Chrome or Chromium to print the PDFs.

## Running the scripts without Claude

```sh
cd skills/block-pricing
uv run scripts/block.py "800 MACLEOD TR SE" --out myblock
uv run scripts/price.py myblock
uv run scripts/agreement.py myblock
```

`skills/block-pricing/SKILL.md` sets out the full procedure, including how to read walks and steps off the aerial crops. `price.py` needs a `config.json` in the run folder with a calibration quote. `SKILL.md` gives the format.

## Data

Parcels and streets come from the City of Calgary's open data portal, the Current Year Property Assessments (Parcel) and Street Centreline datasets. Aerial photos come from Esri World Imagery (Esri, Maxar, Earthstar Geographics) and are subject to Esri's terms of use. The data has no owner names, and the tool does not look them up.

## Licence

Code under the MIT licence. The agreement, the signing guide and the documentation under CC BY 4.0. See `LICENSE`.
