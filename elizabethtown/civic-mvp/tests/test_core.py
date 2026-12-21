import unittest
from core import REGISTRY, discover, open_db, index_document, search, overview, trusted
from app import page
from assistant import validate_claims

class CivicTest(unittest.TestCase):
    def test_discovery_city(self):
        src=REGISTRY["sources"][0]
        html='<a href="/Documents/Minutes/MINUTES_2026-12-01.pdf?t=2">Minutes</a><a href="/Documents/Agenda/AGENDA_2026-12-01.pdf">Agenda</a><a href="https://evil.example/minutes.pdf">Minutes</a>'
        docs=list(discover(src,html))
        self.assertEqual([d["kind"] for d in docs],["minutes","agenda"])
        self.assertTrue(docs[0]["url"].endswith("?t=2"))
    def test_county(self):
        src=REGISTRY["sources"][2]
        docs=list(discover(src,'<a href="/AgendaCenter/ViewFile/Agenda/_12172026-289">Hardin County Fiscal Court Regular Voting Meeting</a><a href="/AgendaCenter/ViewFile/Minutes/_12172026-289">Minutes</a>'))
        self.assertEqual([d["kind"] for d in docs],["agenda","minutes"])
        src=REGISTRY["sources"][3]
        docs=list(discover(src,'<a href="/Archive.aspx?ADID=3410">Ethics ordinance</a><a href="/Archive.aspx?ADID=4">Budget first reading</a>'))
        self.assertEqual(docs[1]["status"],"draft/reading")
    def test_index_search_and_jurisdiction(self):
        conn=open_db(":memory:")
        a=list(discover(REGISTRY["sources"][0],'<a href="/Minutes/minutes_2026.pdf">Minutes</a>'))[0]
        b=list(discover(REGISTRY["sources"][3],'<a href="/Archive.aspx?ADID=3410">Ordinance</a>'))[0]
        self.assertTrue(index_document(conn,a,b"fixture1",[(1,"Synthetic zoning evidence.")]))
        self.assertFalse(index_document(conn,a,b"fixture1",[(1,"Synthetic zoning evidence.")]))
        self.assertTrue(index_document(conn,b,b"fixture2",[(2,"Synthetic zoning proposal.")]))
        self.assertEqual(len(search(conn,"zoning")),2)
        self.assertEqual(len(search(conn,"zoning","hardin")),1)
        self.assertEqual(search(conn,"zoning","hardin")[0]["page"],2)
        self.assertEqual(sum(r["records"] for r in overview(conn)),2)
        self.assertIn("Open original record",page(conn,{"q":["zoning"],"mode":["assistant"]}))
    def test_citation_validation(self):
        import json
        sources=[{"excerpt":"This is synthetic source evidence for testing."}]
        good={"claims":[{"claim":"Test synthesis","source":1,"quote":"synthetic source evidence"}]}
        self.assertEqual(validate_claims(json.dumps(good),sources)[0]["source"],1)
        good["claims"][0]["source"]=2
        with self.assertRaises(ValueError): validate_claims(json.dumps(good),sources)
    def test_catalog_is_not_document_evidence(self):
        from core import import_catalog,catalog_search
        import json
        from pathlib import Path
        conn=open_db(":memory:")
        items=json.loads((Path(__file__).resolve().parents[1]/"city_catalog.json").read_text())
        self.assertEqual(import_catalog(conn,items),45)
        self.assertTrue(catalog_search(conn,"data center","elizabethtown","ordinance"))
        self.assertEqual(search(conn,"data center","elizabethtown","ordinance"),[])
        self.assertIn("Catalog references (not full-text documents)",page(conn,{"q":["data center"],"jurisdiction":["elizabethtown"]}))
    def test_date_candidate_separation(self):
        from core import date_from_record,candidate_lines,ordinance_number
        self.assertEqual(date_from_record({"title":"Agenda","url":"https://hardincountyky.gov/AgendaCenter/ViewFile/Agenda/_12172026-289"}),"2026-12-17")
        self.assertEqual(ordinance_number({"kind":"ordinance","title":"346 Series 2025", "url":"https://hardincountyky.gov/Archive.aspx?ADID=35"}),"346-2025")
        kinds=[k for k,_ in candidate_lines("Motion to authorize.\n$1,000 for proposal.\nRoll call vote pending.")]
        self.assertEqual(kinds,["motion","financial_reference","vote"])
    def test_city_crawler_hold(self):
        from unittest.mock import patch
        import tempfile
        from core import refresh
        conn=open_db(":memory:")
        with tempfile.TemporaryDirectory() as folder,patch("core.fetch") as request:
            refresh(conn,folder,1,selected="city-meetings")
            request.assert_not_called()
            self.assertIn("Crawler hold",conn.execute("SELECT error FROM runs").fetchone()[0])
    def test_no_fake_data_and_escape(self):
        conn=open_db(":memory:")
        self.assertIn("No PDF records ingested yet",page(conn,{}))
        self.assertNotIn('<script>alert',page(conn,{"q":['<script>alert(1)</script>']}))
        self.assertFalse(trusted("https://hardincountyky.gov.evil.test/"))
        self.assertFalse(trusted("http://hardincountyky.gov/"))
if __name__=="__main__": unittest.main()
