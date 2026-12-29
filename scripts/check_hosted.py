"""Read-only public deployment check; no accounts or user data touched."""
import argparse,json,ssl,urllib.request
from urllib.parse import urlsplit

def main():
    p=argparse.ArgumentParser()
    p.add_argument("origin",help="HTTPS Forma public origin")
    args=p.parse_args()
    origin=args.origin.rstrip("/")
    parsed=urlsplit(origin)
    if parsed.scheme!="https" or not parsed.hostname or parsed.path or parsed.query or parsed.fragment:
        p.error("Provide one HTTPS origin without a path.")
    for route in ("/api/health","/api/ready"):
        with urllib.request.urlopen(origin+route,timeout=90,context=ssl.create_default_context()) as r:
            if r.status!=200 or r.geturl()!=origin+route:raise SystemExit("Unexpected response or redirect.")
            data=json.load(r)
            if route.endswith("health"):
                assert data["mode"]=="hosted-beta" and data["status"]=="ok",data
                assert r.headers.get("Strict-Transport-Security"),"HTTPS security header missing"
            else:assert data["status"]=="ready",data
            print(route,"OK")
    print("Hosted health, TLS, beta mode and database connectivity verified.")
if __name__=="__main__":main()
