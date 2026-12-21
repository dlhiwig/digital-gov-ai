# Elizabethtown / Hardin County civic-data MVP

An **independent, local research prototype**, not an official website or government
partnership. This is the records-population sprint for the six-product MVP,
additive to the existing MongoDB/Docker scaffold. City and county are separate
jurisdictions; the combined view aggregates corpus metrics, not governmental powers.

## Run locally

Requires Python 3.11+ and SQLite FTS5.

```sh
cd elizabethtown/civic-mvp
python -m venv .venv
# Activate the environment for your shell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python app.py import-catalog
python app.py refresh --source county-meetings --limit-per-source 5
# Wait at least 10 seconds between separate refresh processes.
python app.py refresh --source county-ordinances --limit-per-source 5
python app.py serve --port 8000
```

Browse http://127.0.0.1:8000. The server binds only to localhost. No synthetic data are included in the live index. The source-reviewed city catalog is
metadata-only and is imported separately; its records do not enter the document FTS index.
Tests use synthetic fixtures only. Raw PDF bytes and the SQLite database are
stored locally under .civic-data/ and excluded from Git.

## Six products / current slice

| Product | Implemented in this branch | Next increment |
|---|---|---|
| Ingestion | Allowlisted, linked public PDF discovery, polite limited downloads, robots checks, hashes, retrieval dates and source-level refresh status | Fill archive gaps, add scheduling, verify OCR and document contents |
| Search | SQLite FTS5, page-level snippets, record-type and jurisdiction filters | Validate inferred dates/numbers, version supersession and scan-aware coverage |
| Cited assistant | Extractive retrieval with page and primary-source citations; optional local Ollama synthesis with source/quote checks; abstains on no evidence | Evaluate local RAG accuracy, including cross-jurisdiction and superseded records |
| GIS | Official city and county map links, city ArcGIS base-zone point lookup | Validate county layers and jurisdiction boundaries; overlays and parcel analysis |
| COP | Separate PDF coverage, catalog references, unreviewed evidence candidates and ingestion health | Validated public meeting/calendar metrics and project records |
| Services | Accessible-intent server-rendered HTML, official jurisdiction-specific service directory | Manual keyboard/screen-reader and WCAG 2.1 AA audit; service catalog expansion |

## Source inventory and limitations

The four configured records sources were verified against publicly visible
official websites on 20 December 2026: city agenda/minutes and ordinances,
county Fiscal Court agenda center and county archived ordinances. City public
minutes include 2025 entries; archive coverage is not asserted as exhaustive.
County Fiscal Court listing currently labels many items as agendas; never assume
an agenda is minutes. County ordinance archive includes readings, some unsigned
or superseded documents; stage labels are heuristics only, not adoption findings.
City GIS layer 2 is a base-zone polygon service, not a parcel or official
zoning determination. County website warns that its GIS is informational.
No county geometry endpoint is assumed.

**City collection hold:** the city website is undergoing a transition and the robots
endpoint returned 403 in this workspace. City sources have automated collection disabled.
Do not remove the hold without verifying the Clerk-approved access route and source policies.
The 45-entry city catalog is based on official meeting and ordinance indexes plus an
abstract of the January 13, 2025 joint meeting. It is not a corpus of city PDFs.

Run a single county source with `python app.py refresh --source county-meetings --limit-per-source 10`.
If automated collection is not permitted or cannot be established, manually obtain
an eligible public PDF through the official site or an approved records request.
Import it locally with `python app.py import-pdf --source city-meetings --pdf downloaded.pdf --url OFFICIAL_PDF_URL --title "Council meeting minutes" --kind minutes`.
Replace the placeholders with the actual file and original official document URL.
No automated download is performed by manual import.

The ingestion code attempts only explicit PDF links or official document
endpoint patterns. It does not guess document identifiers, bypass login or
robots restrictions, submit records requests, or write back to systems.
Robots retrieval failure stops automated collection for that host; if PDFs are
unavailable or pages loaded dynamically, review and obtain approved copies.
The serial crawler honors the robots crawl-delay, with a minimum 10-second interval
shared across www aliases and checked redirects. It skips already indexed source URLs
to allow incremental batches; a later refresh mode is needed to detect URL-preserving
revisions.

