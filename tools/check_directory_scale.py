"""Exercise binary import, workspace, paging, filters and revocation in a disposable cluster."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import shutil
from threading import Thread
from time import perf_counter
from urllib.parse import quote

from jukebox.web import Handler, ThreadingHTTPServer
from tools.compare_databases import isolated_pg, scratch


def post(port, route, data, file=None):
    start = perf_counter()
    headers = {"Content-Type": "application/json", "X-Jukebox": "workspace"}
    if file:
        headers.update({"Content-Type": "application/octet-stream", "X-Directory": quote(json.dumps(data)),
                        "Content-Length": str(file.stat().st_size)})
    conn = HTTPConnection("127.0.0.1", port, timeout=1800)
    try:
        if file:
            with file.open("rb") as stream:
                conn.request("POST", "/api/" + route, stream, headers)
        else:
            conn.request("POST", "/api/" + route, json.dumps(data), headers)
        response = conn.getresponse()
        raw = response.read()
        result = json.loads(raw)
        if response.status != 200:
            raise RuntimeError(result)
        print(route, "seconds", round(perf_counter()-start, 3), "response bytes", len(raw), flush=True)
        return result
    finally:
        conn.close()


def check(path, n, preview):
    source = path / "fixture.csv"
    header = "person,name,city,tags,job,title,employer,started,current,evidence,source,observed,body"
    with source.open("w", newline="") as out:
        out.write(header + "\n")
        for i in range(1, n+1):
            job = "a,Developer,Example,2020-01-01,yes" if i % 20 == 0 else ",,,,"
            evidence = "e,fixture,2024-01-01,cutover" if i % 100 == 0 else ",,,"
            tag = "Kubernetes" if i % 997 == 0 else "Python"
            out.write(f"P{i:08},Profile {i:08},City {i%41},{tag},{job},{evidence}\n")
    print(n, "profiles, bytes", source.stat().st_size, flush=True)
    with isolated_pg(path / "db") as conn, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        port = server.server_port
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            settings = dict(name="scale", revision="1", date="2026-01-01",
                            mapping={k: k for k in header.split(",")})
            if preview:
                info = post(port, "import", dict(settings, publish=False), source)
                assert info["snapshot"] is None and info["people"] == n
            info = post(port, "import", dict(settings, publish=True), source)
            assert info["people"] == n and info["evidence"] == n//100 and info["jobs"] == n//20
            snapshot = {"snapshot": info["snapshot"]}
            view = post(port, "workspace", snapshot)
            assert len(view["people"]) == 15 and view["total"] == n
            tail = post(port, "people", dict(snapshot, after=[f"profile {n-15:08}", f"P{n-15:08}"]))
            assert tail["people"][-1]["key"] == f"P{n:08}" and not tail["next"]
            lookup = post(port, "people", dict(snapshot, query=f"P{n:08}"))
            assert len(lookup["people"]) == 1
            for plan, expected in [
                (dict(brief="Kubernetes"), n//997),
                (dict(brief="cutover", require={"all": [{"job": {"titles": ["Developer"],
                   "employers": ["Example"], "when": "current"}}, {"min_months": 60}]}), n//20),
            ]:
                result = post(port, "search", dict(snapshot, plan=plan))
                print(result["counts"], flush=True)
                assert result["counts"]["retrieved"] == expected
                assert len(result["results"]) == min(200, expected)
            # Test a small simultaneous reader burst separately from the single-query timings.
            with ThreadPoolExecutor(5) as pool:
                start = perf_counter()
                responses = list(pool.map(lambda _: post(port, "search", dict(snapshot,
                    plan=dict(brief="Kubernetes"))), range(5)))
                assert all(r["counts"]["retrieved"] == n//997 for r in responses)
                print("five keyword searches wall seconds", round(perf_counter()-start, 3), flush=True)
            conn.execute("UPDATE directory.person SET searchable=false WHERE person_key='P00000997'")
            after = post(port, "search", dict(snapshot, plan=dict(brief="Kubernetes")))
            assert after["counts"]["retrieved"] == n//997-1
            assert all(p["key"] != "P00000997" for p in after["people"])
            print("Verified through HTTP. Database MiB", conn.execute(
                "SELECT pg_database_size(current_database())/1048576").fetchone()[0])
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--people", type=int, default=2_000_000)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    with scratch() as path:
        if args.people < 997 or shutil.disk_usage(path).free < args.people*1600 + 500_000_000:
            parser.error("Use at least 997 profiles and reserve enough scratch space.")
        check(path, args.people, args.preview)
