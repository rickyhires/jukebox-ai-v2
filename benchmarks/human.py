"""Vanetik & Kogan, Information 14(8), 468 (2023), doi:10.3390/info14080468.

Use the published best-to-worst job IDs for each CV. Treat the CV as query.
Keep source documents and individual annotations off the public results branch.
"""
from ast import literal_eval
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
from random import Random
from statistics import fmean, median
from urllib.request import urlopen
from xml.etree.ElementTree import fromstring
from zipfile import ZipFile

from jukebox.models import RUN
from jukebox.attribution import CheckedRanker
from jukebox.hybrid import Hybrid
from tools.database import LOCAL
from .evaluate import canonical, load_models, predict, write

REV = '7ee8f043c6e31ee94cb67f5e60b069901b533adf'
REPO = 'NataliaVanetik/vacancy-resume-matching-dataset'
DIGEST = 'a30003477335398662c853125df17eae5493f72229225ab8e4becc7dbf7b0bba'
CACHE = LOCAL / "bench-public" / "vanetik.zip"


def read_public():
    if not CACHE.exists():
        CACHE.parent.mkdir(exist_ok=True, parents=True)
        with urlopen('https://codeload.github.com/' + REPO + '/zip/' + REV, timeout=60) as stream:
            raw = stream.read(16 * 1024**2)
        if sha256(raw).hexdigest() != DIGEST:
            raise ValueError("Unexpected source archive")
        CACHE.write_bytes(raw)
    raw = CACHE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Check the downloaded archive")
    archive = ZipFile(BytesIO(raw))
    prefix = archive.namelist()[0]
    rows = csv.DictReader(StringIO(archive.read(prefix+'5_vacancies.csv').decode("utf-8-sig")))
    jobs = [row["job_title"]+" "+row["job_description"] for row in rows]
    text = archive.read(prefix+"annotations-for-the-first-30-vacancies.txt").decode()
    annotators = [literal_eval(t.split("=",1)[1].split("]]",1)[0].strip()+"]]") for t in text.split("ANNOTATOR_")[1:]]
    if len(jobs) != 5 or len(annotators) != 2 or any(len(a)!=30 for a in annotators):
        raise ValueError("Incorrect number of judgments")
    cvs = []
    for i in range(1,31):
        doc = ZipFile(BytesIO(archive.read(f"{prefix}CV/{i}.docx")))
        root = fromstring(doc.read("word/document.xml"))
        paragraphs = ["".join(t.text or "" for t in p.findall(".//{*}t")) for p in root.findall(".//{*}p")]
        cvs.append(" ".join(" ".join(paragraphs).split()))
    if not all(cvs) or len(set(cvs)) != 30:
        raise ValueError("Check extracted documents")
    return cvs, jobs, annotators


def assess(order, gold):
    if not sorted(order) == sorted(gold) == list(range(1,6)):
        raise ValueError("Expected a permutation of the five jobs")
    concordant = sum(gold.index(a)<gold.index(b) for i,a in enumerate(order) for b in order[i+1:])
    def dcg(ranks):
        return sum((2**(4-gold.index(j))-1)/math.log2(i+2) for i,j in enumerate(ranks))
    return dict(top1=int(order[0] == gold[0]), pairwise=concordant / 10, ndcg5=dcg(order)/dcg(gold))


def average(entries):
    return {k:fmean(e[k] for e in entries) for k in entries[0]}


def evaluate():
    cvs, jobs, human = read_public()
    models = load_models(RUN, True)
    clause = next(m for k, _, m in models if k=="clause")
    models += [("checked","Clause + attribution",CheckedRanker(clause)), ("hybrid","Vocabulary hybrid",Hybrid(clause))]
    for key, _, model in models:
        if key=="minilm":
            model.tokenizer.enable_truncation(max_length=512, strategy="longest_first")
        predict(model, "Example", ["Example vacancy"] * 5)
    valid = lambda a: sorted(a) == [1,2,3,4,5]
    excluded = [(j+1,i+1) for j,h in enumerate(human) for i,a in enumerate(h) if not valid(a)]
    details = []
    for i, cv in enumerate(cvs):
        # Fixed shuffled tie order, independent of job labels and shared across methods.
        index = list(range(5))
        Random(712 + i).shuffle(index)
        row = dict(cv=i+1, results={})
        for key, _, model in models[i%len(models):]+models[:i%len(models)]:
            pred = predict(model, cv, [jobs[j] for j in index])
            order = [index[j]+1 for j in pred["order"]]
            scores = [pred["scores"][index.index(j)] for j in range(5)]
            row["results"][key] = dict(order=order, scores=scores, ms=pred["ms"],
                reviewers=[assess(order,h[i]) if valid(h[i]) else None for h in human])
        details.append(row)
    summaries = []
    for key, label, _ in models:
        entries = [d["results"][key] for d in details]
        judges = [average([e["reviewers"][j] for e in entries if e["reviewers"][j]]) for j in range(2)]
        def mean_cv(e):
            return average([v for v in e["reviewers"] if v])
        delta = [mean_cv(e)["pairwise"] -
                 mean_cv(d["results"]["lexical"])["pairwise"] for d,e in zip(details,entries)]
        rng = Random(77)
        draws = sorted(fmean(rng.choices(delta,k=len(cvs))) for _ in range(10000))
        summaries.append(dict(key=key,label=label,**average([mean_cv(e) for e in entries]),reviewers=judges,
                              paired_delta95=[draws[250], draws[9749]],p50_ms=median(e["ms"] for e in entries)))
    summary = dict(source=f"https://github.com/{REPO}/tree/{REV}",sha256=DIGEST,
        citation="N. Vanetik and G. Kogan (2023), Job Vacancy Ranking with Sentence Embeddings, Keywords, and Named Entities. Information 14(8), 468. https://doi.org/10.3390/info14080468",
        task="Rank the same 5 vacancies for each CV. Average valid human rankings within each CV, then average CVs equally. Reject repeated IDs. No fit on these labels.",
        notes="Primary metric is the share of correctly ordered job pairs. Top1 is exact agreement. nDCG@5 uses grades 4 to 0. Paired 95% bootstrap vs lexical over 30 CVs with the two raters together, conditional on these five jobs. MiniLM uses longest-first truncation to 512 tokens. No CVs, job descriptions or source rankings republished.",
        cvs=len(cvs),jobs=len(jobs),judges=len(human),models=summaries,api_cost=0,
        excluded_reviewer_cv=excluded,valid_rankings=len(cvs)*2-len(excluded),
        human_agreement=average([assess(a,b) for a,b in zip(*human) if valid(a) and valid(b)]))
    output=RUN.parent/"human-1"
    output.mkdir(exist_ok=False)
    write(output/"summary.json",summary)
    (output/"predictions.ndjson").write_bytes(b"".join(map(canonical,details)))
    print("Human agreement",summary["human_agreement"])
    for m in summaries:
        print(m["key"],m["pairwise"],m["top1"],m["paired_delta95"])


if __name__ == "__main__":
    evaluate()
