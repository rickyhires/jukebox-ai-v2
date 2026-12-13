"""Run only on generated cases in a temporary, loopback-only OpenSearch test node."""
import argparse
from contextlib import closing, contextmanager
import csv
from http.client import HTTPConnection
from itertools import groupby, islice
import json
from pathlib import Path
import shutil
import socket
from statistics import median
import subprocess
from time import perf_counter, sleep

from tools.compare_databases import fixture, scratch
from tools.database import LOCAL


def request(port, method, route, data=None):
    client = HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        raw = isinstance(data, bytes)
        body = data if raw or data is None else json.dumps(data)
        client.request(method, route, body, {"Content-Type": "application/x-ndjson" if raw else "application/json"})
        response = client.getresponse()
        result = json.loads(response.read())
        if response.status >= 300 or result.get("errors") or result.get("_shards", {}).get("failed"):
            raise RuntimeError(str(result)[:600])
        return result
    finally:
        client.close()


@contextmanager
def node(home, path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = ["java", "-Xms1280m", "-Xmx1280m", "-XX:+UseG1GC", "-XX:InitiatingHeapOccupancyPercent=30",
           "-XX:ActiveProcessorCount=2",
           "-javaagent:agent/opensearch-agent.jar", "--add-modules=jdk.incubator.vector",
           "-Dopensearch", f"-Dopensearch.path.home={home}", f"-Dopensearch.path.conf={home / 'config'}",
           "-Dopensearch.distribution.type=zip", "-Dopensearch.bundled_jdk=false",
           "-cp", "lib/*", "org.opensearch.bootstrap.OpenSearch",
           "-Ediscovery.type=single-node", "-Enetwork.host=127.0.0.1",
           f"-Ehttp.port={port}", "-Etransport.port=0", f"-Epath.data={path / 'data'}",
           f"-Epath.logs={path / 'logs'}", f"-Ecluster.name={path.name}",
           "-Ecluster.routing.allocation.disk.watermark.low=1600mb",
           "-Ecluster.routing.allocation.disk.watermark.high=1350mb",
           "-Ecluster.routing.allocation.disk.watermark.flood_stage=1150mb"]
    log = path / "console.log"
    with log.open("wb") as output, subprocess.Popen(cmd, cwd=home, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise RuntimeError(log.read_text(errors="replace")[-2600:])
                try:
                    info = request(port, "GET", "/")
                    if info["cluster_name"] != path.name:
                        raise RuntimeError("Unexpected cluster")
                    print("OpenSearch", info["version"]["number"], flush=True)
                    break
                except ConnectionError:
                    sleep(1)
            else:
                raise RuntimeError("Node startup timed out")
            yield port
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=30)


def documents(path):
    with (path / "people.csv").open() as people, (path / "roles.csv").open() as jobs:
        roles = groupby(csv.reader(jobs), key=lambda row: row[0])
        for key, city, months, visible, body in csv.reader(people):
            person, group = next(roles)
            assert person == key
            records = [dict(job=int(j), title=int(t), employer=int(e)) for _, j, t, e in group]
            doc = dict(id=int(key), city=int(city), months=int(months), visible=bool(int(visible)),
                       body=body, roles=records)
            yield '{"index":{"_id":"' + key + '"}}\n' + json.dumps(doc, separators=(",", ":")) + "\n"


def compare(port, path, n, repetitions):
    integer = {"type": "integer"}
    fields = dict(id=integer, city=integer, months=integer, visible={"type": "boolean"},
                  body={"type": "text"}, roles={"type": "nested", "properties":
                  dict(job=integer, title=integer, employer=integer)})
    request(port, "PUT", "/people", dict(settings={"number_of_shards": 1, "number_of_replicas": 0,
            "refresh_interval": "-1", "index.queries.cache.enabled": False},
            mappings={"dynamic": "strict", "properties": fields}))
    start = perf_counter()
    with closing(documents(path)) as docs:
        while batch := list(islice(docs, 2000)):
            payload = "".join(batch).encode()
            for attempt in range(6):
                try:
                    request(port, "POST", "/people/_bulk?filter_path=errors,items.*.error", payload)
                    break
                except RuntimeError as exc:
                    if "circuit_breaking_exception" not in str(exc) or attempt == 5:
                        raise
                    sleep(2**attempt)
    request(port, "POST", "/people/_refresh")
    assert request(port, "GET", "/people/_count")["count"] == n
    print("load + index seconds", round(perf_counter()-start, 2), flush=True)
    visible = {"term": {"visible": True}}
    role = {"nested": {"path": "roles", "query": {"bool": {"filter": [
        {"term": {"roles.title": 2}}, {"term": {"roles.employer": 5}}]}}}}
    queries = {
        "filter": dict(query={"bool": {"filter": [visible, {"term": {"city": 7}},
                       {"range": {"months": {"gte": 48}}}, role]}}),
        "terms": dict(query={"bool": {"filter": [visible, {"match": {"body": {
                      "query": "cutover kubernetes", "operator": "and"}}}]}}),
        "page": dict(query=visible, size=50, sort=[{"id": "asc"}], search_after=[n*9//10],
                     track_total_hits=False, _source=False),
        "facets": dict(query=visible, aggs={"cities": {"terms": {"field": "city", "size": 41}}})
    }
    def search(options):
        result = request(port, "POST", "/people/_search?request_cache=false",
                         {"size": 0, "track_total_hits": True} | options)
        assert not result["timed_out"]
        if "aggs" in options:
            return sorted((b["key"], b["doc_count"]) for b in result["aggregations"]["cities"]["buckets"])
        if "sort" in options:
            return [(int(row["_id"]),) for row in result["hits"]["hits"]]
        return [(result["hits"]["total"]["value"],)]

    # Verify all buckets, page identities and same-role matches independently.
    cities = [0]*41
    filtered = terms = 0
    for i in range(1, n+1):
        if i % 53 == 0:
            continue
        cities[i%41] += 1
        if i%41 == 7 and i%193 >= 48:
            filtered += int((i%13 == 2 and i%23 == 5) or (i%5 == 0 and i%13 == 1 and i%23 == 4))
        terms += int(i%997 == 0 and i%3 != 0)
    expected = {"filter": [(filtered,)], "terms": [(terms,)], "facets": list(enumerate(cities)),
                "page": [(i,) for i in range(n*9//10+1, n*9//10+54) if i%53][:50]}
    for name, opts in queries.items():
        initial = search(opts)
        assert initial == expected[name], (name, initial)
        samples = []
        for _ in range(repetitions):
            start = perf_counter()
            assert search(opts) == initial
            samples.append((perf_counter()-start)*1000)
        print(name, initial[0], "median ms", round(median(samples), 3), flush=True)
    changes = []
    for i in range(1, repetitions+1):
        key = i*997
        start = perf_counter()
        request(port, "POST", f"/people/_update/{key}?refresh=true", {"doc": {"visible": False}})
        changes.append((perf_counter()-start)*1000)
        assert search({"query": {"bool": {"filter": [visible, {"term": {"id": key}}]}}}) == [(0,)]
    print("update with immediate refresh median ms", round(median(changes), 3), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=LOCAL / "bench-os" / "opensearch-3.3.0")
    parser.add_argument("--people", type=int, default=2_000_000)
    parser.add_argument("--repetitions", type=int, default=9)
    args = parser.parse_args()
    with scratch() as path:
        if args.people < 997*args.repetitions or shutil.disk_usage(path).free < 1_700_000_000+args.people*850:
            parser.error("Insufficient rows or scratch space.")
        with node(args.home.resolve(), path) as port:
            fixture(path, args.people)
            compare(port, path, args.people, args.repetitions)
