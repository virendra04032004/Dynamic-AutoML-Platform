"""Deployment-policy, streamed request, deletion and persistent quota tests."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app,_registry,lock,sessions,datasets,jobs
from app.settings import load_settings
from app.data import load_table
from app.tool_store import ToolStore,StoreError
from app.accounts import AccountStore,Credentials

class TestDeploymentPolicy(unittest.TestCase):
    def test_fail_closed_beta_settings(self):
        with self.assertRaises(RuntimeError):load_settings({"FORMA_MODE":"beta"})
        cfg={"FORMA_MODE":"beta","RENDER_EXTERNAL_URL":"https://forma.example.org","FORMA_DATABASE_URL":"postgresql://test:secret@db.example.org/db?sslmode=verify-full&sslrootcert=system"}
        s=load_settings(cfg)
        self.assertTrue(s.secure_cookies and s.beta)
        self.assertEqual(s.allowed_hosts,("forma.example.org",))
        self.assertEqual(s.max_rows,2500)
        with self.assertRaises(RuntimeError):load_settings(cfg|{"FORMA_DATABASE_URL":"postgresql://db.example.org/db?sslmode=disable"})
        with self.assertRaises(RuntimeError):load_settings(cfg|{"FORMA_PUBLIC_ORIGIN":"http://forma.example.org"})
        self.assertFalse(load_settings({}).beta)

    def test_liveness_probe_host_and_method_boundary(self):
        """Only a read-only liveness probe may use an infrastructure host."""
        with TestClient(app) as c:
            headers={"Host": "internal-probe.invalid"}
            self.assertEqual(c.get("/api/health",headers=headers).status_code,200)
            self.assertEqual(c.head("/api/health",headers=headers).status_code,200)
            self.assertEqual(c.get("/api/ready",headers=headers).status_code,400)
            self.assertEqual(c.get("/",headers=headers).status_code,400)
            self.assertEqual(c.get("/api/health/",headers=headers,follow_redirects=False).status_code,400)
            self.assertEqual(c.post("/api/health",headers=headers).status_code,400)
            self.assertEqual(c.get("/api/health").status_code,200)

    def test_liveness_bypasses_concurrency_cap_only_for_probe(self):
        from app.limits import RequestLimits
        limited=RequestLimits(app,upload_limit=1024,beta=True)
        limited.active=12
        with TestClient(limited) as c:
            self.assertEqual(c.get("/api/health").status_code,200)
            self.assertEqual(c.get("/api/ready").status_code,429)
            self.assertEqual(c.post("/api/health").status_code,429)

    def test_streamed_body_over_limit(self):
        with TestClient(app) as c:
            response=c.post("/api/guide/idea",content=iter([b"a"*140000,b"b"*140000]),headers={"Content-Type":"application/json"})
            self.assertEqual(response.status_code,413,response.text)
            self.assertEqual(c.get("/api/health").status_code,200)

    def test_beta_table_limits(self):
        with self.assertRaises(ValueError):
            load_table(b"number,category\n1,"+b"x"*1025,b"test.csv".decode(),beta=True)
        with self.assertRaises(ValueError):
            load_table(b"x\n1\n2\n3","test.csv",max_rows=2,beta=True)

    def test_persistent_quota_and_account_deletion(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"FORMA_DATA_DIR":directory}):
            try:
                store=ToolStore(Path(directory))
                store.reserve("test","actor",1,5,60)
                with self.assertRaises(StoreError):
                    ToolStore(Path(directory)).reserve("test","actor",1,5,60)
                with TestClient(app) as c:
                    headers={"X-Forma-Action":"1"}
                    creds={"username":"deleteme","password":"A long test passphrase"}
                    self.assertEqual(c.post("/api/auth/register",headers=headers,json=creds).status_code,201)
                    token=c.cookies.get("forma_session")
                    self.assertEqual(c.post("/api/auth/delete-account",headers=headers,json={"password":"wrong password","confirmed":True}).status_code,401)
                    self.assertEqual(c.post("/api/auth/delete-account",headers=headers,json={"password":creds["password"],"confirmed":False}).status_code,422)
                    self.assertEqual(c.post("/api/auth/delete-account",headers=headers,json={"password":creds["password"],"confirmed":True}).status_code,200)
                    self.assertIsNone(c.get("/api/auth/me").json()["user"])
                    self.assertIsNone(AccountStore(store).lookup(token))
            finally:_registry.cache_clear()


class TestHostedMode(unittest.TestCase):
    def test_hosted_policy_in_https_request(self):
        from dataclasses import replace
        from app.main import settings
        # Simulate the HTTPS ingress policy without a live cloud account.
        # Actual PostgreSQL semantics are covered separately by TestPostgres.
        beta=replace(settings,beta=True,origin="https://testserver",secure_cookies=True,
                     max_bytes=1024*1024,max_rows=2500,max_columns=20,max_fields=16)
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"FORMA_DATA_DIR":directory}),patch("app.main.settings",beta):
            try:
                with TestClient(app,base_url="https://testserver") as c:
                    h={"X-Forma-Action":"1","Origin":"https://testserver"}
                    self.assertEqual(c.get("/api/health").json()["mode"],"hosted-beta")
                    self.assertIn("max-age",c.get("/api/health").headers["strict-transport-security"])
                    self.assertEqual(c.post("/api/session").status_code,403)
                    session=c.post("/api/session",headers=h).json()["token"]
                    self.assertEqual(c.post("/api/samples/bakery",headers=h|{"X-Workspace":session}).status_code,200)
                    self.assertEqual(c.post("/api/datasets",headers=h|{"X-Workspace":session},files={"file":("test.csv",b"x,y\n1,2\n","text/csv")}).status_code,403)
                    r=c.post("/api/auth/register",headers=h,json={"username":"beta_tester","password":"A long beta passphrase"})
                    self.assertEqual(r.status_code,201,r.text)
                    self.assertIn("secure",r.headers["set-cookie"].lower())
                    self.assertEqual(c.post("/api/auth/logout",headers=h|{"Origin":"https://other.example"}).status_code,403)
                    session=c.post("/api/session",headers=h).json()["token"]
                    r=c.post("/api/datasets",headers=h|{"X-Workspace":session},files={"file":("valid.csv",b"x,y\n1,2\n","text/csv")})
                    self.assertEqual(r.status_code,200,r.text)
            finally:
                _registry.cache_clear()
                with lock:sessions.clear();datasets.clear();jobs.clear()

if __name__=="__main__":unittest.main()
