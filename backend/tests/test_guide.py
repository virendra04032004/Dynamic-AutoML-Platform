"""Guide decisions, local-only behavior, opt-in metadata boundary and fallback."""
import json
import os
import unittest
from unittest.mock import patch

import httpx
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app import guide
from app.main import app, sessions, jobs, datasets, lock
from app.samples import sample_frame

SETTINGS={"FORMA_AI_BASE_URL":"https://example.test/v1","FORMA_AI_API_KEY":"fake-test-secret","FORMA_AI_MODEL":"test-model"}


class TestGuide(unittest.TestCase):
    def setUp(self):
        with lock: sessions.clear();jobs.clear();datasets.clear()
        guide._REMOTE_HISTORY.clear()
        self.client=TestClient(app)
        self.headers={"X-Workspace":self.client.post("/api/session").json()["token"]}

    def upload(self,frame):
        r=self.client.post("/api/datasets",headers=self.headers,files={"file":("private-name.csv",frame.to_csv(index=False),"text/csv")})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["id"]

    def setup_guide(self,key,idea="",intent="auto",external=False):
        r=self.client.post(f"/api/datasets/{key}/guide",headers=self.headers,json={"idea":idea,"intent":intent,"external":external})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_idea_templates_and_unsupported_idea(self):
        for idea,task,target in [
            ("Estimate how long a bakery order takes","regression","completion_hours"),
            ("Predict if a customer will renew","classification","renewed"),
            ("Estimate how many people will attend an event","regression","attendee_count"),
        ]:
            r=self.client.post("/api/guide/idea",json={"idea":idea}).json()
            self.assertEqual((r["task"],r["outcome"]),(task,target))
            self.assertEqual(sum(f["role"]=="outcome" for f in r["columns"]),1)
            self.assertTrue(all("name" in f and "description" in f for f in r["columns"]))
        r=self.client.post("/api/guide/idea",json={"idea":"Help me with my records"}).json()
        self.assertFalse(r["matched"])
        self.assertEqual(r["columns"],[])

    def test_offline_nonlast_outcome_ids_and_late_fields_excluded(self):
        n=80
        frame=pd.DataFrame({"duration":np.arange(n)*2.2,"items":np.arange(n),"record_id":np.arange(n)+2000,"final_charge":np.arange(n)*3,"constant":1})
        key=self.upload(frame)
        with patch.dict(os.environ,SETTINGS),patch("app.guide.request_selection",side_effect=AssertionError("offline must not call provider")):
            r=self.setup_guide(key,"Estimate duration from items","regression")
        self.assertEqual(r["source"],"local")
        self.assertEqual(r["suggestion"]["target"],"duration")
        self.assertEqual(r["suggestion"]["fields"],["items"])
        self.assertEqual({f["name"] for f in r["suggestion"]["excluded"]},{"record_id","final_charge","constant"})

    def test_ambiguous_and_ineligible_do_not_invent_targets(self):
        key=self.upload(pd.DataFrame({"a":np.arange(80),"b":np.arange(80)*2,"c":np.arange(80)*3}))
        r=self.setup_guide(key,"Help me decide","regression")
        self.assertIsNone(r["suggestion"])
        self.assertEqual({x["name"] for x in r["alternatives"]},{"a","b","c"})
        r=self.setup_guide(key,"Predict a class","classification")
        self.assertIsNone(r["suggestion"])
        self.assertEqual(r["alternatives"],[])

    def test_sample_and_category_eligibility(self):
        key=self.client.post("/api/samples/subscription",headers=self.headers).json()["id"]
        r=self.setup_guide(key,"Predict customer renewal","classification")
        self.assertEqual(r["suggestion"]["target"],"renewed")
        self.assertEqual(r["suggestion"]["task"],"classification")
        self.assertIn("months_subscribed",r["suggestion"]["fields"])

    def test_event_example_suggests_attendance_and_can_train(self):
        from app.engine import train
        frame=sample_frame("event")
        fields=[c for c in frame if c!="attendee_count"]
        key=self.client.post("/api/samples/event",headers=self.headers).json()["id"]
        r=self.setup_guide(key,"Estimate event turnout","regression")
        self.assertEqual(r["suggestion"]["target"],"attendee_count")
        self.assertEqual(r["suggestion"]["fields"],fields)
        _,summary=train(frame,"attendee_count","regression",fields)
        self.assertGreaterEqual(summary["test_rows"],40)
        self.assertLess(summary["metrics"]["mae"],summary["evaluation"]["baseline_score"])

    def test_dataset_ownership_required(self):
        key=self.upload(sample_frame("bakery"))
        r=self.client.post(f"/api/datasets/{key}/guide",json={"idea":"Predict duration"})
        self.assertEqual(r.status_code,401)
        other={"X-Workspace":self.client.post("/api/session").json()["token"]}
        r=self.client.post(f"/api/datasets/{key}/guide",headers=other,json={"idea":"Predict duration"})
        self.assertEqual(r.status_code,404)

    def test_remote_transport_metadata_only_and_explicit_opt_in(self):
        f=pd.DataFrame({"duration":np.arange(80)*2.2,"items":np.arange(80),"note":["PRIVATE-CELL-SECRET"]*80})
        key=self.upload(f); requests=[]
        original=httpx.Client
        def handler(req):
            requests.append(req)
            return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps({"target":0,"task":"regression","inputs":[1]})}}]})
        def fake_client(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            return original(transport=httpx.MockTransport(handler),**kwargs)
        with patch.dict(os.environ,SETTINGS),patch("app.guide.httpx.Client",side_effect=fake_client):
            status=self.client.get("/api/guide/status").json()
            self.assertEqual(status,{"external_available":True,"host":"example.test"})
            offline=self.setup_guide(key,"Estimate duration","regression")
            self.assertEqual(offline["source"],"local")
            self.assertEqual(requests,[])
            r=self.setup_guide(key,"Estimate duration","regression",True)
        self.assertEqual(r["source"],"external")
        self.assertEqual(r["suggestion"]["fields"],["items"])
        self.assertEqual(len(requests),1)
        request=requests[0]; self.assertEqual(request.url.path,"/v1/chat/completions")
        body=json.loads(request.content)
        payload=json.loads(body["messages"][1]["content"])
        self.assertEqual(set(payload),{"idea","intent","columns"})
        self.assertTrue(all(set(c)=={"id","name","type","allowed_tasks","allowed_input"} for c in payload["columns"]))
        self.assertNotIn("PRIVATE-CELL-SECRET",request.content.decode())
        self.assertNotIn("private-name.csv",request.content.decode())
        self.assertNotIn("fake-test-secret",request.content.decode())
        self.assertEqual(request.headers["Authorization"],"Bearer fake-test-secret")

    def test_malformed_unknown_duplicate_or_id_selections_fall_back(self):
        frame=pd.DataFrame({"duration":np.arange(80)*2,"items":np.arange(80),"record_id":np.arange(80)+1000})
        key=self.upload(frame)
        invalid=[guide.ModelSelection(target=99,task="regression",inputs=[1]),
                 guide.ModelSelection(target=0,task="regression",inputs=[0]),
                 guide.ModelSelection(target=0,task="regression",inputs=[1,1]),
                 guide.ModelSelection(target=0,task="regression",inputs=[2]),
                 guide.ModelSelection(target=0,task="classification",inputs=[1])]
        with patch.dict(os.environ,SETTINGS):
            for answer in invalid:
                with patch("app.guide.request_selection",return_value=answer):
                    r=self.setup_guide(key,"Estimate duration","regression",True)
                    self.assertEqual(r["source"],"fallback")
                    self.assertEqual(r["suggestion"]["target"],"duration")
            with patch("app.guide.request_selection",side_effect=ValueError("sensitive exception detail")):
                r=self.setup_guide(key,"Estimate duration","regression",True)
                self.assertEqual(r["source"],"fallback")
                self.assertNotIn("sensitive exception detail",str(r))

    def test_missing_provider_and_timeout_graceful_fallback(self):
        key=self.upload(sample_frame("bakery"))
        with patch.dict(os.environ,{"FORMA_AI_BASE_URL":"","FORMA_AI_MODEL":"","FORMA_AI_API_KEY":""}):
            self.assertFalse(self.client.get("/api/guide/status").json()["external_available"])
            self.assertEqual(self.setup_guide(key,"Estimate completion time","regression",True)["source"],"fallback")
        with patch.dict(os.environ,SETTINGS),patch("app.guide.request_selection",side_effect=httpx.ReadTimeout("test timeout")):
            self.assertEqual(self.setup_guide(key,"Estimate completion time","regression",True)["source"],"fallback")

    def test_config_requires_secure_operator_settings(self):
        for bad in ["http://example.test/v1","https://secret@example.test/v1","https://example.test/v1?key=secret","file:///tmp"]:
            with patch.dict(os.environ,SETTINGS|{"FORMA_AI_BASE_URL":bad}):
                self.assertIsNone(guide.provider_config())
        with patch.dict(os.environ,{"FORMA_AI_BASE_URL":"http://127.0.0.1:11434/v1","FORMA_AI_MODEL":"local","FORMA_AI_API_KEY":""}):
            self.assertIsNotNone(guide.provider_config())

    def test_remote_budget_and_request_validation(self):
        key=self.upload(sample_frame("bakery"))
        token=self.headers["X-Workspace"]
        for _ in range(6): self.assertTrue(guide.reserve_remote(token))
        self.assertFalse(guide.reserve_remote(token))
        with patch.dict(os.environ,SETTINGS),patch("app.guide.request_selection",side_effect=AssertionError("must not call once exhausted")):
            r=self.setup_guide(key,"Estimate completion time","regression",True)
        self.assertEqual(r["source"],"fallback")
        self.assertIn("limit",r["external_notice"])
        response=self.client.post(f"/api/datasets/{key}/guide",headers=self.headers,json={"idea":"x"*501,"external":False})
        self.assertEqual(response.status_code,422)


if __name__=="__main__":unittest.main()
