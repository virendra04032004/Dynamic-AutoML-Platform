import io
import time
import unittest

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app, sessions, datasets, jobs, lock
from app.data import load_table, export_csv, profile
from app.samples import sample_frame
from app.engine import prepare

class TestAPI(unittest.TestCase):
    def setUp(self):
        with lock:
            sessions.clear(); datasets.clear(); jobs.clear()
        self.client=TestClient(app)
        self.headers={"X-Workspace":self.client.post("/api/session").json()["token"]}

    def open_sample(self,key):
        r=self.client.post("/api/samples/"+key,headers=self.headers)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def train(self,d,task,target,fields):
        r=self.client.post("/api/jobs",headers=self.headers,json={"dataset_id":d["id"],"task":task,"target":target,"fields":fields})
        self.assertEqual(r.status_code,202,r.text)
        key=r.json()["id"]
        for _ in range(100):
            j=self.client.get("/api/jobs/"+key,headers=self.headers).json()
            if j["status"] in {"completed","failed"}:break
            time.sleep(.1)
        self.assertEqual(j["status"],"completed",j)
        return j

    def test_regression_end_to_end(self):
        d=self.open_sample("bakery")
        self.assertEqual(d["profile"]["rows"],240)
        j=self.train(d,"regression","completion_hours",["items","workers","complexity","rush_order"])
        self.assertIn("mae",j["summary"]["metrics"])
        self.assertGreaterEqual(len(j["summary"]["candidates"]),6)
        self.assertEqual(j["summary"]["evaluation"]["folds"],3)
        self.assertIn("baseline_score",j["summary"]["evaluation"])
        values={s["name"]:s["default"] for s in j["summary"]["schema"]}
        r=self.client.post("/api/jobs/"+j["id"]+"/predict",headers=self.headers,json={"values":values})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIsInstance(r.json()["value"],float)
        r=self.client.post("/api/jobs/"+j["id"]+"/predict",headers=self.headers,json={"values":{"items":1}})
        self.assertEqual(r.status_code,422)
        values["items"]=10000
        self.assertTrue(self.client.post("/api/jobs/"+j["id"]+"/predict",headers=self.headers,json={"values":values}).json()["warnings"])

    def test_classification_end_to_end(self):
        d=self.open_sample("subscription")
        j=self.train(d,"classification","renewed",["months_subscribed","monthly_visits","support_requests","plan"])
        self.assertIn("balanced_accuracy",j["summary"]["metrics"])
        values={s["name"]:s["default"] for s in j["summary"]["schema"]}
        response=self.client.post("/api/jobs/"+j["id"]+"/predict",headers=self.headers,json={"values":values})
        self.assertIn(response.json()["value"],["yes","no"])

    def test_isolation(self):
        d=self.open_sample("survey")
        other={"X-Workspace":self.client.post("/api/session").json()["token"]}
        self.assertEqual(self.client.get("/api/datasets/"+d["id"],headers=other).status_code,404)
        self.assertEqual(self.client.get("/api/datasets/"+d["id"]).status_code,401)

    def test_csv_upload_profile_and_export(self):
        r=self.client.post("/api/datasets",headers=self.headers,files={"file":("example.csv",b"item,count\napple,3\napple,3\norange,\n","text/csv")})
        self.assertEqual(r.status_code,200,r.text)
        d=r.json()
        self.assertEqual(d["profile"]["missing"],1)
        self.assertEqual(d["profile"]["duplicates"],1)
        csv=self.client.get("/api/datasets/"+d["id"]+"/export?deduplicate=true",headers=self.headers).text
        self.assertEqual(len(pd.read_csv(io.StringIO(csv))),2)

    def test_xlsx(self):
        b=io.BytesIO();pd.DataFrame({"a":[1,2],"b":["x","y"]}).to_excel(b,index=False)
        r=self.client.post("/api/datasets",headers=self.headers,files={"file":("test.xlsx",b.getvalue())})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["profile"]["rows"],2)

    def test_validation(self):
        for name,content in [("bad.exe",b"hello"),("empty.csv",b""),("broken.xlsx",b"bad"),("big.csv",b"a\n"+b"1\n"*10001)]:
            r=self.client.post("/api/datasets",headers=self.headers,files={"file":(name,content)})
            self.assertEqual(r.status_code,422,(name,r.text))
        d=self.open_sample("bakery")
        r=self.client.post("/api/jobs",headers=self.headers,json={"dataset_id":d["id"],"target":"completion_hours","task":"regression","fields":["completion_hours"]})
        self.assertEqual(r.status_code,422)

    def test_formula_export(self):
        out=export_csv(pd.DataFrame({"note":["=1+1","ordinary"]}))
        self.assertIn("'=1+1",out)

if __name__=="__main__": unittest.main()
