"""Optional on-device Qwen inference. No inference service or API key needed."""

import hashlib
import os
import threading
import urllib.request
from functools import lru_cache

from .models import MODELS

PATH = MODELS / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
URL = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/" + PATH.name
EXPECTED = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
LOCK = threading.Lock()


def valid(p):
    if not p.is_file():
        return False
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == EXPECTED


def install():
    if valid(PATH):
        return
    PATH.parent.mkdir(exist_ok=True, parents=True)
    part = PATH.with_suffix(".part")
    print("Downloading optional Qwen model (491 MB)...", flush=True)
    with urllib.request.urlopen(URL, timeout=180) as src, part.open("wb") as dest:
        while block := src.read(1024 * 1024):
            dest.write(block)
            if dest.tell() > 500_000_000:
                raise ValueError("Unexpected model size")
            if dest.tell() % (32 * 1024 * 1024) == 0:
                print(dest.tell() // 1_000_000, "MB", flush=True)
    if not valid(part):
        raise ValueError("Qwen checksum mismatch. Run setup again.")
    part.replace(PATH)


@lru_cache(maxsize=1)
def engine():
    from llama_cpp import Llama

    if not valid(PATH):
        raise RuntimeError("Run python -m app.local first.")
    return Llama(
        model_path=str(PATH),
        n_ctx=4096,
        n_threads=min(os.cpu_count() or 2, 4),
        chat_format="chatml",
        verbose=False,
    )


def complete(payload):
    with LOCK:
        return engine().create_chat_completion(
            messages=payload["messages"],
            temperature=0,
            max_tokens=payload["max_tokens"],
        )


if __name__ == "__main__":
    install()
