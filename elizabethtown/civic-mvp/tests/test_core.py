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
    def test_no_fake_data_and_escape(self):
        conn=open_db(":memory:")
        self.assertIn("No records ingested yet",page(conn,{}))
        self.assertNotIn('<script>alert',page(conn,{"q":['<script>alert(1)</script>']}))
        self.assertFalse(trusted("https://hardincountyky.gov.evil.test/"))
        self.assertFalse(trusted("http://hardincountyky.gov/"))
if __name__=="__main__": unittest.main()
