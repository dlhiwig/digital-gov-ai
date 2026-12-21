"""Local-only civic records pipeline. No government-system credentials or writes."""
import datetime as dt
import hashlib
import html
import io
import json
import re
import sqlite3
import subprocess
import tempfile
import shutil
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, unquote, urlencode, urlunparse, parse_qsl
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).parent
REGISTRY = json.loads((ROOT / "sources.json").read_text())
HOSTS = {"elizabethtownky.org", "www.elizabethtownky.org", "hardincountyky.gov", "www.hardincountyky.gov", "gis.elizabethtownky.org", "www.auditor.ky.gov", "auditor.ky.gov", "ky-hardincounty.civicplus.com", "tigerweb.geo.census.gov"}
JURISDICTIONS = {"elizabethtown": "City of Elizabethtown", "hardin": "Hardin County"}
MAX_BYTES = 30 * 1024 * 1024
USER_AGENT = "DigitalGovAI-CivicResearch/0.1"
def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def trusted(url):
    try:
        p = urlparse(url)
        return p.scheme == "https" and p.hostname in HOSTS and p.port in (None,443) and not p.username and not p.password
    except ValueError:
        return False

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted(newurl):
            raise ValueError("Redirect outside source allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(url, max_bytes=MAX_BYTES, guard=None):
    if not trusted(url):
        raise ValueError("URL outside source allowlist")
    class GuardedRedirect(SafeRedirect):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            redirected=super().redirect_request(req,fp,code,msg,headers,newurl)
            if guard is not None:
                guard(newurl)
            return redirected
    with build_opener(GuardedRedirect()).open(Request(url, headers={"User-Agent":USER_AGENT}), timeout=25) as r:
        data = r.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("Response too large")
        return data, r.headers.get_content_type(), r.geturl()

class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.href = None
        self.label = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []
    def handle_data(self, data):
        if self.href is not None:
            self.label.append(data)
    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.links.append((self.href, " ".join(" ".join(self.label).split())))
            self.href = None

def discover(source, page):
    """Only explicitly linked documents; never probe directories or guess document IDs."""
    parser = Anchors()
    parser.feed(page)
    seen = set()
    for href, title in parser.links:
        url = urljoin(source["url"], href).split("#")[0]
        if not trusted(url) or url in seen:
            continue
        parsed = urlparse(url)
        path = unquote(parsed.path).lower()
        county_archive = path.endswith("/archive.aspx") and bool(parse_qs(parsed.query).get("ADID"))
        pdf = path.endswith(".pdf") or "/agendacenter/viewfile/" in path or "/archivecenter/viewfile/item/" in path or county_archive or "/documentcenter/view/" in path
        if not pdf:
            continue
        text = (title + " " + path).lower()
        if source["kind"] == "meetings":
            if re.search(r"\bminutes?\b", title.lower()) or re.search(r"(?:/minutes/|/minutes_|minutes[ _-]?\d|/viewfile/minutes/)", path):
                kind = "minutes"
            elif "agenda" in text or "meeting" in text:
                kind = "agenda"
            else:
                continue
        else:
            if "not finalized" in title.lower():
                continue
            kind = "ordinance"
        status = "draft/reading" if re.search(r"draft|first reading|1st reading|not finalized", text) else ("signed (source label)" if "signed" in text else "unverified")
        filename = unquote(parsed.path.rsplit("/",1)[-1])
        label = title if title and title.lower() not in {"minutes","agenda","pdf","download"} else filename.replace("_"," ")
        seen.add(url)
        yield {"source_id":source["id"],"jurisdiction":source["jurisdiction"],"body":source["body"],"kind":kind,"title":label,"status":status,"url":url}

def open_db(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY, jurisdiction TEXT, body TEXT, kind TEXT, title TEXT, status TEXT, url TEXT, source_id TEXT, sha256 TEXT, retrieved_at TEXT, review TEXT DEFAULT 'unreviewed', UNIQUE(url,sha256));
    CREATE TABLE IF NOT EXISTS pages (document_id INTEGER, page INTEGER, text TEXT, PRIMARY KEY(document_id,page));
    CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(document_id UNINDEXED,page UNINDEXED,title,text);
    CREATE TABLE IF NOT EXISTS runs (source_id TEXT PRIMARY KEY,last_attempt TEXT,discovered INTEGER,indexed INTEGER,error TEXT);
    """)
    for col,definition in [("record_date","TEXT"),("record_number","TEXT")]:
        if col not in {r[1] for r in conn.execute("PRAGMA table_info(documents)")}:
            conn.execute(f"ALTER TABLE documents ADD COLUMN {col} {definition}")
    if "method" not in {r[1] for r in conn.execute("PRAGMA table_info(pages)")}:
        conn.execute("ALTER TABLE pages ADD COLUMN method TEXT DEFAULT 'legacy'")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS catalog (
      id TEXT PRIMARY KEY, jurisdiction TEXT NOT NULL, kind TEXT NOT NULL,
      title TEXT NOT NULL, record_date TEXT, record_number TEXT,
      source_url TEXT NOT NULL, evidence_locator TEXT, abstract TEXT,
      observed_at TEXT NOT NULL, coverage TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS catalog_scope ON catalog(jurisdiction,kind,record_date);
    CREATE TABLE IF NOT EXISTS archive_inventory (
      inventory_id TEXT PRIMARY KEY, jurisdiction TEXT NOT NULL, kind TEXT NOT NULL,
      title TEXT NOT NULL, record_year INTEGER, record_date TEXT, record_number TEXT,
      source_url TEXT NOT NULL, listing_url TEXT NOT NULL, source_label TEXT NOT NULL,
      observed_at TEXT NOT NULL, source_id TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS archive_year ON archive_inventory(jurisdiction,record_year);
    CREATE TABLE IF NOT EXISTS candidates (
      document_id INTEGER NOT NULL, page INTEGER NOT NULL, kind TEXT NOT NULL,
      evidence TEXT NOT NULL, review TEXT NOT NULL DEFAULT 'needs human review',
      UNIQUE(document_id,page,kind,evidence));
    """)
    return conn

