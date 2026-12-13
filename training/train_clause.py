"""PyTorch training on the public synthetic training and development sets only."""
import hashlib
import json
import platform
import time
import torch
from pathlib import Path

from benchmarks.corpus import iter_groups
from jukebox.neural import VERSION as FORMAT, HIDDEN, WIDTH, learn_vocabulary, _prepare, _inputs


def encode(groups, common, table):
    features, grades = [], []
    for g in groups:
        query = _prepare(g["brief"], table)
        for row in g["rows"]:
            sentences = _inputs(query, row["text"], common)
            features.append([v + [float(i in active) for i in range(len(common))]
                             for v, active in sentences])
            grades.append(row["grade"])
    length = max(map(len, features))
    empty = [0.] * (WIDTH+len(common))
    valid = torch.tensor([[i < len(row) for i in range(length)] for row in features])
    x = torch.tensor([row + [empty]*(length-len(row)) for row in features])
    return (x.reshape(len(groups), 30, length, -1), valid.reshape(len(groups), 30, length),
            torch.tensor(grades).reshape(len(groups), 30))


def fingerprint(groups):
    return hashlib.sha256(b"".join((json.dumps(g, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False)+"\n").encode() for g in groups)).hexdigest()


def fit_network(folder):
    start = time.perf_counter()
    torch.manual_seed(314)
    torch.set_num_threads(1)
    train, dev = list(iter_groups("train")), list(iter_groups("dev"))
    common, table = learn_vocabulary(train)
    x, mask, grades = encode(train, common, table)
    dx, dmask, dg = encode(dev, common, table)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    x,mask,grades,dx,dmask,dg = [t.to(device) for t in (x,mask,grades,dx,dmask,dg)]
    net = torch.nn.Sequential(torch.nn.Linear(x.shape[-1], HIDDEN), torch.nn.Tanh(),
                              torch.nn.Linear(HIDDEN, 1, bias=False)).to(device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=.009, weight_decay=.01)
    discounts = 1/torch.log2(torch.arange(2,12, device=device).float())
    def score(batch, present):
        return net(batch).squeeze(-1).masked_fill(~present, -1.e4).amax(-1)
    def dcg(g):
        return ((2.**g[:, :10] - 1)*discounts).sum(1)
    best, state, trace = -1, None, []
    for epoch in range(1, 41):
        losses = []
        for ids in torch.randperm(len(x), device=device).split(64):
            pred = score(x[ids], mask[ids])
            y = grades[ids]
            weight = (2.**y.unsqueeze(2) - 2.**y.unsqueeze(1)).clamp(min=0.)
            margins = pred.unsqueeze(2)-pred.unsqueeze(1)
            loss = (torch.nn.functional.softplus(-margins)*weight).sum() / weight.sum()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.detach())
        with torch.inference_mode():
            ranks = score(dx, dmask).argsort(descending=True, stable=True)
            metric = (dcg(dg.gather(1, ranks)) / dcg(dg.sort(descending=True).values)).mean().item()
        trace.append(dict(epoch=epoch, loss=torch.stack(losses).mean().item(), dev_ndcg10=metric))
        if metric > best:
            best, selected = metric, epoch
            state = {k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
        if epoch-selected >= 7:
            break
    model = dict(format=FORMAT, common=common, associations=table, weights=state["0.weight"].tolist(),
                 bias=state["0.bias"].tolist(), output=state["2.weight"][0].tolist())
    history = dict(python=platform.python_version(), torch=str(torch.__version__), device=device, seed=314,
                   train_sha256=fingerprint(train), dev_sha256=fingerprint(dev),
                   best_epoch=selected, best_dev_ndcg10=best, trace=trace, seconds=time.perf_counter()-start)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, obj in (("clause",model), ("clause_history",history)):
        file = folder / (name+".json")
        with file.open("x",encoding="utf-8") as stream:
            json.dump(obj, stream, separators=(",",":"), sort_keys=True, allow_nan=False)
    print("Selected", selected, "dev", best, "device", device, "time", history["seconds"])


if __name__ == "__main__":
    import sys
    fit_network(sys.argv[1])
