# Stage 17 · Public context and restaurant-policy sources

Survey date: 2026-11-22. Stage 17 adds a separate, versioned **public context** layer
(`src/public_context.py`) for free public datasets and policy-level sources that the platform
did not use before. Like Stage 12 it never changes the core `restaurants` / `inspections` /
`violations` grain.

Already used before this stage: DOHMH inspections (`43nn-pn8j`), 2020 NTA (`9nt8-h7nd`),
tract→NTA crosswalk (`hm78-6dwm`), ACS 5-year, Dining Out NYC (`fpeh-f7ci`), and the
editorial RSS / Google News / GDELT discovery feeds.

## Integrated sources

| Source | API | What it adds | Why it was chosen |
|---|---|---|---|
| [NYC 311 Service Requests 2020–present](https://data.cityofnewyork.us/d/erm2-nwe9) `erm2-nwe9` | Socrata SODA, no key (optional app token) | `Food Establishment` and `Food Poisoning` complaints for the last 730 days, about 16k a year, with descriptor, ZIP, BBL and address | The only public, per-establishment signal between inspections. It complements the Risk Analyzer with what diners report: pests, spoiled food, illness. |
| [NYS Liquor Authority active licenses](https://data.ny.gov/d/9s3h-dpkz) `9s3h-dpkz` | Socrata SODA, no key | About 24.7k active licenses in the five NYC counties, with class, description, trade name, address and issue/expiry dates | A licensing/permit attribute for each restaurant (on-premises alcohol), plus a supply signal: new food-service licenses by ZIP. |
| [NYS taxable sales and purchases, quarterly](https://data.ny.gov/d/ny73-2j3u) `ny73-2j3u` | Socrata SODA, no key | NYC and NYS taxable sales for NAICS 7225 (restaurants and other eating places), 7224 and 7223 by sales-tax quarter, with preliminary/final status | Flagged in `docs/market_demand_source_assessment.md` as the next free demand-context spike. It is real transaction context at NYC × quarter resolution. |
| [City Record Online](https://data.cityofnewyork.us/d/dg92-zbpx) `dg92-zbpx` | Socrata SODA, no key | `Agency Rules` notices (hearings, adoptions, regulatory agendas) from DOHMH, DCWP, DOT, DSNY, FDNY, DOB, SBS, DEP and the Mayor's Office | The official publication of every NYC rule change. Real examples: *DCWP NOH Recordkeeping Requirements for Third-Party Food Delivery Services*, *DCWP NOA Rules Relating to Restaurant Surcharges*. |
| [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1) | REST, no key | Federal rules, proposed rules and notices matching restaurant terms (restaurant, food service, menu labeling, Food Code, tip credit, retail food) | Federal policy that reaches NYC restaurants, for example the FTC's *Unfair or Deceptive Fees in Online Food Delivery Services* proposal, FDA food-traceability guidance for restaurants, and DOL tip rules. Includes comment deadlines. |
| [NYC Council Legistar Web API](https://council.nyc.gov/legislation/api/) | OData REST, **free token required** | Council bills and resolutions whose title mentions restaurants, sidewalk cafés, outdoor dining, food delivery, vendors, letter grades or liquor | The legislative pipeline before a rule exists. It is skipped explicitly (`skipped_missing_token`) until `NYC_COUNCIL_LEGISTAR_TOKEN` is set. |

## Candidates found but not integrated yet

| Source | Access | Why not now |
|---|---|---|
| [NYS Open Legislation API](https://legislation.nysenate.gov/) | Free key | State bills (for example alcohol to-go). Worth adding next with the same adapter pattern as Legistar. |
| [BLS QCEW](https://www.bls.gov/cew/downloadable-data-files.htm) NAICS 722 by county | Open CSV API | Employment, establishments and wages for the five NYC counties. A good supply/labor complement to taxable sales. |
| [Regulations.gov API](https://open.gsa.gov/api/regulationsgov/) | api.data.gov key | Public comments and dockets. The Federal Register already covers the documents themselves. |
| [openFDA food enforcement](https://open.fda.gov/apis/food/enforcement/) | No key | Recalls are distributor-level, not restaurant-level, so they would be weak context for NYC restaurants. |
| [DOHMH Rodent Inspection](https://data.cityofnewyork.us/d/p937-wjvj) `p937-wjvj` | Socrata | Useful neighborhood pest context. It is BBL-level, so it can reuse the 311 BBL join later. |
| [NYC Rules](https://rules.cityofnewyork.us/) | Website, no documented API | Full rule text and comment portal. City Record covers the notices through an API, so scraping is not needed. |
| DCWP delivery-app aggregate tables | XLSX on nyc.gov | Not an API. A manual download spike is still recommended in the demand assessment. |

## Outputs

`python -m src.public_context --extract` (or `make public-context`) writes an immutable source
bundle to `data/public_context/raw/YYYY-MM-DD/<run_id>/` (one JSON file per source plus
`source_manifest.json` with SHA-256, row counts and the exact query). The build re-verifies the
hashes and writes these artifacts to `data/public_context/staging/<run_id>/`:

| Artifact | Grain | Notes |
|---|---|---|
| `policy_documents` | one row per City Record notice, Federal Register document or Council matter | `policy_stage` (proposed / adopted / in_committee / enacted / planned / notice), dates, comment deadline, official URL, `topics`, `anchor_terms`, `relevance_tier` |
| `food_complaints_311` | one row per 311 request | `complaint_category` groups descriptors: food_poisoning, pest_sanitation, food_handling, facility, permit_license, letter_grade_or_signage |
| `food_complaints_zip_month` | ZIP × month × category | area-level complaint trend |
| `restaurant_311_complaint_links` | complaint → CAMIS | only unambiguous links: exact normalized address, or a BBL with a single CAMIS |
| `restaurant_311_summary` | one row per CAMIS | 365-day counts by category and last complaint date |
| `sla_licenses` | one row per license | `is_food_service`, `is_active_as_of_run` |
| `sla_food_service_zip_summary` | ZIP | active and newly issued (365 days) food-service licenses |
| `restaurant_liquor_license_matches` | license → CAMIS | exact address, then name similarity, with `auto_accepted` or `needs_review` |
| `restaurant_taxable_sales` | jurisdiction × NAICS × quarter | period dates, preliminary/final status, year-over-year change, NYC share of state |

Restaurant links need a validated Stage 08 transform. Use `--skip-restaurant-links` to build the
area and policy artifacts without one.

## Semantics and limits

- **311 complaints are allegations, not findings.** They are not inspection results and never
  change the Risk Score. A food-hall address with several CAMIS is left unattributed instead of
  being assigned to one restaurant.
- **Policy relevance is keyword evidence, not legal advice.** `high` means a restaurant anchor
  term appears in the title, and `medium` means it appears in the summary or that a food agency
  matched a policy topic. Every row stores the matched terms so a reviewer can see why it was
  flagged.
- **Taxable sales are NYC × quarter context.** Preliminary quarters can be revised, and taxable
  sales are not gross sales. They never populate cuisine or NTA demand.
- **SLA licenses have no CAMIS.** Matching is address-first and keeps the name score and review
  status, the same pattern as Dining Out.
- Extract fails closed: each Socrata source is counted before and after paging with a fixed upper
  time bound, and a mismatch removes the incomplete bundle.