def date_from_record(item):
    # Metadata inferred from title/URL only. Never infer enactment date from an agenda.
    value=unquote(item["title"]+" "+item["url"])
    for match in re.finditer(r"(?<!\d)((?:19|20)\d{2})[-_.](\d{2})[-_.](\d{2})(?!\d)",value):
        try: return dt.date(*map(int,match.groups())).isoformat()
        except ValueError: pass
    for match in re.finditer(r"/_(\d{2})(\d{2})((?:19|20)\d{2})-",value):
        try:
            m,d,y=map(int,match.groups()); return dt.date(y,m,d).isoformat()
        except ValueError: pass
    match=re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})/((?:19|20)\d{2}|\d{2})(?!\d)",value)
    if match:
        try:
            m,d,y=map(int,match.groups()); return dt.date(y+2000 if y<100 else y,m,d).isoformat()
        except ValueError: pass
    return None

def ordinance_number(item):
    if item["kind"] != "ordinance": return None
    value=unquote(item["title"]+" "+item["url"])
    match=re.search(r"(?i)\b(?:ord(?:inance)?[ _#.-]*)?(\d{1,4}(?:-\d+)?)[ _-]*(?:series[ _-]*)?((?:19|20)\d{2})\b",value)
    return match.group(1)+"-"+match.group(2) if match else None

def candidate_lines(text):
    """Conservative page-local evidence candidates, not verified decisions or spending."""
    patterns={"motion":r"\b(?:motion|moved|seconded)\b","vote":r"\b(?:roll call vote|voted|votes?|aye|nay|abstain)\b",
              "financial_reference":r"\$\s?\d[\d,]*(?:\.\d{2})?"}
    for line in text.splitlines():
        line=" ".join(line.split())
        if not line: continue
        for label,pat in patterns.items():
            if re.search(pat,line,re.I):
                yield label,line[:500]

