"""Static printable auxiliary test. This task ranks vacancies for a CV."""
from html import escape
import json
from pathlib import Path

RUN = Path(__file__).parent/"runs"/"human-1"


def build():
    data = json.loads((RUN/"summary.json").read_bytes())
    rows = []
    for m in sorted(data['models'],key=lambda m:-m['pairwise']):
        a,b=m['reviewers']
        left,right=m['paired_delta95']
        rows.append(f"""<tr><th>{escape(m['label'])}</th><td>{m['pairwise']:.1%}</td>
             <td>{a['pairwise']:.1%}</td><td>{b['pairwise']:.1%}</td><td>{m['top1']:.1%}</td>
             <td>{m['ndcg5']:.4f}</td><td>{left:+.1%} to {right:+.1%}</td></tr>""")
    html=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Jukebox · Published vacancy rankings</title>
    <style>body{{font:16px/1.55 system-ui;color:#25212e;max-width:1080px;margin:6vw auto;padding:0 24px}}
    h1{{font-size:clamp(29px,4vw,46px);line-height:1.12}} small,a{{color:#6b1cbe}} section{{overflow:auto}}
    p{{max-width:84ch;color:#585466}}table{{width:100%;border-collapse:collapse;text-align:right;font-size:14px}}
    th,td{{padding:14px 9px;border-bottom:1px solid #ede9ec;white-space:nowrap}} th:first-child{{text-align:left}}
    tbody tr:first-child{{background:#f4effe}}header{{background:#f4effe;padding:16px;border-radius:10px}}</style>
    <small>JUKEBOX / MODEL LAB &nbsp; · &nbsp; AUXILIARY STUDY</small>
    <h1>Which vacancy fits a résumé?</h1><p>Each query is one anonymized résumé. The model ranks five job listings.
    This study measures the reverse of sourcing candidates from a hiring brief. It cannot validate a recruiter’s shortlist.</p>
    <header>30 résumés &nbsp; · &nbsp; 5 shared vacancies &nbsp; · &nbsp; {data['valid_rankings']} valid human rankings &nbsp; · &nbsp; 8 fixed models</header>
    <h2>Agreement with human judgments</h2>
    <section><table><thead><tr><th>Model</th><th>Pairs</th><th>Rater 1</th><th>Rater 2</th><th>Top choice</th>
    <th>nDCG@5</th><th>Pair change · 95% CI</th></tr></thead><tbody>{''.join(rows)}</tbody></table></section>
    <p>Each ranking has ten job pairs. The primary metric counts how often the model and the reviewer order a pair the same way.
    Average over valid reviewers for each résumé, then over résumés. Chance agreement is 50%.
    The interval compares each model with keyword overlap using 10,000 paired bootstrap draws, resampling résumés.</p>
    <h2>What limits this test?</h2><p>Rater 1 repeated job IDs on résumés 9 and 28. We excluded those two rankings and kept the other rater’s judgments.
    On the 28 valid pairs of rankings the reviewers agreed on {data['human_agreement']['pairwise']:.1%} of job pairs and
    {data['human_agreement']['top1']:.1%} of top choices. The same vacancies recur across all queries.
    No model trained on these labels. MiniLM truncated long inputs at 512 tokens.</p>
    <p>Source · <a href="{escape(data['source'])}">Published dataset</a> ·
    <a href="https://doi.org/10.3390/info14080468">{escape(data["citation"].split(" https:")[0])}</a></p></html>"""
    (RUN/"report.html").write_bytes(html.encode())


if __name__ == "__main__":
    build()
