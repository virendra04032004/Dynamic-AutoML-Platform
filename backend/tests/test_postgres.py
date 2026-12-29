"""Run real registry/API integration on an isolated PostgreSQL database.
Set FORMA_TEST_POSTGRES_URL to a test server with permission to CREATE DATABASE.
Never point this at a live hosted database.
"""
import os,secrets,tempfile,unittest,time
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app,_registry,lock,sessions,datasets,jobs,_public_events
from app.tool_store import ToolStore
from app.accounts import AccountStore,Credentials
from app.database import begin_write

@unittest.skipUnless(os.environ.get("FORMA_TEST_POSTGRES_URL"),"Requires isolated PostgreSQL test server")
class TestPostgres(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        self.admin=os.environ["FORMA_TEST_POSTGRES_URL"]
        self.name="forma_test_"+secrets.token_hex(6)
        with psycopg.connect(self.admin,autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.name)))
        self.url=make_conninfo(self.admin,dbname=self.name)
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"FORMA_DATABASE_URL":self.url,"FORMA_DATA_DIR":self.temp.name})
        self.env.start()
        self.client=TestClient(app)
        self.headers={"X-Forma-Action":"1","X-Forma-Device":secrets.token_hex(32)}
        with lock:sessions.clear();datasets.clear();jobs.clear()
        _public_events.clear()
    def tearDown(self):
        import psycopg
        from psycopg import sql
        self.client.close();_registry.cache_clear();self.env.stop();self.temp.cleanup()
        with psycopg.connect(self.admin,autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(self.name)))

    def test_real_database_end_to_end(self):
        c=self.client;h=self.headers
        self.assertEqual(c.get("/api/ready").status_code,200)
        self.assertFalse((Path(self.temp.name)/"tools-v1.sqlite3").exists())
        token=c.post("/api/session",headers=h).json()["token"]
        work=h|{"X-Workspace":token}
        d=c.post("/api/samples/bakery",headers=work).json()
        target=d["sample"]["target"]
        fields=[f["name"] for f in d["profile"]["fields"] if f["name"]!=target]
        start=c.post("/api/jobs",headers=work,json={"dataset_id":d["id"],"target":target,"task":"regression","fields":fields})
        self.assertEqual(start.status_code,202,start.text)
        for _ in range(150):
            job=c.get("/api/jobs/"+start.json()["id"],headers=work).json()
            if job["status"] in {"completed","failed"}:break
            time.sleep(.1)
        self.assertEqual(job["status"],"completed",job)
        config={"title":"Postgres estimator","description":"Test","output_label":"Hours","unit":"h","accent":"forest","fields":[{"name":f["name"],"label":"Input "+str(i),"control":"number" if f["kind"]=="number" else "select","default":f["default"]} for i,f in enumerate(job["summary"]["schema"])]}
        r=c.post("/api/tools",headers=work,json={"job_id":job["id"],"config":config})
        self.assertEqual(r.status_code,201,r.text)
        t=r.json();url="/api/tools/"+t["id"]
        values={f["name"]:f["default"] for f in t["config"]["fields"]}
        pred=c.post(url+"/predict",headers=h,json={"values":values})
        self.assertEqual(pred.status_code,200,pred.text);expected=pred.json()["value"]
        creds={"username":"pgowner","password":"Long PostgreSQL password"}
        self.assertEqual(c.post("/api/auth/register",headers=h,json=creds).status_code,201)
        self.assertEqual(c.post("/api/auth/claim",headers=h,json={"confirmed":True}).json(),{"moved":1})
        self.assertEqual(c.get(url).json()["prediction_count"],1)
        s=c.post(url+"/share",headers=h,json={"confirmed":True,"revision":1})
        self.assertEqual(s.status_code,200,s.text)
        shared="/api/shared/"+s.json()["path"].split("/")[-1]
        with TestClient(app) as visitor:
            self.assertEqual(visitor.get(url,headers=h).status_code,404)
            form=visitor.get(shared).json()
            vals={f["name"]:f["default"] for f in form["config"]["fields"]}
            out=visitor.post(shared+"/predict",headers=h,json={"revision":1,"values":vals})
            self.assertEqual(out.status_code,200,out.text)
            self.assertAlmostEqual(out.json()["value"],expected)
        _registry.cache_clear()
        with lock:sessions.clear();datasets.clear();jobs.clear()
        self.assertEqual(c.get(url).json()["prediction_count"],1)
        self.assertEqual(c.get(shared).status_code,200)
        # Account deletion cascades history, share, sessions. No live data retained.
        self.assertEqual(c.post("/api/auth/delete-account",headers=h,json={"password":creds["password"],"confirmed":True}).status_code,200)
        self.assertEqual(c.get(shared).status_code,404)
        store=ToolStore(Path(self.temp.name),self.url)
        with store.connect() as db:
            for table in ("accounts","account_sessions","tools","history","tool_shares"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0,table)

    def test_transaction_quota(self):
        from concurrent.futures import ThreadPoolExecutor
        from app.tool_store import StoreError
        store=ToolStore(Path(self.temp.name),self.url)
        def reserve(_):
            try:store.reserve("test","same",3,4,60);return True
            except StoreError:return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(reserve,range(8))),3)
        reopened=ToolStore(Path(self.temp.name),self.url)
        with self.assertRaises(StoreError):reopened.reserve("test","same",3,4,60)
