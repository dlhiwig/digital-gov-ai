"""Run a local prototype. It is not a public production server."""
import argparse
import json
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from assistant import generate
from finance import snapshot, rebuild, import_reviewed_budget
from gis import query_city, preview_url, COUNTY_LINKS, LAYERS, BASE, query_boundaries, CENSUS_BASE, CENSUS_LAYERS
from intelligence import comparisons, milestones, import_evidence, money
from core import REGISTRY, JURISDICTIONS, open_db, search, overview, refresh, zone_query, manual_import, import_catalog, catalog_search, archive_search, normalize_inventory

CSS = """
:root{font-family:system-ui,sans-serif;color:#162b35;background:#f2f6f5;line-height:1.55}*{box-sizing:border-box}body{margin:0}a{color:#005b53;text-underline-offset:3px}a:focus,button:focus,input:focus,select:focus{outline:3px solid #e9aa2a;outline-offset:3px}header{background:#183b4b;color:#fff;padding:2.1rem max(1.2rem,calc((100% - 1050px)/2))}header h1{margin:0;font-size:clamp(1.8rem,4vw,3rem)}header p{max-width:760px;margin:.6rem 0}nav{display:flex;flex-wrap:wrap;gap:.8rem;margin:1rem 0 0}nav a{color:#fff}main{max-width:1050px;margin:auto;padding:1.3rem}h2{margin-top:0}section{background:#fff;border:1px solid #d3dfdc;border-radius:12px;padding:1.3rem;margin-bottom:1.2rem}label{display:block;font-weight:650;margin-top:.6rem}input,select,button{font:inherit;border:1px solid #819795;border-radius:7px;padding:.65rem}input,select{width:100%;background:white;color:#172b35}button{background:#17645b;color:white;border:none;margin-top:1rem;cursor:pointer}button:hover{background:#104b44}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}.tile{border:1px solid #d3dfdc;border-radius:9px;padding:1rem}.number{font-size:2.2rem;font-weight:700;line-height:1.1}.muted{color:#435d63;font-size:.92rem}.alert{border-left:4px solid #d49c35;padding:.75rem;background:#fff6de}.record{border-top:1px solid #d3dfdc;padding:1rem 0;overflow-wrap:anywhere}footer{padding:1rem;text-align:center;color:#435d63}.historical{display:grid;gap:.35rem}.bar{background:#17645b;height:12px;border-radius:3px;min-width:1px}.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:.65rem;text-align:left;border-bottom:1px solid #d3dfdc}td.num{text-align:right;white-space:nowrap}th{background:#edf4f2}.actual-bar{background:#17645b;height:10px;border-radius:2px}.skip{position:absolute;left:-999px}.skip:focus{left:1rem;top:.3rem;background:white;padding:1rem;z-index:10}
"""
def option(value,label,selected):
    return f'<option value="{e(value)}"{" selected" if value==selected else ""}>{e(label)}</option>'

def jurisdiction_options(selected):
    return option("","Both jurisdictions",selected)+"".join(option(key,label,selected) for key,label in JURISDICTIONS.items())

def record_card(row):
    cite = f"{row['title']} (page {row['page']})"
    return f"""<article class="record"><h3>{e(cite)}</h3><p class="muted">{e(JURISDICTIONS[row['jurisdiction']])} · {e(row['body'])} · {e(row['kind'])} · {e(row['status'])}</p><p>{e(row['excerpt'])}</p><a href="{e(row['url'],quote=True)}">Open original record</a><p class="muted">Retrieved {e(row['retrieved_at'])}. {e(row.get("method") or "legacy")} extraction; {e(row.get("review") or "unreviewed")}. Record date: {e(row.get("record_date") or "not established")}.</p></article>"""

