"""Verified local CPU assets and batched inference."""

import hashlib
import os
import urllib.request
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = Path(os.getenv("QUILL_MODELS", ROOT / "models"))
ENC = "all-MiniLM-L6-v2"
RANK = "ms-marco-MiniLM-L-6-v2"
FILES = {
    ENC + ".onnx": (
        ENC,
        "onnx/model_quantized.onnx",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    ),
    RANK + ".onnx": (
        RANK,
        "onnx/model_quantized.onnx",
        "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe",
    ),
    "tokenizer.json": (
        ENC,
        "tokenizer.json",
        "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
    ),
    "rank.json": (
        RANK,
        "tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
}


def check(download=False):
    for name, (repo, asset, expected) in FILES.items():
        p = MODELS / name
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == expected:
            continue
        if not download:
            raise RuntimeError("Run python -m app.models before starting Quill.")
        MODELS.mkdir(parents=True, exist_ok=True)
        print("Downloading", name, flush=True)
        with urllib.request.urlopen(
            f"https://huggingface.co/Xenova/{repo}/resolve/main/{asset}", timeout=120
        ) as r:
            data = r.read(30_000_000)
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError(f"Checksum mismatch for {name}. File not installed.")
        tmp = p.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(p)


@lru_cache(maxsize=2)
def model(ranking):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(
        str(MODELS / ("rank.json" if ranking else "tokenizer.json"))
    )
    tok.enable_truncation(max_length=320 if ranking else 256)
    tok.enable_padding()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return tok, ort.InferenceSession(
        str(MODELS / ((RANK if ranking else ENC) + ".onnx")),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )


def infer(items, ranking=False):
    import numpy as np

    tok, session = model(ranking)
    batches = []
    for i in range(0, len(items), 16):
        batch = tok.encode_batch(items[i : i + 16])
        feed = {
            key: np.array([getattr(t, attr) for t in batch], dtype=np.int64)
            for key, attr in [
                ("input_ids", "ids"),
                ("attention_mask", "attention_mask"),
                ("token_type_ids", "type_ids"),
            ]
        }
        out = session.run(None, {v.name: feed[v.name] for v in session.get_inputs()})[0]
        if ranking:
            batches.append(out.reshape(-1))
        else:
            vec = (out * feed["attention_mask"][:, :, None]).sum(axis=1)
            batches.append(
                (
                    vec / np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-9)
                ).astype("<f4")
            )
    return np.concatenate(batches)


if __name__ == "__main__":
    check(True)
    print("Verified both search models.")
