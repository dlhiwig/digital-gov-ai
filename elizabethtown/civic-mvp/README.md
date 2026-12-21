# Elizabethtown / Hardin County civic-data MVP

An **independent, local research prototype**, not an official website or government
partnership. This is the first implementation slice for the six-product MVP,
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
python app.py refresh --limit-per-source 10
python app.py serve --port 8000
```

Browse http://127.0.0.1:8000. The server binds only to localhost. No sample data
are included in the live index; before ingestion counts are genuinely zero.
Tests use synthetic fixtures only. Raw PDF bytes and the SQLite database are
stored locally under .civic-data/ and excluded from Git.

## Six products / current slice

| Product | Implemented in this branch | Next increment |
|---|---|---|
| Ingestion | Allowlisted, linked public PDF discovery, polite limited downloads, robots checks, hashes, retrieval dates and source-level refresh status | Validate live collection, fill archive gaps, schedule refresh, OCR and document review |
| Search | SQLite FTS5, page-level snippets, record-type and jurisdiction filters | Exact date/ordinance-number metadata, version supersession and scan-aware coverage |
| Cited assistant | Extractive retrieval with page and primary-source citations; optional local Ollama synthesis with source/quote checks; abstains on no evidence | Evaluate local RAG accuracy, including cross-jurisdiction and superseded records |
| GIS | Official city and county map links, city ArcGIS base-zone point lookup | Validate county layers and jurisdiction boundaries; overlays and parcel analysis |
| COP | Corpus coverage by city/county and record type; ingestion health | Validated public meeting/calendar metrics and project records |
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

Run a single source with `python app.py refresh --source county-meetings --limit-per-source 10`.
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
Scanned PDFs with no text are indicated as OCR-needed; OCR is not implemented
in this slice. Mixed scans and low-quality text need manual review.
Versions are preserved with hash and retrieval timestamp; version counts may
include revisions. No date/effective-law or signed-status verification yet.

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