def page(conn, params):
    def p(key,default=""):
        return params.get(key,[default])[0][:500]
    q,j,k,mode = p("q"),p("jurisdiction"),p("kind"),p("mode","search")
    if j not in JURISDICTIONS: j=""
    records = search(conn,q,j,k) if q else []
    catalog_matches = catalog_search(conn,q,j,k) if q else []
    archive_matches=archive_search(conn,q,j,k) if q else archive_search(conn,"",limit=12)
    archive_count=conn.execute("SELECT count(*) FROM archive_inventory").fetchone()[0]
    archive_stats=list(conn.execute("SELECT (record_year/10)*10 AS decade,count(*) AS n FROM archive_inventory WHERE record_year IS NOT NULL GROUP BY decade ORDER BY decade"))
    archive_max=max((r["n"] for r in archive_stats),default=1)
    archive_bars="".join(f'<div>{r["decade"]}s: {r["n"]} links<div class="bar" style="width:{100*r["n"]/archive_max:.1f}%"></div></div>' for r in archive_stats)
    archive_html="".join(f'<article class="record"><strong>{e(r["title"])}</strong><p class="muted">{e(JURISDICTIONS[r["jurisdiction"]])} · Archive year: {r["record_year"] or "unknown"} · {e(r["source_label"])}</p><a href="{e(r["source_url"],quote=True)}">Official document link</a> · <a href="{e(r["listing_url"],quote=True)}">Archive listing</a></article>' for r in archive_matches)
    fj=p("finance_j")
    if fj not in JURISDICTIONS:fj=""
    fy=int(p("finance_year")) if p("finance_year").isdigit() and len(p("finance_year"))==4 else None
    fin=snapshot(conn,fj,fy)
    audited=comparisons(conn,fj,fy)
    projects=milestones(conn)
    audit_rows="".join(f'<tr><th scope="row">{e(r["fund"])}<br><span class="muted">{e(r["period_end"])} · {e(r["metric"])}</span></th><td class="num">{money(r["original_cents"])}</td><td class="num">{money(r["final_cents"])}</td><td class="num">{money(r["actual_cents"])}</td><td class="num">{money(r["variance_cents"])}</td><td class="num">{(r["execution_pct"]+"%") if r["execution_pct"] is not None else "—"}</td><td><a href="{e(r["url"],quote=True)}#page={r["page"]}">p. {r["printed_page"]} (PDF {r["page"]})</a></td></tr>' for r in audited)
    audit_table='<div class="table-wrap"><table><caption>Reviewed audit comparisons. Disbursement variance = final budget minus actual; receipts and balance variance = actual minus final.</caption><thead><tr><th>Fund / metric</th><th>Original</th><th>Final</th><th>Actual</th><th>Variance</th><th>Execution</th><th>Source</th></tr></thead><tbody>'+audit_rows+'</tbody></table></div>' if audited else '<p>No reviewed audit comparisons for this filter. Actual expenditure is unknown, not zero.</p>'
    project_cards="".join(f'<div class="tile"><p class="muted">{e(r["sector"])} · {e(r["target"])} · {e(r["status"])}</p><h3>{e(r["title"])}</h3><p>{e(r["amount_type"] or "Cost not stated")}: {money(r["reported_cents"])}</p><p class="muted">Roadmap as of {e(r["source_as_of"])}; not independently verified.</p><a href="{e(r["url"],quote=True)}#page={r["page"]}">Source, PDF page {r["page"]}</a></div>' for r in projects)
    general=next((r for r in comparisons(conn,"hardin",2023) if r["fund"]=="General Fund" and r["metric"]=="Total disbursements"),None)
    executive=f'<p><strong>FY2023 Hardin General Fund:</strong> {money(general["actual_cents"])} disbursed against {money(general["final_cents"])} final budget ({general["execution_pct"]}% execution). <a href="{e(general["url"],quote=True)}#page={general["page"]}">Audit schedule</a>. This is not current-year spending.</p>' if general else '<p>Reviewed fiscal data not available.</p>'
    finance_categories="".join(f'<li>{e(k)}: {v} indexed versions</li>' for k,v in sorted(fin["categories"].items()))
    reviewed_rows="".join(f'<article class="record"><strong>{e(r["fiscal_year"])} · {e(r["fund"])}: ${r["amount_cents"]//100:,}.{r["amount_cents"]%100:02}</strong><p class="muted">{e(r["basis"])} · {e(r["review"])} · {e(r["title"])} · page {r["page"]}</p><a href="{e(r["url"],quote=True)}#page={r["page"]}">Review ordinance</a></article>' for r in fin["reviewed"])
    finance_rows="".join(f'<article class="record"><strong>{e(r["printed_amount"])}</strong> · {e(r["category"])}<p class="muted">{e(JURISDICTIONS[r["jurisdiction"]])} · {e(r["title"])} · page {r["page"]} · {e(r["method"] or "unknown")} · {e(r["review"])}</p><p>{e(r["context"])}</p><a href="{e(r["url"],quote=True)}#page={r["page"]}">Check original PDF</a></article>' for r in fin["rows"])
    catalog_count = conn.execute("SELECT count(*) FROM catalog").fetchone()[0]
    candidate_count=conn.execute("SELECT count(*) FROM candidates").fetchone()[0]
    data = overview(conn)
    total = sum(r["records"] for r in data)
    counts = "".join(f'<div class="tile"><div class="number">{sum(r["records"] for r in data if r["jurisdiction"]==key)}</div><strong>{e(label)}</strong><div class="muted">Indexed document versions</div></div>' for key,label in JURISDICTIONS.items())
    runs = {r["source_id"]:r for r in conn.execute("SELECT * FROM runs")}
    source_html = ""
    for src in REGISTRY["sources"]:
        run = runs.get(src["id"])
        stat = f"Last attempt: {run['last_attempt']}; {run['discovered']} linked PDFs discovered, {run['indexed']} new versions." if run else "Not refreshed yet."
        errors = f"<p class='muted'>Refresh warning: {e(run['error'])}</p>" if run and run["error"] else (f"<p class='muted'>{e(src.get('hold_reason',''))}</p>" if src.get("automated") is False else "")
        source_html += f'<div class="tile"><strong>{e(JURISDICTIONS[src["jurisdiction"]])} · {e(src["kind"])}</strong><p>{e(stat)}</p>{errors}<a href="{e(src["url"],quote=True)}">Official source</a></div>'
    results = ""
    if q:
        if mode=="assistant":
            results += "<p class='alert'>Research assistant: verify original sources and their status. This is not a legal interpretation.</p>"
            if records:
                try:
                    claims = generate(q, records)
                    if claims:
                        results += "<h3>Local AI synthesis (unreviewed)</h3>"
                        for claim in claims:
                            r = records[claim["source"]-1]
                            results += f'<p>{e(claim["claim"])} <a href="{e(r["url"],quote=True)}">[{claim["source"]}: page {r["page"]}]</a><br><span class="muted">Evidence: {e(claim["quote"])}</span></p>'
                    else:
                        results += "<p>Extractive evidence mode. No local model configured, or no synthesis returned.</p>"
                except Exception:
                    results += "<p>Local AI synthesis unavailable or failed citation validation; showing retrieved evidence only.</p>" 
        results += f"<h3>{len(records)} matching pages</h3>" if records else "<p>No matching indexed evidence. Do not infer that no record exists.</p>"
        results += "".join(record_card(r) for r in records)
        if catalog_matches:
            results += "<h3>Catalog references (not full-text documents)</h3><p class='alert'>These records are listed by an official source or have a source-reviewed abstract. The underlying PDF is not in this database. They are not passed to the AI synthesis.</p>"
            for item in catalog_matches:
                results += f'<article class="record"><h4>{e(item["title"])}</h4><p class="muted">{e(JURISDICTIONS[item["jurisdiction"]])} · {e(item["coverage"])}</p><p>{e(item["abstract"] or "")}</p><a href="{e(item["source_url"],quote=True)}">Open official source</a><p class="muted">{e(item["evidence_locator"] or "")}</p></article>' 
    elif not total:
        results = "<p class='alert'>No PDF records ingested yet. Run the documented refresh command. Use the official links below in the meantime.</p>"
    zone_result = ""
    if p("lat") or p("lon"):
        try:
            lat,lon=float(p("lat")),float(p("lon"))
            rows=query_boundaries(lat,lon)+query_city(lat,lon)
            zone_result='<div class="grid">'+''.join(f'<div class="tile"><strong>{e(r["label"])}</strong><p>{e(r["status"])}</p><p>{e(", ".join(r["values"]))}</p><a href="{e(r["source"],quote=True)}">Source query</a></div>' for r in rows)+'</div>'
            zone_result+=f'<p><a href="{e(preview_url(lat,lon),quote=True)}">Open official map preview</a></p>'
        except ValueError:
            zone_result='<p class="alert">Invalid latitude or longitude.</p>'
    county_maps="".join(f'<li><a href="{e(url,quote=True)}">{e(label)}</a></li>' for label,url in COUNTY_LINKS)
    gis_layers="".join(f'<li><a href="{BASE}/{layer}">{e(label)}</a> ({e(field)})</li>' for layer,label,field in LAYERS)
    services = "".join(f'<div class="tile"><span class="muted">{e(JURISDICTIONS[item["jurisdiction"]])}</span><br><a href="{e(item["url"],quote=True)}">{e(item["title"])}</a></div>' for item in REGISTRY["services"])
    summaries = "".join(f'<div class="tile"><strong>{e(JURISDICTIONS[r["jurisdiction"]])} · {e(r["kind"])}</strong><p>{r["records"]} versions; {r["ocr_needed"]} need OCR.</p></div>' for r in data)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Elizabethtown & Hardin Civic Research</title><style>{CSS}</style></head><body><a class="skip" href="#main">Skip to main content</a><header><h1>Elizabethtown & Hardin Civic Research</h1><p>Independent, local prototype for public records and civic information. Not an official city or county service.</p><nav aria-label="Primary navigation"><a href="#cop">Overview</a><a href="#records">Records & assistant</a><a href="#archive">Historical archive</a><a href="#finance">Financial intelligence</a><a href="#projects">Infrastructure tracker</a><a href="#gis">GIS & zoning</a><a href="#services">Public services</a><a href="#sources">Sources</a></nav></header><main id="main"><section id="cop"><h2>Municipal common operating picture</h2><p>Coverage reflects the local indexed corpus, not total government activity.</p><h3>Evidence brief</h3>{executive}<p>{len(projects)} source-reported infrastructure milestones and objectives. <a href="#projects">View tracker</a>.</p><div class="grid"><div class="tile"><div class="number">{total}</div><strong>Combined indexed versions</strong></div>{counts}</div><div class="grid"><div class="tile"><div class="number">{catalog_count}</div><strong>City catalog references</strong><p class="muted">Separate from downloaded PDFs</p></div><div class="tile"><div class="number">{candidate_count}</div><strong>Evidence candidates for human review</strong><p class="muted">Not validated motions, votes, or expenditures</p></div><div class="tile"><div class="number">{archive_count}</div><strong>Historical archive links</strong><p class="muted">Metadata; may overlap indexed PDFs</p></div>{summaries}</div></section><section id="records"><h2>Public records and cited assistant</h2><form method="get" action="/#records"><label for="q">Search or ask a question</label><input id="q" name="q" required value="{e(q,quote=True)}" placeholder="Example: zoning amendment"><div class="grid"><div><label for="jurisdiction">Jurisdiction</label><select id="jurisdiction" name="jurisdiction">{jurisdiction_options(j)}</select></div><div><label for="kind">Record type</label><select id="kind" name="kind">{''.join(option(a,b,k) for a,b in [("","All types"),("minutes","Minutes"),("agenda","Agendas"),("ordinance","Ordinances"),("audit","Audits"),("plan","Plans"),("financial","Financial reports")])}</select></div><div><label for="mode">Mode</label><select id="mode" name="mode">{option("search","Records search",mode)}{option("assistant","Cited research assistant",mode)}</select></div></div><button>Find evidence</button></form>{results}</section><section id="archive"><h2>Historical public-records inventory</h2><p>{archive_count} unique official archive URLs. These are metadata references, some also indexed as PDF content. Years are inferred from source labels, not confirmed enactment dates.</p><div class="historical">{archive_bars}</div><p class="muted">Showing {"search matches" if q else "recent archive references"}. Use the records search to filter this inventory by title or year. Inventory text is excluded from AI synthesis.</p>{archive_html}</section><section id="finance"><h2>Municipal financial intelligence</h2><p class="alert">Audit comparisons below are visually checked against the published FY2023 audit, on its regulatory and budgetary basis. Other budget and OCR references are not actual expenditures. Never add fund balances or total rows across overlapping records.</p><form method="get" action="/#finance"><div class="grid"><div><label for="finance_j">Jurisdiction</label><select name="finance_j" id="finance_j">{jurisdiction_options(fj)}</select></div><div><label for="finance_year">Archive or series year (optional)</label><input name="finance_year" id="finance_year" type="number" min="1900" max="2100" value="{fy or ''}"></div></div><button>Filter financial evidence</button></form><div class="grid"><div class="tile"><div class="number">{fin["documents"]}</div>Indexed financial document versions</div><div class="tile"><div class="number">{fin["archive_references"]}</div>Financial archive references (may overlap PDFs)</div><div class="tile"><div class="number">{fin["candidates"]}</div>Unverified monetary references</div><div class="tile"><strong>Reviewed audit comparisons</strong><p>{len(audited)} rows for this filter</p></div></div><h3>Budget versus actual</h3><p>Historical audited schedule figures, USD; not current-year or GAAP figures. Execution percentages are actual disbursements divided by final budget; variance does not establish savings, efficiency, or compliance. The FY2023 audit has an unmodified regulatory-basis opinion and an adverse GAAP opinion.</p>{audit_table}<h3>Financial document types</h3><ul>{finance_categories or "<li>No indexed financial documents in this filter.</li>"}</ul><h3>Scan-checked original budget appropriations</h3><p>Nominal dollars as printed in the original ordinance; excludes later adjustments. Not inflation-adjusted and not actual spending.</p>{reviewed_rows or "<p>No scan-checked appropriations for this filter.</p>"}<h3>Page-cited monetary candidates</h3><p class="muted">Up to 30 candidates; decimal and currency parsing can miss OCR errors. Review every original source, its adoption status, fiscal period and accounting meaning.</p>{finance_rows or "<p>No candidates in this filter. This does not indicate zero spending.</p>"}<p><a href="https://www.hardincountyky.gov/384/Financials">County financials portal</a></p></section><section id="projects"><h2>Infrastructure and capital project tracker</h2><p>Reported achievements, allocations, and future objectives from the county roadmap. An allocation is not an expenditure, and these amounts may overlap (including water districts and line upgrades); do not sum them. No independently verified completion or current budget status.</p><div class="grid">{project_cards or "<p>No source-reviewed project rows available.</p>"}</div></section><section id="gis"><h2>GIS and zoning</h2><p>Read-only point intersections with published city zoning and U.S. Census jurisdiction layers. Enter only coordinates you choose to share with both public GIS services. Results are informational, not parcel boundaries, permitting decisions, or binding zoning determinations.</p><form method="get" action="/#gis"><div class="grid"><div><label for="lat">Latitude (decimal degrees)</label><input type="number" id="lat" name="lat" step="any" min="-90" max="90" required></div><div><label for="lon">Longitude (decimal degrees)</label><input type="number" id="lon" name="lon" step="any" min="-180" max="180" required></div></div><button>Query city zoning and Census boundaries</button></form>{zone_result}<h3>Census geographic context</h3><p><a href="{CENSUS_BASE}/82">2026 county boundaries</a> · <a href="{CENSUS_BASE}/28">2026 incorporated places</a>. Census membership is not county zoning, parcel ownership, or legal situs.</p><h3>City layer registry</h3><ul>{gis_layers}</ul><p><a href="https://gis.elizabethtownky.org/apps/infomap/index.html?webmap=e1019a7f760a43babd7d51560a898320">Official city zoning map</a></p><h3>Hardin County map directory</h3><p>External official maps only. County parcel and zoning service schemas have not been validated for direct integration.</p><ul>{county_maps}</ul></section><section id="services"><h2>Public services directory</h2><p>Continue to the responsible government website for official services and applications.</p><div class="grid">{services}</div></section><section id="sources"><h2>Source coverage and refresh status</h2><div class="grid">{source_html}</div></section></main><footer>Digital Gov AI · Public-data research prototype · No official affiliation</footer></body></html>"""

def serve(db,port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # do not log query coordinates or resident searches
        def do_GET(self):
            parsed=urlparse(self.path)
            if parsed.path != "/":
                self.send_error(404)
                return
            with open_db(db) as conn:
                body=page(conn,parse_qs(parsed.query)).encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Referrer-Policy","no-referrer")
            self.end_headers()
            self.wfile.write(body)
    print(f"Local prototype: http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["refresh","serve","import-pdf","import-catalog","finance-rebuild","finance-import-reviewed","normalize-archive","import-intelligence"])
    parser.add_argument("--data",default=".civic-data")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--limit-per-source",type=int,default=10)
    parser.add_argument("--source", choices=[s["id"] for s in REGISTRY["sources"]])
    parser.add_argument("--years",type=int,nargs="+",help="Select at most one historical record per specified year")
    parser.add_argument("--prefer",choices=["any","budget","nonbudget"],default="any")
    parser.add_argument("--catalog-only",action="store_true",help="Record official archive links without downloading PDF files")
    parser.add_argument("--reviewed-json")
    parser.add_argument("--intelligence-json")
    parser.add_argument("--pdf")
    parser.add_argument("--catalog",default=str(Path(__file__).parent/"city_catalog.json"))
    parser.add_argument("--url")
    parser.add_argument("--title")
    parser.add_argument("--kind", choices=["minutes","agenda","ordinance","audit","plan","financial"])
    args=parser.parse_args()
    data=Path(args.data); data.mkdir(parents=True,exist_ok=True)
    db=data/"records.sqlite"
    if args.command=="refresh":
        with open_db(db) as conn: refresh(conn,data,max(1,min(args.limit_per_source,100)),selected=args.source,target_years=args.years,prefer=args.prefer,catalog_only=args.catalog_only)
    elif args.command=="import-pdf":
        if not all([args.source,args.pdf,args.url,args.title,args.kind]):
            parser.error("import-pdf requires --source --pdf --url --title --kind")
        with open_db(db) as conn: print("Indexed new version:",manual_import(conn,data,args.source,args.url,args.pdf,args.title,args.kind))
    elif args.command=="import-catalog":
        with open_db(db) as conn: print("Catalog references imported:",import_catalog(conn,json.loads(Path(args.catalog).read_text())))
    elif args.command=="finance-rebuild":
        with open_db(db) as conn: print("Unverified monetary references:",rebuild(conn))
    elif args.command=="finance-import-reviewed":
        if not args.reviewed_json:parser.error("finance-import-reviewed requires --reviewed-json")
        with open_db(db) as conn: print("Scan-checked budget values:",import_reviewed_budget(conn,json.loads(Path(args.reviewed_json).read_text())))
    elif args.command=="normalize-archive":
        with open_db(db) as conn: normalize_inventory(conn); print("Archive URLs normalized")
    elif args.command=="import-intelligence":
        if not args.intelligence_json:parser.error("import-intelligence requires --intelligence-json")
        with open_db(db) as conn: print(import_evidence(conn,json.loads(Path(args.intelligence_json).read_text())))
    else: serve(db,args.port)
