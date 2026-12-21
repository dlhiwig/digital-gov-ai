"""Reviewed audit comparisons and source-reported roadmap milestones, not live ledger data."""
from datetime import date
from decimal import Decimal
from core import JURISDICTIONS

BASIS="Regulatory basis / budgetary comparison"
METRICS={"Total receipts":1,"Total disbursements":-1,"Ending fund balance":1}

def ensure(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS audited_comparison (
      document_id INTEGER NOT NULL, page INTEGER NOT NULL, printed_page INTEGER NOT NULL,
      period_end TEXT NOT NULL, fund TEXT NOT NULL, metric TEXT NOT NULL, basis TEXT NOT NULL,
      original_cents INTEGER NOT NULL, final_cents INTEGER NOT NULL, actual_cents INTEGER NOT NULL,
      variance_cents INTEGER NOT NULL, review TEXT NOT NULL,
      PRIMARY KEY(document_id,page,period_end,fund,metric,basis));
    CREATE TABLE IF NOT EXISTS roadmap_milestones (
      document_id INTEGER NOT NULL,page INTEGER NOT NULL, milestone_id TEXT NOT NULL,
      sector TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, target TEXT NOT NULL,
      reported_cents INTEGER, amount_type TEXT, source_as_of TEXT NOT NULL, review TEXT NOT NULL,
      PRIMARY KEY(document_id,milestone_id));
    """)

def match_doc(conn,row,kind):
    doc=conn.execute("""SELECT d.id FROM documents d JOIN pages p ON p.document_id=d.id
        WHERE d.sha256=? AND d.jurisdiction=? AND d.kind=? AND p.page=?""",
        (row["sha256"],row["jurisdiction"],kind,row["page"])).fetchone()
    if not doc:raise ValueError("Matching source PDF and page required")
    return doc["id"]

def import_evidence(conn,payload):
    ensure(conn)
    counts={"comparisons":0,"milestones":0}
    with conn:
        for row in payload.get("comparisons",[]):
            doc=match_doc(conn,row,"audit")
            date.fromisoformat(row["period_end"])
            if row["basis"]!=BASIS or row["metric"] not in METRICS or not row["fund"].strip():
                raise ValueError("Unsupported basis, metric, or fund")
            vals=tuple(row[k] for k in ("original_cents","final_cents","actual_cents","variance_cents"))
            if any(type(v) is not int or abs(v)>9_000_000_000_000_000 for v in vals):
                raise ValueError("Signed integer cents required")
            if (vals[2]-vals[1])*METRICS[row["metric"]]!=vals[3]:
                raise ValueError("Variance does not reconcile to the reported amount")
            if row["metric"]!="Ending fund balance" and min(vals[:3])<0:
                raise ValueError("Negative receipt or disbursement total requires separate review")
            conn.execute("INSERT OR REPLACE INTO audited_comparison VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (doc,row["page"],row["printed_page"],row["period_end"],row["fund"],row["metric"],row["basis"],*vals,row["review"]))
            counts["comparisons"]+=1
        for row in payload.get("milestones",[]):
            doc=match_doc(conn,row,"plan")
            date.fromisoformat(row["source_as_of"])
            amt=row.get("reported_cents");kind=row.get("amount_type")
            if row["status"] not in ("Reported complete","Reported allocation","Published objective"):
                raise ValueError("Unsupported status; do not infer project completion")
            if (amt is None)!=(kind is None) or (amt is not None and (type(amt) is not int or amt<0 or kind not in ("Reported project cost","Reported allocation","Reported study cost"))):
                raise ValueError("Amount and labeled amount type must agree")
            conn.execute("INSERT OR REPLACE INTO roadmap_milestones VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (doc,row["page"],row["milestone_id"],row["sector"],row["title"],row["status"],row["target"],amt,kind,row["source_as_of"],row["review"]))
            counts["milestones"]+=1
    return counts

def comparisons(conn,jurisdiction="",year=None):
    ensure(conn)
    rows=[dict(r) for r in conn.execute("""SELECT a.*,d.jurisdiction,d.title,d.url,d.sha256
      FROM audited_comparison a JOIN documents d ON d.id=a.document_id ORDER BY period_end DESC,fund,metric""")
      if (not jurisdiction or r["jurisdiction"]==jurisdiction) and (year is None or int(r["period_end"][:4])==year)]
    for r in rows:
        r["execution_pct"]=str((Decimal(r["actual_cents"])*100/Decimal(r["final_cents"])).quantize(Decimal(".1"))) if r["metric"]=="Total disbursements" and r["final_cents"]>0 else None
    return rows

def milestones(conn):
    ensure(conn)
    return [dict(r) for r in conn.execute("""SELECT m.*,d.jurisdiction,d.title AS source_title,d.url,d.sha256
      FROM roadmap_milestones m JOIN documents d ON d.id=m.document_id ORDER BY sector,milestone_id""")]

def money(cents):
    if cents is None:return "Not stated"
    sign="−" if cents<0 else ""
    return f"{sign}${abs(cents)//100:,}.{abs(cents)%100:02}"
