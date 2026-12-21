"""Page-cited financial document inventory; extraction candidates are not accounting data."""
import re
from decimal import Decimal
from core import record_year

# Strict complete token: never repair OCR letters or partial malformed currency groups.
CURRENCY = re.compile(r"(?<![\w.,])(?:\$[ \t]*)?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?![\w.,])")
DOLLARS = re.compile(r"(?<![\w.,])\$[ \t]*(?:\d{1,3}(?:,\d{3})+|\d+)(?![\w.,])")

def document_kind(title):
    t=title.lower()
    if "budget" in t:
        if "amend" in t:return "Budget amendment"
        if re.search(r"first reading|1st reading|draft|proposed",t):return "Budget proposal / reading"
        return "Budget document (status not established)"
    if "audit" in t:return "Audit reference"
    if re.search(r"settlement|treasurer|cash balance|financial report",t):return "Financial report reference"
    if re.search(r"bond|tax rate|tax levy|appropriation|standing order|recurring expenses",t):return "Other financial document"
    return None

def money_candidates(text, category):
    for line_no, raw in enumerate(text.splitlines(),1):
        line=" ".join(raw.split())
        if not line:continue
        matches=list(CURRENCY.finditer(line))+list(DOLLARS.finditer(line))
        seen=set()
        for m in sorted(matches,key=lambda m:(m.start(),-m.end())):
            if m.start() in seen:continue
            seen.add(m.start())
            printed=m.group()
            # Standalone decimals are not necessarily currency. Require comma grouping,
            # explicit dollar sign, or financial context on the line.
            if "$" not in printed and "," not in printed and not re.search(r"budget|amount|fund|appropriat|revenue|expend|total|balance",line,re.I):
                continue
            if m.start()>0 and line[m.start()-1] in "-(":
                continue  # sign / accounting notation requires human interpretation
            try:
                cents=int(Decimal(printed.replace("$","").replace(",","").strip())*100)
            except Exception:continue
            if not 0<=cents<=9_000_000_000_000_000:continue
            yield line_no,m.start(),printed,cents,line[:450]

def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS financial_evidence (
      document_id INTEGER NOT NULL, page INTEGER NOT NULL, line_number INTEGER NOT NULL,
      char_offset INTEGER NOT NULL, printed_amount TEXT NOT NULL, amount_cents INTEGER NOT NULL,
      category TEXT NOT NULL, context TEXT NOT NULL, review TEXT NOT NULL,
      PRIMARY KEY(document_id,page,line_number,char_offset))""")

def ensure_reviewed_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS reviewed_budget (
      document_id INTEGER NOT NULL, page INTEGER NOT NULL, fiscal_year TEXT NOT NULL,
      fund TEXT NOT NULL, amount_cents INTEGER NOT NULL, basis TEXT NOT NULL,
      review TEXT NOT NULL, PRIMARY KEY(document_id,page,fiscal_year,fund,basis))""")

def import_reviewed_budget(conn,rows):
    """Ingest explicitly human/visually reviewed values, matched against source PDF hash."""
    ensure_reviewed_schema(conn)
    for row in rows:
        d=conn.execute("SELECT d.id FROM documents d JOIN pages p ON p.document_id=d.id WHERE d.sha256=? AND p.page=? AND d.jurisdiction=?",
                       (row["sha256"],row["page"],row["jurisdiction"])).fetchone()
        if not d:raise ValueError("Reviewed budget source page not present")
        if type(row["amount_cents"]) is not int or row["amount_cents"]<0 or row["basis"]!="Original budget appropriation":
            raise ValueError("Invalid amount or basis")
        conn.execute("INSERT OR REPLACE INTO reviewed_budget VALUES(?,?,?,?,?,?,?)",
                     (d["id"],row["page"],row["fiscal_year"],row["fund"],row["amount_cents"],row["basis"],row["review"]))
    conn.commit()
    return len(rows)

def rebuild(conn):
    ensure_schema(conn)
    conn.execute("DELETE FROM financial_evidence")
    for row in conn.execute("SELECT d.id,d.title,p.page,p.text FROM documents d JOIN pages p ON p.document_id=d.id"):
        category=document_kind(row["title"])
        if not category:continue
        for line,offset,printed,cents,context in money_candidates(row["text"],category):
            conn.execute("INSERT INTO financial_evidence VALUES(?,?,?,?,?,?,?,?,?)",
                         (row["id"],row["page"],line,offset,printed,cents,category,context,"Unverified extraction"))
    conn.commit()
    return conn.execute("SELECT count(*) FROM financial_evidence").fetchone()[0]

def snapshot(conn,jurisdiction="",year=None,limit=30):
    ensure_schema(conn)
    def permitted(r,source):
        y=record_year({"title":r["title"],"url":r["url"] if source=="documents" else r["source_url"],"kind":r["kind"]}) if source=="documents" else r["record_year"]
        return (not jurisdiction or r["jurisdiction"]==jurisdiction) and (year is None or y==year)
    docs=[dict(r) for r in conn.execute("SELECT * FROM documents") if document_kind(r["title"]) and permitted(r,"documents")]
    archive=[dict(r) for r in conn.execute("SELECT * FROM archive_inventory") if document_kind(r["title"]) and permitted(r,"archive")]
    categories={}
    for d in docs:
        k=document_kind(d["title"])
        categories[k]=categories.get(k,0)+1
    ensure_reviewed_schema(conn)
    ids={d["id"] for d in docs}
    reviewed=[dict(r) for r in conn.execute("""SELECT b.*,d.title,d.url,d.jurisdiction
      FROM reviewed_budget b JOIN documents d ON d.id=b.document_id ORDER BY fiscal_year,fund""") if r["document_id"] in ids]
    candidates=[dict(r) for r in conn.execute("""SELECT f.*,d.title,d.url,d.jurisdiction,p.method
        FROM financial_evidence f JOIN documents d ON d.id=f.document_id
        JOIN pages p ON p.document_id=f.document_id AND p.page=f.page
        ORDER BY d.id DESC,f.page,f.line_number,f.char_offset""") if r["document_id"] in ids]
    from intelligence import comparisons
    actuals=[r for r in comparisons(conn,jurisdiction,year) if r["metric"]=="Total disbursements"]
    return {"documents":len(docs),"archive_references":len(archive),"candidates":len(candidates),
            "categories":categories,"rows":candidates[:limit],"reviewed":reviewed,"verified_actuals":actuals or None}