Page-level OCR is optional: install Poppler (pdftoppm) and Tesseract OCR with English
language data and add both to PATH. If unavailable, low-text pages remain marked OCR
needed. OCR is bounded to 15 pages per PDF per import; OCR output remains unreviewed.
Versions carry hashes, retrieval timestamps, inferred meeting dates where available,
inferred ordinance numbers and page extraction methods. None verifies adoption or
effective-law status. On extraction, candidate lines containing motions, voting words,
or dollar amounts are stored with document/page provenance in the candidates table;
they are not validated decisions, payments, or expenditures. Review them manually.

All output is unreviewed research. Keep the local database private until a
records/privacy review, accessibility testing, source terms review, security
hardening and municipal authorization (as applicable). No resident accounts,
payments, permit approvals, staff systems, personal profiling, or political
targeting. Do not treat the source excerpts as legal advice. This implementation
defaults to extractive search and does not transmit document text to an external AI provider.

Optional local AI mode: set the environment variable CIVIC_OLLAMA_MODEL to an
installed Ollama model (e.g. on Toba) before starting the server. The application
calls only 127.0.0.1:11434. The retrieved excerpts, question and source metadata
are passed to the local model; each accepted claim must include a known evidence ID
and verbatim quote. This verifies references, not semantic accuracy. If the model
is unavailable or fails validation, the assistant shows only retrieved evidence.
Live local inference has not yet been tested.


## Database snapshot

The corpus SQLite file and original PDF downloads are **not published to GitHub**.
A validated private snapshot can be placed at `.civic-data/records.sqlite` inside
this folder (stop any running prototype before replacing the local file).
If you have already collected records, back up your existing SQLite database first;
do not overwrite it without resolving the two snapshots. Then run
`python app.py serve --port 8000` as above.

A catalog entry is a discovery reference; a PDF document row means original PDF bytes
were obtained and hashed, but not that text was checked against every page. Search
and the local AI assistant draw on the PDF index only; catalog matches appear in a
separate list and are never used by the generative assistant.

## Sprint 3: historical records, finance and GIS

```bash
python app.py refresh --source county-budgets --years 1978 1990 2000 2010 2020 --prefer budget --limit-per-source 5
python app.py refresh --source county-ordinances --years 1985 2005 2015 2024 --prefer nonbudget --limit-per-source 4
python app.py finance-rebuild
python app.py serve
python -m unittest discover -s tests -v
```

Retain the existing private SQLite database and raw PDFs. Each refresh adds the official listing's explicitly linked URLs to `archive_inventory` (deduplicated across aliases). `--catalog-only` updates link metadata only. An archive reference is not a downloaded record, and may overlap an indexed PDF; years come from source labels and are not enactment dates. The budget selector skips nonbudget titles; archive search can contain false-positive links from the official keyword search. The two city record sources remain on collection hold; use a lawful local export and manual import.

The financial dashboard filters by jurisdiction and archive/series year, shows document types and page-cited unverified currency candidates. Run finance-rebuild after imports; it regenerates the derived candidate table. Do not use its values as ledger entries, budget totals, final appropriations, or actual expenditures. OCR can omit or distort figures; the strict parser deliberately does not repair them. No audited actual-spending data has been loaded. Next inputs: official county audits, monthly treasurer reports, year-end statements and unrestricted cash balance via https://www.hardincountyky.gov/384/Financials; confirm permitted collection and accounting basis. City budget and audit PDFs require an approved lawful acquisition path.

GIS: city ArcGIS REST MapServer layers 2 (Zone), 1 (Overzone/Title), and 0 (Zoning Amendment/HearingNumber). User-submitted coordinates use point intersection and retrieve only those label attributes. Results distinguish no features from unavailable layers; the map preview opens on the official server. County maps are separately linked, not queried, because parcel/zoning service schemas are not yet validated. No bulk property ingestion or official zoning determination. The local server does not log search query strings; queries are sent to the official GIS service.

