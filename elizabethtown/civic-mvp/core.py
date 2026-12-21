"""Local-only civic records pipeline. No government-system credentials or writes."""
import datetime as dt
import hashlib
import html
import io
import json
import re
import sqlite3
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, unquote, urlencode
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).parent
REGISTRY = json.loads((ROOT / "sources.json").read_text())
HOSTS = {"elizabethtownky.org", "www.elizabethtownky.org", "hardincountyky.gov", "www.hardincountyky.gov", "gis.elizabethtownky.org"}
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

def fetch(url, max_bytes=MAX_BYTES):
    if not trusted(url):
        raise ValueError("URL outside source allowlist")
    with build_opener(SafeRedirect()).open(Request(url, headers={"User-Agent":USER_AGENT}), timeout=15) as r:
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
    return conn

def extract_pdf(data):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF")
    return [(i+1, page.extract_text() or "") for i,page in enumerate(reader.pages)]

def index_document(conn, item, data, pages):
    digest = hashlib.sha256(data).hexdigest()
    total = sum(len(t.strip()) for _,t in pages)
    review = "text extracted; unreviewed" if total else "OCR needed"
    result = conn.execute("""INSERT OR IGNORE INTO documents(jurisdiction,body,kind,title,status,url,source_id,sha256,retrieved_at,review) VALUES(?,?,?,?,?,?,?,?,?,?)""",
        tuple(item[key] for key in ("jurisdiction","body","kind","title","status","url","source_id")) + (digest,now(),review))
    if result.rowcount == 0:
        return False
    doc_id = result.lastrowid
    for page,text in pages:
        conn.execute("INSERT INTO pages VALUES(?,?,?)",(doc_id,page,text))
        if text.strip():
            conn.execute("INSERT INTO records_fts VALUES(?,?,?,?)",(doc_id,page,item["title"],text))
    conn.commit()
    return True

def manual_import(conn, data_dir, source_id, url, pdf_path, title, kind):
    """Import a lawfully obtained local PDF; never downloads or bypasses a source policy."""
    source = next((s for s in REGISTRY["sources"] if s["id"] == source_id), None)
    if not source or not trusted(url):
        raise ValueError("Known source and official HTTPS URL required")
    if (source["jurisdiction"] == "hardin") != ("hardincountyky.gov" in urlparse(url).hostname):
        raise ValueError("Source jurisdiction does not match the URL")
    if kind not in ({"agenda", "minutes"} if source["kind"]=="meetings" else {"ordinance"}):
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

def refresh(conn, data_dir, limit=10, delay=1.5, selected=None):
    """Local researcher runs refresh. Raw PDFs remain outside Git. Check robots; fail closed."""
    raw = Path(data_dir) / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    robots = {}
    def allowed(url):
        p = urlparse(url)
        host = p.hostname
        if host not in robots:
            try:
                body,_,_ = fetch(f"https://{host}/robots.txt", 1024*1024)
                rp = RobotFileParser()
                rp.parse(body.decode("utf-8","replace").splitlines())
                robots[host] = rp
            except Exception:
                robots[host] = None
        return robots[host] is not None and robots[host].can_fetch(USER_AGENT,url)
    for source in REGISTRY["sources"]:
        if selected and source["id"] != selected:
            continue
        discovered = indexed = 0
        errors = []
        try:
            if not allowed(source["url"]):
                raise ValueError("Robots unavailable or disallows collection; manual review needed")
            page,_,_ = fetch(source["url"])
            items = list(discover(source,page.decode("utf-8","replace")))
            discovered = len(items)
            for item in items[:limit]:
                time.sleep(max(delay,1.0))
                try:
                    if not allowed(item["url"]):
                        raise ValueError("Robots unavailable or disallows collection")
                    data,_,actual = fetch(item["url"])
                    if not data.startswith(b"%PDF-"):
                        raise ValueError("Not a PDF")
                    digest = hashlib.sha256(data).hexdigest()
                    (raw / (digest+".pdf")).write_bytes(data)
                    pages = extract_pdf(data)
                    indexed += int(index_document(conn,item,data,pages))
                except Exception as exc:
                    errors.append(f"{item['title']}: {str(exc)[:120]}")
        except Exception as exc:
            errors.append(str(exc)[:200])
        conn.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)",(source["id"],now(),discovered,indexed,"; ".join(errors[:5])))
        conn.commit()
        print(source["id"],"discovered",discovered,"newly indexed",indexed,"errors",len(errors))

def search(conn, q, jurisdiction="", kind="", limit=20):
    tokens = re.findall(r"[^\W_]+",q, re.UNICODE)[:10]
    if not tokens:
        return []
    match = " OR ".join('"' + t + '"' for t in tokens)
    sql = """SELECT d.*,f.page,snippet(records_fts,3,'[',']',' … ',28) AS excerpt FROM records_fts f JOIN documents d ON d.id=f.document_id WHERE records_fts MATCH ?"""
    args = [match]
    if jurisdiction in JURISDICTIONS:
        sql += " AND d.jurisdiction=?"
        args.append(jurisdiction)
    if kind in ("minutes","agenda","ordinance"):
        sql += " AND d.kind=?"
        args.append(kind)
    sql += " ORDER BY bm25(records_fts) LIMIT ?"
    args.append(min(limit,100))
    return [dict(row) for row in conn.execute(sql,args)]

def overview(conn):
    return [dict(row) for row in conn.execute("SELECT jurisdiction,kind,count(*) AS records, sum(review='OCR needed') AS ocr_needed FROM documents GROUP BY jurisdiction,kind")]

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
