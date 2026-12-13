"""Bundle the three portable source files as a self-contained synthetic training notebook."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cells():
    for name in ("benchmarks/corpus.py", "jukebox/neural.py", "training/train_clause.py"):
        source = (ROOT / name).read_text(encoding="utf-8")
        if name == "training/train_clause.py":
            source = source.split('if __name__ == "__main__"')[0]
            source = source.replace("from benchmarks.corpus import iter_groups", "")
            source = source.replace("from jukebox.neural import VERSION as FORMAT, HIDDEN, WIDTH, learn_vocabulary, _prepare, _inputs",
                                    "FORMAT = NETWORK_VERSION")
            source += '\nfit_network("clause-run")\n'
        if name == "jukebox/neural.py":
            source = source.replace("VERSION", "NETWORK_VERSION")
        yield source


if __name__ == "__main__":
    notebook = dict(nbformat=4, nbformat_minor=5, metadata={"kernelspec":{
        "display_name":"Python 3", "name":"python3", "language":"python"}}, cells=[
        dict(cell_type="markdown", id="intro", metadata={}, source=[
            "# Jukebox · synthetic evidence network\n",
            "In a fresh Colab runtime, run all cells. CPU is sufficient. This trains on 72,000 fictional passages "
            "and chooses an epoch on 10,800 development passages. Download both JSON files from clause-run. "
            "Use the separate local evaluator for the final test. No credentials, user files or Drive access required."
        ])] + [dict(cell_type="code", id=f"source-{i}", execution_count=None, metadata={}, outputs=[],
                    source=s.splitlines(keepends=True)) for i,s in enumerate(cells())])
    (ROOT / "training/clause_colab.ipynb").write_text(json.dumps(notebook, indent=1), encoding="utf-8")