def extract_pdf(data, ocr=True, max_ocr_pages=15):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF")
    pages=[]
    can_ocr=ocr and shutil.which("pdftoppm") and shutil.which("tesseract")
    used=0
    with tempfile.TemporaryDirectory() as temp:
        pdf=Path(temp)/"source.pdf"
        if can_ocr: pdf.write_bytes(data)
        for i,page in enumerate(reader.pages,1):
            try: native=page.extract_text() or ""
            except Exception: native=""
            method="native" if len(native.strip())>=40 else "OCR needed"
            if method=="OCR needed" and can_ocr and used<max_ocr_pages:
                used+=1
                try:
                    prefix=Path(temp)/"page"
                    subprocess.run(["pdftoppm","-f",str(i),"-l",str(i),"-r","180","-singlefile","-png",str(pdf),str(prefix)],check=True,timeout=30,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    proc=subprocess.run(["tesseract",str(prefix)+".png","stdout","-l","eng"],check=True,timeout=30,capture_output=True,text=True,encoding="utf-8",errors="replace")
                    if len(proc.stdout.strip())>len(native.strip()):
                        native=proc.stdout; method="OCR (unreviewed)"
                except (OSError,subprocess.SubprocessError): pass
            pages.append((i,native,method))
    return pages

def index_document(conn, item, data, pages):
    digest = hashlib.sha256(data).hexdigest()
    normalized=[(row[0],row[1],row[2] if len(row)>2 else ("native" if row[1].strip() else "OCR needed")) for row in pages]
    missing=sum(method=="OCR needed" for _,_,method in normalized)
    review=("OCR needed" if missing==len(normalized) else ("partial text; OCR needed" if missing else "text extracted; unreviewed"))
    result = conn.execute("""INSERT OR IGNORE INTO documents(jurisdiction,body,kind,title,status,url,source_id,sha256,retrieved_at,review,record_date,record_number) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        tuple(item[key] for key in ("jurisdiction","body","kind","title","status","url","source_id")) + (digest,now(),review,date_from_record(item),ordinance_number(item)))
    if result.rowcount == 0:
        return False
    doc_id = result.lastrowid
    for page,text,method in normalized:
        conn.execute("INSERT INTO pages(document_id,page,text,method) VALUES(?,?,?,?)",(doc_id,page,text,method))
        if text.strip():
            conn.execute("INSERT INTO records_fts VALUES(?,?,?,?)",(doc_id,page,item["title"],text))
            for kind,evidence in candidate_lines(text):
                conn.execute("INSERT OR IGNORE INTO candidates(document_id,page,kind,evidence) VALUES(?,?,?,?)",(doc_id,page,kind,evidence))
    conn.commit()
    return True

def import_catalog(conn, records):
    """Source-backed metadata only. Catalog abstracts never enter full-text document FTS."""
    count=0
    for item in records:
        if item["jurisdiction"] not in JURISDICTIONS or item["kind"] not in {"minutes","agenda","ordinance","resolution"} or not trusted(item["source_url"]):
            raise ValueError("Invalid official-source catalog item")
        if item["jurisdiction"]=="elizabethtown" and "hardincountyky.gov" in urlparse(item["source_url"]).hostname:
            raise ValueError("Catalog jurisdiction mismatch")
        if item["jurisdiction"]=="hardin" and "elizabethtownky.org" in urlparse(item["source_url"]).hostname:
            raise ValueError("Catalog jurisdiction mismatch")
        fields=["id","jurisdiction","kind","title","record_date","record_number","source_url","evidence_locator","abstract","observed_at","coverage"]
        conn.execute("INSERT OR REPLACE INTO catalog VALUES("+",".join("?" for _ in fields)+")",tuple(item.get(f) for f in fields));count+=1
    conn.commit();return count

def catalog_search(conn,q,jurisdiction="",kind="",limit=30):
    tokens=re.findall(r"[^\W_]+",q,re.UNICODE)[:8]
    if not tokens:return []
    where=["("+" OR ".join("(title || ' ' || coalesce(abstract,'') || ' ' || coalesce(record_date,'') || ' ' || coalesce(record_number,'')) LIKE ?" for _ in tokens)+")"]
    args=["%"+t+"%" for t in tokens]
    if jurisdiction in JURISDICTIONS:where.append("jurisdiction=?");args.append(jurisdiction)
    if kind in ("minutes","agenda","ordinance","resolution"):where.append("kind=?");args.append(kind)
    return [dict(r) for r in conn.execute("SELECT * FROM catalog WHERE "+" AND ".join(where)+" ORDER BY record_date DESC,record_number DESC LIMIT ?",args+[limit])]

def manual_import(conn, data_dir, source_id, url, pdf_path, title, kind):
    """Import a lawfully obtained local PDF; never downloads or bypasses a source policy."""
    source = next((s for s in REGISTRY["sources"] if s["id"] == source_id), None)
    if not source or not trusted(url):
        raise ValueError("Known source and official HTTPS URL required")
    if urlparse(url).hostname != urlparse(source["url"]).hostname and urlparse(url).hostname.removeprefix("www.") != urlparse(source["url"]).hostname.removeprefix("www."):
        raise ValueError("Source jurisdiction does not match the URL")
    if kind not in ({"agenda", "minutes"} if source["kind"]=="meetings" else ({source["kind"]} if source["kind"] in {"audit","plan","financial"} else {"ordinance"})):
        raise ValueError("Document kind does not match source")
    path=Path(pdf_path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("PDF too large")
    data=path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Not a PDF")
    raw=Path(data_dir)/"raw"; raw.mkdir(parents=True,exist_ok=True)
    (raw/(hashlib.sha256(data).hexdigest()+".pdf")).write_bytes(data)
    item={"source_id":source_id,"jurisdiction":source["jurisdiction"],"body":source["body"],"kind":kind,"title":title,"status":"unverified (manual import)","url":url}
    return index_document(conn,item,data,extract_pdf(data))

class CrawlPolicy:
    """Honors robots, crawl-delay, redirects, and serial pacing across www aliases."""
    def __init__(self, delay=10):
        self.delay=max(delay,10)
        self.robots={}
        self.last={}
    def pace(self,url,delay=None):
        h=urlparse(url).hostname.removeprefix("www.")
        required=max(self.delay,delay or 0)
        if h in self.last:time.sleep(max(0,required-(time.monotonic()-self.last[h])))
        self.last[h]=time.monotonic()
    def policy(self,url):
        p=urlparse(url);host=p.hostname
        if host not in self.robots:
            try:
                robots_url=f"https://{host}/robots.txt"
                self.pace(robots_url)
                body,typ,actual=fetch(robots_url,1024*1024)
                if typ!="text/plain" or "user-agent" not in body.decode("utf-8","replace").lower():
                    raise ValueError("Unexpected robots response")
                rp=RobotFileParser();rp.parse(body.decode("utf-8","replace").splitlines());self.robots[host]=rp
            except Exception:self.robots[host]=None
        return self.robots[host]
    def guard(self,url):
        rp=self.policy(url)
        if rp is None or not rp.can_fetch(USER_AGENT,url):
            raise ValueError("Robots unavailable or disallows collection; manual review needed")
        self.pace(url,rp.crawl_delay(USER_AGENT))
    def get(self,url):
        self.guard(url)
        return fetch(url,guard=self.guard)

def record_year(item):
    date=date_from_record(item)
    if date:return int(date[:4])
    number=ordinance_number(item)
    if number:return int(number.rsplit("-",1)[-1])
    match=re.search(r"(?i)\b(?:series|FY)\s+((?:19|20)\d{2})\b",item["title"])
    return int(match.group(1)) if match else None

def canonical_url(url):
    p=urlparse(url)
    host=p.netloc.lower().removeprefix("www.")
    params=parse_qsl(p.query,keep_blank_values=True)
    # Archive listings use the same ADID with or without empty AMID/Type placeholders.
    if host=="hardincountyky.gov" and p.path.lower()=="/archive.aspx" and any(k=="ADID" and v for k,v in params):
        params=[(k,v) for k,v in params if not (k in ("AMID","Type") and v=="")]
    return urlunparse((p.scheme,host,p.path,"",urlencode(sorted(params)),""))

def normalize_inventory(conn):
    """Collapse known equivalent archive links without deleting underlying documents."""
    rows=list(conn.execute("SELECT * FROM archive_inventory ORDER BY rowid"))
    for row in rows:
        key=hashlib.sha256(canonical_url(row["source_url"]).encode()).hexdigest()
        if key!=row["inventory_id"]:
            conn.execute("UPDATE OR IGNORE archive_inventory SET inventory_id=? WHERE inventory_id=?",(key,row["inventory_id"]))
            conn.execute("DELETE FROM archive_inventory WHERE inventory_id=?",(row["inventory_id"],))
    conn.commit()

def inventory_items(conn, source, items):
    for item in items:
        key=hashlib.sha256(canonical_url(item["url"]).encode()).hexdigest()
        conn.execute("""INSERT INTO archive_inventory VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(inventory_id) DO UPDATE SET observed_at=excluded.observed_at""",
          (key,item["jurisdiction"],item["kind"],item["title"],record_year(item),date_from_record(item),
          ordinance_number(item),item["url"],source["url"],item["status"],now(),source["id"]))
    conn.commit()

def select_downloads(items, known, limit, target_years=None, prefer="any"):
    available=[i for i in items if canonical_url(i["url"]) not in known]
    if not target_years:return available[:limit]
    chosen=[]
    def score(item):
        t=item["title"].lower()
        if prefer=="budget":
            return (0 if "fiscal year budget" in t and not any(w in t for w in ("amend","reading","draft")) else 1,
                    0 if "budget" in t else 1)
        if prefer=="nonbudget":return (1 if "budget" in t else 0,)
        return (0,)
    for year in target_years:
        group=sorted((i for i in available if record_year(i)==year and (prefer!="budget" or "budget" in i["title"].lower())),key=score)
        if group and len(chosen)<limit:chosen.append(group[0])
    return chosen

def refresh(conn, data_dir, limit=10, delay=10, selected=None, target_years=None, prefer="any", catalog_only=False):
    """Robots-aware serial collection with date-stratified historical sampling."""
    raw=Path(data_dir)/"raw";raw.mkdir(parents=True,exist_ok=True)
    policy=CrawlPolicy(delay)
    normalize_inventory(conn)
    for source in REGISTRY["sources"]:
        if selected and source["id"] != selected:continue
        discovered=indexed=0;errors=[]
        if source.get("automated") is False:
            conn.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",(source["id"],now(),0,0,source["hold_reason"]))
            conn.commit();print(source["id"],"on collection hold; no network request",flush=True);continue
        try:
            if source.get("direct_pdf"):
                items=[{"source_id":source["id"],"jurisdiction":source["jurisdiction"],"body":source["body"],"kind":source["kind"],"title":source["title"],"status":"Official source document; interpretation unreviewed","url":source["url"]}]
            else:
                page,_,_=policy.get(source["url"])
                items=list(discover(source,page.decode("utf-8","replace")))
            discovered=len(items)
            inventory_items(conn,source,items)
            known={canonical_url(r[0]) for r in conn.execute("SELECT url FROM documents")}
            chosen=[] if catalog_only else select_downloads(items,known,limit,target_years,prefer)
            years_available=sorted({record_year(i) for i in items if record_year(i) is not None})
            print(source["id"],"discovered",discovered,"inferred years",years_available,"selected",[(record_year(i),i["title"]) for i in chosen],flush=True)
            for item in chosen:
                try:
                    data,_,actual=policy.get(item["url"])
                    if not data.startswith(b"%PDF-"):raise ValueError("Not a PDF")
                    digest=hashlib.sha256(data).hexdigest();(raw/(digest+".pdf")).write_bytes(data)
                    pages=extract_pdf(data)
                    indexed+=int(index_document(conn,item,data,pages))
                    print(source["id"],"indexed",item["title"],len(pages),"pages",flush=True)
                except Exception as exc:
                    errors.append(f"{item['title']}: {str(exc)[:120]}")
        except Exception as exc: errors.append(str(exc)[:200])
        conn.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",(source["id"],now(),discovered,indexed,"; ".join(errors[:5])))
        conn.commit()
        print(source["id"],"discovered",discovered,"newly indexed",indexed,"errors",len(errors),flush=True)

def search(conn, q, jurisdiction="", kind="", limit=20):
    tokens = [t for t in re.findall(r"[^\W_]+",q, re.UNICODE) if t.lower() not in {"the","a","an","to","for","of","in","and","is","are","what","when","where","does","did","how","was","were","on","with","from","about"}][:10]
    if not tokens:
        return []
    match = " OR ".join('"' + t + '"' for t in tokens)
    sql = """SELECT d.*,f.page,p.method,snippet(records_fts,3,'[',']',' … ',28) AS excerpt FROM records_fts f JOIN documents d ON d.id=f.document_id JOIN pages p ON p.document_id=d.id AND p.page=f.page WHERE records_fts MATCH ?"""
    args = [match]
    if jurisdiction in JURISDICTIONS:
        sql += " AND d.jurisdiction=?"
        args.append(jurisdiction)
    if kind in ("minutes","agenda","ordinance","audit","plan","financial"):
        sql += " AND d.kind=?"
        args.append(kind)
    sql += " ORDER BY bm25(records_fts) LIMIT ?"
    args.append(min(limit,100))
    return [dict(row) for row in conn.execute(sql,args)]

def overview(conn):
    return [dict(row) for row in conn.execute("SELECT jurisdiction,kind,count(*) AS records, sum(review LIKE '%OCR needed%') AS ocr_needed FROM documents GROUP BY jurisdiction,kind")]

def zone_query(lat,lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid latitude/longitude")
    query = urlencode({"f":"json","geometry":f"{lon},{lat}","geometryType":"esriGeometryPoint","inSR":4326,"spatialRel":"esriSpatialRelIntersects","outFields":"Zone","returnGeometry":"false"})
    url = REGISTRY["zone_layer"] + "/query?" + query
    data,_,_ = fetch(url,2*1024*1024)
    result = json.loads(data)
    if result.get("error"):
        raise ValueError("City GIS service returned an error")
    return [str(f["attributes"]["Zone"]) for f in result.get("features",[]) if f.get("attributes",{}).get("Zone")],url

def archive_search(conn,q,jurisdiction="",kind="",limit=50):
    tokens=re.findall(r"[^\W_]+",q,re.UNICODE)[:8]
    where=[];args=[]
    if tokens:
        where.append("("+" OR ".join("(title || ' ' || coalesce(record_year,'') || ' ' || coalesce(record_number,'')) LIKE ?" for _ in tokens)+")")
        args.extend("%"+t+"%" for t in tokens)
    if jurisdiction in JURISDICTIONS:where.append("jurisdiction=?");args.append(jurisdiction)
    if kind in ("minutes","agenda","ordinance","audit","plan","financial"):where.append("kind=?");args.append(kind)
    sql="SELECT * FROM archive_inventory"+(" WHERE "+" AND ".join(where) if where else "")+" ORDER BY record_year DESC,title LIMIT ?"
    return [dict(r) for r in conn.execute(sql,args+[min(limit,100)])]
