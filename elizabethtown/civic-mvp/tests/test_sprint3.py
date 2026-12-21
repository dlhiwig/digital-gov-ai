import json
import unittest
from core import REGISTRY, open_db, discover, select_downloads, inventory_items, archive_search, search, index_document, record_year, canonical_url
from finance import document_kind, money_candidates, rebuild, snapshot
from gis import query_city, preview_url

class Sprint3(unittest.TestCase):
    def setUp(self):
        self.db=open_db(":memory:")
        self.source=next(s for s in REGISTRY["sources"] if s["id"]=="county-budgets")
        self.items=list(discover(self.source,'<a href="/Archive.aspx?ADID=1">001 Series 1978 - Fiscal Year Budget 1978-1979</a><a href="/Archive.aspx?ADID=2">003 Series 1978 - Amending Budget</a><a href="/Archive.aspx?ADID=3">323 Series 2020 | Amending Solid Waste Control</a>'))
    def tearDown(self):
        self.db.close()
    def test_archive_inventory_dedup_and_metadata(self):
        inventory_items(self.db,self.source,self.items)
        inventory_items(self.db,self.source,self.items)
        self.assertEqual(self.db.execute("SELECT count(*) FROM archive_inventory").fetchone()[0],3)
        self.assertEqual(len(archive_search(self.db,"1978","hardin")),2)
        self.assertEqual(len(search(self.db,"1978")),0)
        self.assertEqual(record_year(self.items[0]),1978)
        self.assertEqual(canonical_url("https://www.hardincountyky.gov/Archive.aspx?AMID=&Type=&ADID=1"),
                         canonical_url("https://hardincountyky.gov/Archive.aspx?ADID=1"))
    def test_stratified_selection(self):
        picked=select_downloads(self.items,set(),3,[1978,2020],"budget")
        self.assertEqual(picked,[self.items[0]])
    def test_finance_parsing(self):
        self.assertEqual(document_kind("Budget amendment"),"Budget amendment")
        self.assertEqual(document_kind("Budget first reading"),"Budget proposal / reading")
        self.assertEqual([x[3] for x in money_candidates("Total $1,234.56\n$3,000\n707,600.OO\n7O7,6(J(J.00\nnot monetary 7.21\nTotal 987.65","Budget amendment")],[123456,300000,98765])
    def test_evidence_dashboard_counts_not_sums(self):
        inventory_items(self.db,self.source,self.items)
        index_document(self.db,self.items[0],b"fixture",[(1,"Total appropriation $200.00")])
        self.assertEqual(rebuild(self.db),1)
        v=snapshot(self.db,"hardin",1978)
        self.assertEqual(v["documents"],1)
        self.assertEqual(v["archive_references"],2)
        self.assertEqual(v["rows"][0]["page"],1)
        self.assertIsNone(v["verified_actuals"])
        self.assertEqual(snapshot(self.db,"elizabethtown")["candidates"],0)
    def test_scan_checked_records_survive_rebuild(self):
        from finance import import_reviewed_budget
        import hashlib
        index_document(self.db,self.items[0],b"fixture",[(1,"Total appropriation $200.00")])
        payload=[dict(sha256=hashlib.sha256(b"fixture").hexdigest(),page=1,jurisdiction="hardin",fiscal_year="1978-79",fund="General Fund",amount_cents=20000,basis="Original budget appropriation",review="Synthetic test fixture")]
        import_reviewed_budget(self.db,payload)
        rebuild(self.db)
        self.assertEqual(snapshot(self.db,"hardin",1978)["reviewed"][0]["amount_cents"],20000)
        self.assertIsNone(snapshot(self.db,"hardin",1978)["verified_actuals"])
    def test_three_gis_layers_and_independent_failure(self):
        def fake(url,max_bytes):
            if "/0/query" in url:raise RuntimeError("unavailable")
            result={"features":[{"attributes":{"Zone":"TEST"}}]} if "/2/query" in url else {"features":[]}
            return json.dumps(result).encode(),"application/json",url
        rows=query_city(37.7,-85.8,fake)
        self.assertEqual([r["status"] for r in rows],["Match","No intersecting feature returned","Unavailable"])
        self.assertEqual(rows[0]["values"],["TEST"])
        self.assertIn("geometry=-85.8%2C37.7",rows[0]["source"])
        self.assertIn("/export?",preview_url(37.7,-85.8))
        with self.assertRaises(ValueError):query_city(float("nan"),0,fake)

if __name__=="__main__": unittest.main()
