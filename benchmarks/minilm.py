"""Optional pretrained int8 cross-encoder challenger. No weight files enter source control."""
import hashlib
from pathlib import Path
from urllib.request import urlopen

BASE = "cross-encoder/ms-marco-MiniLM-L6-v2"
REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
FILES = {
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "onnx/model_quint8_avx2.onnx": "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
}
CACHE = Path(__file__).resolve().parents[1] / ".local/rank-minilm"


def weights(download=False):
    paths = []
    for file, digest in FILES.items():
        path = CACHE / Path(file).name
        if download and not path.exists():
            path.parent.mkdir(exist_ok=True, parents=True)
            with urlopen(f"https://huggingface.co/{BASE}/resolve/{REVISION}/{file}", timeout=90) as src:
                content = src.read()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("Downloaded model checksum mismatch")
            path.write_bytes(content)
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Run python -m benchmarks.minilm to obtain the verified weights.")
        paths.append(path)
    return paths


class MiniLM:
    def __init__(self):
        import onnxruntime as rt
        from tokenizers import Tokenizer

        vocab, checkpoint = weights()
        self.tokenizer = Tokenizer.from_file(str(vocab))
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding()
        options = rt.SessionOptions()
        options.intra_op_num_threads = 6
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.model = rt.InferenceSession(str(checkpoint), options, providers=["CPUExecutionProvider"])

    def score_many(self, brief, texts):
        import numpy as np
        batch = self.tokenizer.encode_batch([(brief, t) for t in texts])
        if any(len(e.ids) > 512 for e in batch):
            raise ValueError("Pair exceeds MiniLM context.")
        inputs = {key: np.asarray([getattr(e, attr) for e in batch], dtype=np.int64)
                  for key, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                    ("token_type_ids", "type_ids"))}
        return self.model.run(None, inputs)[0].reshape(-1).tolist()


if __name__ == "__main__":
    print(weights(download=True))
