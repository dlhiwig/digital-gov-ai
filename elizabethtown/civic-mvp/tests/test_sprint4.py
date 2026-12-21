import hashlib,json,unittest
from core import open_db,index_document,search,REGISTRY,refresh
from intelligence import import_evidence,comparisons,milestones,BASIS,money
from gis import query_boundaries
from app import page
from unittest.mock import patch
from tempfile import TemporaryDirectory

class Sprint4(unittest.TestCase):
    def setUp(self):
        self.db=open_db(":memory:")
        self.item=dict(jurisdiction="hardin",body="Fiscal Court",kind="audit",title="FY 2023 audit fixture",status="Test",url="https://www.auditor.ky.gov/fixture.pdf",source_id="state-hardin-audit")
        index_document(self.db,self.item,b"test-audit",[(1,"Test audited comparison figures")])
        self.row=dict(sha256=hashlib.sha256(b"test-audit").hexdigest(),jurisdiction="hardin",page=1,printed_page=1,
            period_end="2023-06-30",fund="General Fund",metric="Total disbursements",basis=BASIS,original_cents=80000,final_cents=100000,actual_cents=90000,variance_cents=10000,review="Synthetic test")
    def tearDown(self):
        self.db.close()
    def test_comparison_import_math_scope(self):
        import_evidence(self.db,{"comparisons":[self.row]})
        import_evidence(self.db,{"comparisons":[self.row]})
        self.assertEqual(len(comparisons(self.db,"hardin",2023)),1)
        self.assertEqual(comparisons(self.db,"hardin",2023)[0]["execution_pct"],"90.0")
        self.assertEqual(comparisons(self.db,"elizabethtown",2023),[])
        self.assertEqual(comparisons(self.db,"hardin",2024),[])
        self.assertEqual(len(search(self.db,"comparison","hardin","audit")),1)
        self.assertIn("$900.00",page(self.db,{"finance_j":["hardin"],"finance_year":["2023"]}))
        self.assertEqual(money(-101),"−$1.01")
    def test_no_incorrect_variance_or_wrong_source(self):
        with self.assertRaises(ValueError):import_evidence(self.db,{"comparisons":[dict(self.row,variance_cents=0)]})
        with self.assertRaises(ValueError):import_evidence(self.db,{"comparisons":[dict(self.row,page=99)]})
        self.assertEqual(comparisons(self.db),[])
    def test_roadmap_status_overlap_guard(self):
        item=dict(self.item,kind="plan",title="Roadmap fixture",url="https://www.hardincountyky.gov/fixture.pdf")
        index_document(self.db,item,b"test-plan",[(1,"Test target and allocation")])
        row=dict(sha256=hashlib.sha256(b"test-plan").hexdigest(),jurisdiction="hardin",page=1,milestone_id="P1",sector="Roads",title="Fixture objective",status="Published objective",target="2030",source_as_of="2026-12-20",review="Synthetic test")
        import_evidence(self.db,{"milestones":[row]})
        self.assertIsNone(milestones(self.db)[0]["reported_cents"])
        with self.assertRaises(ValueError):import_evidence(self.db,{"milestones":[dict(row,status="Complete")]})
    def test_county_holds_no_request(self):
        for source in ("city-meetings","county-treasurer-folder","county-settlement-folder","county-audits-folder"):
            with TemporaryDirectory() as d,patch("core.fetch") as f:
                refresh(self.db,d,selected=source)
                f.assert_not_called()
    def test_census_point_and_errors(self):
        def mock(url,n):
            if "/28/query?" in url:raise ValueError("service unavailable")
            assert "returnGeometry=false" in url and "NAME%2CGEOID" in url
            return json.dumps({"features":[{"attributes":{"NAME":"Hardin County","GEOID":"21093"}}]}).encode(),"application/json",url
        r=query_boundaries(37.7,-85.8,mock)
        self.assertEqual(r[0]["values"],["Hardin County (GEOID 21093)"])
        self.assertEqual(r[1]["status"],"Unavailable")
        with self.assertRaises(ValueError):query_boundaries(91,0,mock)

if __name__=="__main__":unittest.main()
