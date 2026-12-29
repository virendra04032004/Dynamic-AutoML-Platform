"""Auth, tenant boundaries, share snapshots and revocation (real model)."""
import hashlib
import os
import secrets
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from fastapi.testclient import TestClient
from app.main import app, datasets, jobs, sessions, lock, _registry, _public_events
from app.tool_store import ToolStore
import test_tools


class TestAccountsAndSharing(unittest.TestCase):
    train=test_tools.TestSavedTools.train
    config=test_tools.TestSavedTools.config
    save=test_tools.TestSavedTools.save
    use=test_tools.TestSavedTools.use

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"FORMA_DATA_DIR":self.tmp.name})
        self.env.start()
        with lock:
            sessions.clear();datasets.clear();jobs.clear()
        _public_events.clear()
        self.client=TestClient(app)
        self.workspace={"X-Workspace":self.client.post("/api/session").json()["token"]}
        self.device=secrets.token_hex(32)
        self.device_headers={"X-Forma-Device":self.device,"X-Forma-Action":"1"}
        self.all_headers=self.workspace|self.device_headers
        self.password="Long Test Password 2026!"
        self.auth={"X-Forma-Action":"1"}

    def tearDown(self):
        self.client.close()
        self.env.stop()
        _registry.cache_clear()
        self.tmp.cleanup()

    def register(self,client=None,name="owner"):
        client=client or self.client
        response=client.post("/api/auth/register",headers=self.auth,json={"username":name,"password":self.password})
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(response.json(),{"user":{"username":name}})
        return response

    def test_auth_cookie_and_database_persistence(self):
        r=self.register()
        cookie=r.headers["set-cookie"].lower()
        self.assertIn("httponly",cookie);self.assertIn("samesite=lax",cookie)
        token=self.client.cookies["forma_session"]
        store=ToolStore(Path(self.tmp.name))
        with store.connect() as db:
            pw=db.execute("SELECT * FROM accounts").fetchone()
            session=db.execute("SELECT * FROM account_sessions").fetchone()
            self.assertNotIn(self.password,repr(tuple(pw)))
            self.assertIn(hashlib.sha256(token.encode()).hexdigest(),tuple(session))
            self.assertNotIn(token,tuple(session))
        _registry.cache_clear()
        self.assertEqual(self.client.get("/api/auth/me").json()["user"],{"username":"owner"})
        self.assertEqual(self.client.post("/api/auth/logout",headers=self.auth).status_code,200)
        with TestClient(app) as old:
            old.cookies.set("forma_session",token)
            self.assertIsNone(old.get("/api/auth/me").json()["user"])
        with TestClient(app) as new:
            self.assertEqual(new.post("/api/auth/login",headers=self.auth,json={"username":"owner","password":"wrong password"}).status_code,401)
            self.assertEqual(new.post("/api/auth/login",headers=self.auth,json={"username":"owner","password":self.password}).status_code,200)
            self.assertEqual(new.get("/api/auth/me").json()["user"],{"username":"owner"})

    def test_credential_and_origin_validation(self):
        creds={"username":"owner","password":self.password}
        self.assertEqual(self.client.post("/api/auth/register",json=creds).status_code,403)
        self.assertEqual(self.client.post("/api/auth/register",headers=self.auth|{"Origin":"https://other.example"},json=creds).status_code,403)
        self.assertEqual(self.client.post("/api/auth/register",headers=self.auth,json={"username":"owner","password":"short"}).status_code,422)
        self.register()
        self.assertEqual(self.client.post("/api/auth/logout").status_code,403)
        self.assertEqual(self.client.get("/api/auth/me",headers={"Host":"external.example"}).status_code,400)
        self.assertEqual(self.client.post("/api/samples/bakery",headers=self.all_headers).status_code,401) # guest workspace not inherited
        new=self.client.post("/api/session",headers=self.auth).json()["token"]
        self.assertEqual(self.client.post("/api/samples/bakery",headers=self.auth|{"X-Workspace":new}).status_code,200)
        with TestClient(app) as other:
            self.register(other,"other")
            self.assertEqual(other.post("/api/samples/bakery",headers=self.auth|{"X-Workspace":new}).status_code,401)

    def test_claim_private_share_and_revocation(self):
        job=self.train()
        config=self.config(job)
        for i,f in enumerate(config["fields"]):f["label"]="Input "+str(i+1)
        tool=self.save(job,config)
        url="/api/tools/"+tool["id"]
        original=self.use(tool).json()
        self.assertEqual(self.client.post(url+"/share",headers=self.device_headers,json={"confirmed":True,"revision":1}).status_code,401)
        self.register()
        self.assertEqual(self.client.get("/api/tools",headers=self.device_headers).json(),[])
        self.assertEqual(self.client.get("/api/auth/me",headers=self.device_headers).json()["guest_count"],1)
        self.assertEqual(self.client.post("/api/auth/claim",headers=self.device_headers,json={"confirmed":False}).status_code,422)
        self.assertEqual(self.client.post("/api/auth/claim",headers=self.device_headers,json={"confirmed":True}).json(),{"moved":1})
        self.assertEqual(self.client.get(url).json()["prediction_count"],1)
        with TestClient(app) as visitor:
            self.assertEqual(visitor.get("/api/tools",headers=self.device_headers).json(),[])
            self.assertEqual(visitor.get(url,headers=self.device_headers).status_code,404)
            self.register(visitor,"other")
            self.assertEqual(visitor.get(url,headers=self.device_headers).status_code,404)
            self.assertEqual(visitor.post(url+"/share",headers=self.auth,json={"confirmed":True,"revision":1}).status_code,404)
        self.assertEqual(self.client.post(url+"/share",headers=self.auth,json={"confirmed":False,"revision":1}).status_code,422)
        self.assertEqual(self.client.post(url+"/share",headers=self.auth,json={"confirmed":True,"revision":99}).status_code,409)
        share=self.client.post(url+"/share",headers=self.auth,json={"confirmed":True,"revision":1}).json()
        self.assertTrue(share["published"])
        slug=share["path"].split("/")[-1]
        public="/api/shared/"+slug
        with TestClient(app) as visitor:
            response=visitor.get(public)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.headers["cache-control"],"no-store")
            form=response.json()
            self.assertEqual(set(form),{"config","summary","sample","revision","metric"})
            self.assertTrue(all(f["name"].startswith("field_") for f in form["config"]["fields"]))
            for raw in job["summary"]["schema"]:
                self.assertNotIn(raw["name"],response.text)
            values={f["name"]:f["default"] for f in form["config"]["fields"]}
            self.assertEqual(visitor.post(public+"/predict",json={"revision":1,"values":values}).status_code,403)
            predicted=visitor.post(public+"/predict",headers=self.auth,json={"revision":1,"values":values})
            self.assertEqual(predicted.status_code,200,predicted.text)
            self.assertAlmostEqual(predicted.json()["value"],original["value"])
            self.assertEqual(set(predicted.json()),{"value","warnings"})
            self.assertEqual(visitor.post(public+"/predict",headers=self.auth,json={"revision":1,"values":{}}).status_code,422)
            self.assertEqual(visitor.get(url).status_code,401)
        self.assertEqual(self.client.get(url).json()["prediction_count"],1)
        config["title"]="Private new title"
        self.assertEqual(self.client.put(url,headers=self.auth,json={"config":config,"revision":1}).status_code,200)
        self.assertEqual(self.client.get(public).json()["config"]["title"],tool["config"]["title"])
        _registry.cache_clear()
        self.assertEqual(self.client.get(public).status_code,200)
        rotated=self.client.post(url+"/share",headers=self.auth,json={"confirmed":True,"revision":2,"replace":True}).json()
        self.assertNotEqual(share["path"],rotated["path"])
        new_public="/api/shared/"+rotated["path"].split("/")[-1]
        self.assertEqual(self.client.get(public).status_code,404)
        self.assertEqual(self.client.get(new_public).json()["config"]["title"],"Private new title")
        self.assertFalse(self.client.delete(url+"/share",headers=self.auth).json()["published"])
        self.assertEqual(self.client.get(new_public).status_code,404)
        share=self.client.post(url+"/share",headers=self.auth,json={"confirmed":True,"revision":2}).json()
        self.assertEqual(self.client.delete(url,headers=self.auth).status_code,200)
        self.assertEqual(self.client.get("/api/shared/"+share["path"].split("/")[-1]).status_code,404)


if __name__=="__main__":unittest.main()