Tests use fixture data and mocked GIS responses. A live read-only city point query also succeeded against all three layers during Sprint 3. This is a connectivity test, not independent validation of zoning or map geometry. This local research prototype is not an official public-facing service or production deployment.

The optional private snapshot includes a scan-checked budget evidence table (six original fund appropriations across FY 1990-91 and 2000-01). Each value was visually checked against the original scan; not an audited actual, government-certified value, or amended budget. To reproduce the curated table after restoring the private snapshot's source PDFs and database: `python app.py finance-import-reviewed --reviewed-json .civic-data/reviewed_budget.json`. Import matches document hash, jurisdiction and page and keeps these values separate from OCR candidates. Finance rebuild preserves the reviewed table.

If restoring a pre-normalization snapshot, `python app.py normalize-archive` collapses known equivalent county Archive.aspx ADID links (empty AMID/Type placeholders and www alias) without deleting underlying documents.

## Sprint 4: audited comparison, infrastructure portfolio, and jurisdiction GIS

```bash
python app.py refresh --source state-hardin-audit --limit-per-source 1
python app.py refresh --source county-roadmap --limit-per-source 1
python app.py finance-rebuild
python app.py import-intelligence --intelligence-json .civic-data/sprint4_evidence.json
python app.py serve
python -m unittest discover -s tests -v
```

The private Sprint 4 snapshot contains the official FY2023 Hardin County Fiscal Court audit (73 pages) and November 18, 2026 county roadmap (12 pages). These are exact, independently published source links, not guessed document IDs. State auditor access was allowed by robots; county CivicPlus financial folders (audits, treasurer, settlements) explicitly disallow general crawling and are on hold. The existing city records hold is unchanged. Acquire approved exports or lawfully obtained PDFs for manual import.

The reviewed audit comparison table uses original/final budgets, actual receipts/disbursements/end balances and the printed variance, with signed integer cents, a fiscal period, accounting basis, PDF hash and printed/PDF page. It is deliberately restricted to three funds and FY2023, not all county funds or current-year actuals. The published audit has an unmodified regulatory-basis opinion and an adverse U.S. GAAP opinion. Expense execution is actual disbursements / final budget; variance is not proof of savings or fund health. Never add original and amended budgets, actuals, or fund balances across overlapping sources. Reviewed imports reconcile the printed variance and are separate from the unverified OCR evidence.

The infrastructure tracker contains nine November 2026 roadmap source-reported milestones, allocations and objectives, not verified project completion. Amounts overlap and may represent a study, allocation or reported cost; the tracker never sums them. Roadmap dates are planned or historical labels, not real-time status. No sensitive infrastructure coordinates or property-owner details are collected.

Census TIGERweb public city/county boundary point queries integrate the 2026 vintage (layers 28 and 82), alongside the existing city zoning service. A live test returned Hardin County and Elizabethtown; not a legal jurisdiction or parcel determination. County parcel service metadata (Schneider's HardinCountyKY_WFS Parcel Numbers layer) is publicly documented but property access and integration terms need verification with County GIS/PVA before parcel-level automation. County zoning is not inferred from Census or city layers; authoritative confirmation rests with planning officials.

### Acquisition requests (drafts, not sent)
City Clerk: request an approved bulk electronic export of City Council agendas, minutes, ordinances, adopted budgets, amendments and annual audits for 2020–2026, with document dates/identifiers, official source references and any redistribution/access requirements. Avoid private information and request publicly releasable versions only.

County Finance: request annual and monthly treasurer statements, year-end settlements, budget amendment schedules, fund-level actuals and unrestricted cash reporting in PDF/CSV, with period, accounting basis and final/amended budget definitions.

County GIS / Planning: request approved public parcel geometry and county zoning service access, metadata/vintage, CRS, fields, licensing and attribution requirements. Exclude owner names, personal contact data, and any restricted records. Obtain validation of appropriate authoritative boundaries and any limitations before using zoning layers in public research.
