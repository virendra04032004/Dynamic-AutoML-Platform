"""Regression tests for saved model tools, validation, privacy and persistence."""
import hashlib
import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app, datasets, jobs, sessions, lock, _registry
from app.tool_store import ToolStore, device_owner


class TestSavedTools(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"FORMA_DATA_DIR":self.tmp.name})
        self.env.start()
        with lock:
            sessions.clear();datasets.clear();jobs.clear()
        self.client=TestClient(app)
        self.workspace={"X-Workspace":self.client.post("/api/session").json()["token"]}
        self.device=secrets.token_hex(32)
        self.device_headers={"X-Forma-Device":self.device}
        self.all_headers=self.workspace|self.device_headers

    def tearDown(self):
        self.env.stop()
        _registry.cache_clear()
        self.tmp.cleanup()

    def train(self,key="bakery"):
        d=self.client.post("/api/samples/"+key,headers=self.workspace).json()
        target=d["sample"]["target"]
        fields=[f["name"] for f in d["profile"]["fields"] if f["name"]!=target]
        r=self.client.post("/api/jobs",headers=self.workspace,json={"dataset_id":d["id"],"target":target,"task":d["sample"]["task"],"fields":fields})
        self.assertEqual(r.status_code,202,r.text)
        id=r.json()["id"]
        for _ in range(150):
            job=self.client.get("/api/jobs/"+id,headers=self.workspace).json()
            if job["status"] in {"completed","failed"}:break
            time.sleep(.1)
        self.assertEqual(job["status"],"completed",job)
        return job

    def config(self,job,title="Order estimator",accent="plum"):
        return {
            "title":title,"description":"A useful test tool","output_label":"Estimated outcome",
            "unit":"hours" if job["summary"]["task"]=="regression" else "",
            "accent":accent,"fields":[{"name":s["name"],"label":s["name"].replace("_"," ").title(),"help":"Choose a known value",
                "control":"slider" if s["kind"]=="number" else "select","default":s["default"]} for s in job["summary"]["schema"]]
        }

    def save(self,job,config=None):
        r=self.client.post("/api/tools",headers=self.all_headers,json={"job_id":job["id"],"config":config or self.config(job)})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()

    def use(self,tool,path="predict"):
        values={f["name"]:f["default"] for f in tool["config"]["fields"]}
        return self.client.post("/api/tools/"+tool["id"]+"/"+path,headers=self.device_headers,json={"values":values})

    def test_saved_model_survives_registry_and_training_session_restart(self):
        job=self.train()
        tool=self.save(job)
        before=self.use(tool).json()
        self.assertIsInstance(before["value"],float)
        # Recreate a registry from disk and clear all transient runs/datasets to
        # simulate the process losing in-memory state.
        with lock:
            sessions.clear();datasets.clear();jobs.clear()
        _registry.cache_clear()
        store=ToolStore(Path(self.tmp.name))
        saved=store.get(tool["id"],device_owner(self.device))
        self.assertEqual(saved["config"]["accent"],"plum")
        values={f["name"]:f["default"] for f in saved["config"]["fields"]}
        result=store.run(tool["id"],device_owner(self.device),values)
        self.assertAlmostEqual(result["value"],before["value"],places=9)
        self.assertEqual(result["tool"]["prediction_count"],2)
        self.assertEqual(len(result["tool"]["history"]),2)
        self.assertNotIn("model",result["tool"])
        self.assertTrue((Path(self.tmp.name)/"tools-v1.sqlite3").exists())

    def test_customization_update_preserves_model_and_revision(self):
        tool=self.save(self.train())
        before=self.use(tool).json()["value"]
        config=tool["config"];config["title"]="Delivery time";config["accent"]="ocean";config["fields"][0]["label"]="Number of items"
        url="/api/tools/"+tool["id"]
        r=self.client.put(url,headers=self.device_headers,json={"revision":tool["revision"],"config":config})
        self.assertEqual(r.status_code,200,r.text)
        updated=r.json()
        self.assertEqual(updated["revision"],2)
        self.assertEqual(updated["config"]["fields"][0]["label"],"Number of items")
        self.assertEqual(updated["config"]["accent"],"ocean")
        self.assertEqual(self.client.put(url,headers=self.device_headers,json={"revision":1,"config":config}).status_code,409)
        self.assertAlmostEqual(before,self.use(updated).json()["value"],places=9)

    def test_device_isolation_and_delete(self):
        tool=self.save(self.train())
        other={"X-Forma-Device":secrets.token_hex(32)}
        url="/api/tools/"+tool["id"]
        self.assertEqual(self.client.get("/api/tools",headers=other).json(),[])
        self.assertEqual(self.client.get(url,headers=other).status_code,404)
        self.assertEqual(self.client.get(url).status_code,401)
        self.assertEqual(self.client.delete(url,headers=other).status_code,404)
        self.assertEqual(self.client.get(url,headers=self.device_headers).status_code,200)
        self.assertEqual(self.client.delete(url,headers=self.device_headers).status_code,200)
        self.assertEqual(self.client.get(url,headers=self.device_headers).status_code,404)
        self.assertEqual(self.client.get("/api/tools",headers=self.device_headers).json(),[])

    def test_preview_does_not_record_history_and_classification(self):
        tool=self.save(self.train("subscription"))
        r=self.use(tool,"preview")
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn(r.json()["value"],["yes","no"])
        saved=self.client.get("/api/tools/"+tool["id"],headers=self.device_headers).json()
        self.assertEqual(saved["prediction_count"],0)
        self.assertEqual(saved["history"],[])
        r=self.use(tool)
        self.assertIn(r.json()["value"],["yes","no"])
        self.assertEqual(r.json()["tool"]["prediction_count"],1)

    def test_invalid_config(self):
        job=self.train()
        for mode in ("missing","invalid_default","wrong_control","duplicate"):
            config=self.config(job)
            if mode=="missing":config["fields"].pop()
            elif mode=="invalid_default":config["fields"][0]["default"]=100000000
            elif mode=="wrong_control":config["fields"][0]["control"]="select"
            else:config["fields"].append(config["fields"][0])
            self.assertEqual(self.client.post("/api/tools",headers=self.all_headers,json={"job_id":job["id"],"config":config}).status_code,422,mode)

    def test_tampered_model_detected(self):
        tool=self.save(self.train())
        store=ToolStore(Path(self.tmp.name))
        with store.connect() as db:
            db.execute("UPDATE tools SET model=? WHERE id=?",(b"bad model",tool["id"]))
        r=self.use(tool)
        self.assertEqual(r.status_code,409)
        self.assertIn("damaged",r.json()["detail"])

    def test_no_training_session_needed_to_read_saved_tool(self):
        self.assertEqual(self.client.get("/api/tools",headers=self.device_headers).status_code,200)
        job=self.train()
        tool=self.save(job)
        self.assertEqual(self.client.delete("/api/session",headers=self.workspace).status_code,200)
        self.assertEqual(self.client.get("/api/jobs/"+job["id"],headers=self.workspace).status_code,401)
        self.assertEqual(self.client.get("/api/tools/"+tool["id"],headers=self.device_headers).status_code,200)
        self.assertEqual(self.use(tool).status_code,200)


if __name__=="__main__":unittest.main()
