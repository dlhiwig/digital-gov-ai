"""Run a local prototype. It is not a public production server."""
import argparse
import json
from html import escape as e
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from assistant import generate
from core import REGISTRY, JURISDICTIONS, open_db, search, overview, refresh, zone_query, manual_import, import_catalog, catalog_search

CSS = """
:root{font-family:system-ui,sans-serif;color:#162b35;background:#f2f6f5;line-height:1.55}*{box-sizing:border-box}body{margin:0}a{color:#005b53;text-underline-offset:3px}a:focus,button:focus,input:focus,select:focus{outline:3px solid #e9aa2a;outline-offset:3px}header{background:#183b4b;color:#fff;padding:2.1rem max(1.2rem,calc((100% - 1050px)/2))}header h1{margin:0;font-size:clamp(1.8rem,4vw,3rem)}header p{max-width:760px;margin:.6rem 0}nav{display:flex;flex-wrap:wrap;gap:.8rem;margin:1rem 0 0}nav a{color:#fff}main{max-width:1050px;margin:auto;padding:1.3rem}h2{margin-top:0}section{background:#fff;border:1px solid #d3dfdc;border-radius:12px;padding:1.3rem;margin-bottom:1.2rem}label{display:block;font-weight:650;margin-top:.6rem}input,select,button{font:inherit;border:1px solid #819795;border-radius:7px;padding:.65rem}input,select{width:100%;background:white;color:#172b35}button{background:#17645b;color:white;border:none;margin-top:1rem;cursor:pointer}button:hover{background:#104b44}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}.tile{border:1px solid #d3dfdc;border-radius:9px;padding:1rem}.number{font-size:2.2rem;font-weight:700;line-height:1.1}.muted{color:#435d63;font-size:.92rem}.alert{border-left:4px solid #d49c35;padding:.75rem;background:#fff6de}.record{border-top:1px solid #d3dfdc;padding:1rem 0;overflow-wrap:anywhere}footer{padding:1rem;text-align:center;color:#435d63}.skip{position:absolute;left:-999px}.skip:focus{left:1rem;top:.3rem;background:white;padding:1rem;z-index:10}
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
            codes,source = zone_query(float(p("lat")),float(p("lon")))
            zone_result = f'<p class="alert">City base zone at submitted coordinates: {e(", ".join(codes) if codes else "No matching city zone")}. Not a parcel or zoning determination. <a href="{e(source,quote=True)}">Source query</a></p>'
        except Exception:
            zone_result = '<p class="alert">City zoning lookup unavailable or invalid. Use the official GIS map below.</p>'
    services = "".join(f'<div class="tile"><span class="muted">{e(JURISDICTIONS[item["jurisdiction"]])}</span><br><a href="{e(item["url"],quote=True)}">{e(item["title"])}</a></div>' for item in REGISTRY["services"])
    summaries = "".join(f'<div class="tile"><strong>{e(JURISDICTIONS[r["jurisdiction"]])} · {e(r["kind"])}</strong><p>{r["records"]} versions; {r["ocr_needed"]} need OCR.</p></div>' for r in data)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Elizabethtown & Hardin Civic Research</title><style>{CSS}</style></head><body><a class="skip" href="#main">Skip to main content</a><header><h1>Elizabethtown & Hardin Civic Research</h1><p>Independent, local prototype for public records and civic information. Not an official city or county service.</p><nav aria-label="Primary navigation"><a href="#cop">Overview</a><a href="#records">Records & assistant</a><a href="#gis">GIS & zoning</a><a href="#services">Public services</a><a href="#sources">Sources</a></nav></header><main id="main"><section id="cop"><h2>Municipal common operating picture</h2><p>Coverage reflects the local indexed corpus, not total government activity.</p><div class="grid"><div class="tile"><div class="number">{total}</div><strong>Combined indexed versions</strong></div>{counts}</div><div class="grid"><div class="tile"><div class="number">{catalog_count}</div><strong>Catalog references</strong><p class="muted">Separate from downloaded PDFs</p></div><div class="tile"><div class="number">{candidate_count}</div><strong>Evidence candidates for human review</strong><p class="muted">Not validated motions, votes, or expenditures</p></div>{summaries}</div></section><section id="records"><h2>Public records and cited assistant</h2><form method="get" action="/#records"><label for="q">Search or ask a question</label><input id="q" name="q" required value="{e(q,quote=True)}" placeholder="Example: zoning amendment"><div class="grid"><div><label for="jurisdiction">Jurisdiction</label><select id="jurisdiction" name="jurisdiction">{jurisdiction_options(j)}</select></div><div><label for="kind">Record type</label><select id="kind" name="kind">{''.join(option(a,b,k) for a,b in [("","All types"),("minutes","Minutes"),("agenda","Agendas"),("ordinance","Ordinances")])}</select></div><div><label for="mode">Mode</label><select id="mode" name="mode">{option("search","Records search",mode)}{option("assistant","Cited research assistant",mode)}</select></div></div><button>Find evidence</button></form>{results}</section><section id="gis"><h2>GIS and zoning</h2><p>City base zoning is available for a coordinate lookup. County data must be reviewed through its official GIS; overlays and parcel determinations are not implemented.</p><form method="get" action="/#gis"><div class="grid"><div><label for="lat">Latitude (decimal degrees)</label><input type="number" id="lat" name="lat" step="any" min="-90" max="90" required></div><div><label for="lon">Longitude (decimal degrees)</label><input type="number" id="lon" name="lon" step="any" min="-180" max="180" required></div></div><button>Lookup city base zone</button></form>{zone_result}<p><a href="https://gis.elizabethtownky.org/apps/infomap/index.html?webmap=e1019a7f760a43babd7d51560a898320">Official city zoning map</a> · <a href="https://www.hardincountyky.gov/336/Geographic-Information-Systems-GIS">Official county GIS</a></p></section><section id="services"><h2>Public services directory</h2><p>Continue to the responsible government website for official services and applications.</p><div class="grid">{services}</div></section><section id="sources"><h2>Source coverage and refresh status</h2><div class="grid">{source_html}</div></section></main><footer>Digital Gov AI · Public-data research prototype · No official affiliation</footer></body></html>"""

def serve(db,port):
    class Handler(BaseHTTPRequestHandler):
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
    parser.add_argument("command",choices=["refresh","serve","import-pdf","import-catalog"])
    parser.add_argument("--data",default=".civic-data")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--limit-per-source",type=int,default=10)
    parser.add_argument("--source", choices=[s["id"] for s in REGISTRY["sources"]])
    parser.add_argument("--pdf")
    parser.add_argument("--catalog",default=str(Path(__file__).parent/"city_catalog.json"))
    parser.add_argument("--url")
    parser.add_argument("--title")
    parser.add_argument("--kind", choices=["minutes","agenda","ordinance"])
    args=parser.parse_args()
    data=Path(args.data); data.mkdir(parents=True,exist_ok=True)
    db=data/"records.sqlite"
    if args.command=="refresh":
        with open_db(db) as conn: refresh(conn,data,max(1,min(args.limit_per_source,100)),selected=args.source)
    elif args.command=="import-pdf":
        if not all([args.source,args.pdf,args.url,args.title,args.kind]):
            parser.error("import-pdf requires --source --pdf --url --title --kind")
        with open_db(db) as conn: print("Indexed new version:",manual_import(conn,data,args.source,args.url,args.pdf,args.title,args.kind))
    elif args.command=="import-catalog":
        with open_db(db) as conn: print("Catalog references imported:",import_catalog(conn,json.loads(Path(args.catalog).read_text())))
    else: serve(db,args.port)
