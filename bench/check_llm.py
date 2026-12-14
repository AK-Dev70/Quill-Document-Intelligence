"""Run actual local generation against the demo. Never sends a request to a provider."""

import json
import os
import secrets
import tempfile

from fastapi.testclient import TestClient

from app.main import app
from app.models import ROOT


def run():
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(
            QUILL_LOCAL_QWEN="1",
            QUILL_DATA=d,
            QUILL_HOSTS="testserver",
            QUILL_HTTPS="0",
        )
        with TestClient(app, headers={"X-Quill": "1"}) as client:
            client.post(
                "/api/setup", json={"name": "owner", "password": secrets.token_hex(12)}
            ).raise_for_status()
            client.post("/api/demo").raise_for_status()
            results = []
            for q in [
                "What is the hotel reimbursement limit?",
                "How much is the daily meal allowance?",
                "How long is maternity leave for employees with less than one year of service?",
                "What is the stock price?",
            ]:
                t = (
                    client.post("/api/ask", json={"question": q})
                    .raise_for_status()
                    .json()
                )
                results.append({k: v for k, v in t.items() if k != "thread"})
                print(t["mode"], t["tokens"], t["elapsed"], t["lines"], flush=True)
            (ROOT / "bench" / "local_llm_results.json").write_text(
                json.dumps(results, indent=2) + "\n", encoding="utf8"
            )


if __name__ == "__main__":
    run()
