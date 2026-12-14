"""Rebuild a small fictional workspace, score retrieval, answers and citations."""

import json
import os
import platform
import secrets
import statistics
import sys
import tempfile

from fastapi.testclient import TestClient

from app import main, models, search, store

TRAVEL = "Travel Policy 2026.pdf"
HR = "Employee Handbook.pdf"
IT = "IT Standards.docx"
OCR = "Facilities Scan.png"
CASES = [
    ("What is the hotel reimbursement limit?", TRAVEL, 2, "5,000"),
    ("How much is the daily meal allowance?", TRAVEL, 2, "1,200"),
    ("When must I submit my travel expense claims?", TRAVEL, 2, "21 days"),
    ("Who must approve international travel?", TRAVEL, 1, "director"),
    ("What class of tickets does the travel desk book?", TRAVEL, 1, "economy"),
    ("How early should I book domestic flights?", TRAVEL, 1, "seven days"),
    ("How much annual leave do employees receive?", HR, 1, "24 days"),
    (
        "How long is maternity leave for employees with less than one year of service?",
        HR,
        1,
        "12 weeks",
    ),
    (
        "What is the maternity leave policy after at least one year of service?",
        HR,
        1,
        "20 weeks",
    ),
    ("How long is the probation period?", HR, 2, "90 days"),
    ("How many days can I work from home?", HR, 2, "three days"),
    ("What are the core working hours?", HR, 2, "10 AM to 4 PM"),
    ("When must I report a lost laptop?", IT, 1, "two hours"),
    ("When does guest Wi-Fi access expire?", IT, 1, "24 hours"),
    ("Are personal USB drives allowed on work computers?", IT, 1, "prohibited"),
    ("What authentication is required for remote access?", IT, 1, "Multi-factor"),
    ("When does the library open?", OCR, 1, "8 AM"),
    ("How long do visitor badges last?", OCR, 1, "6 hours"),
    ("How much can I spend on lodging for one night?", TRAVEL, 2, "5,000"),
    ("Is proof of payment needed for a taxi?", TRAVEL, 2, "receipt"),
    ("How many unused vacation days can I roll over?", HR, 1, "five days"),
    ("Who should I contact if my work computer goes missing?", IT, 1, "help desk"),
    (
        "What is the maximum time a visitor may use wireless internet?",
        IT,
        1,
        "24 hours",
    ),
    (
        "Who needs to sign off before I make a business trip reservation?",
        TRAVEL,
        1,
        "manager",
    ),
]
UNKNOWN = [
    "How much is the monthly internet stipend?",
    "When is the next public holiday?",
    "Who is the CEO?",
    "What is the policy on dental surgery?",
    "What is the share price?",
    "How much is the travel insurance limit?",
    "Who designed the logo?",
    "Where is the Singapore branch?",
]


def run():
    samples = []
    os.environ.pop("QUILL_LLM_URL", None)
    os.environ.pop("QUILL_LOCAL_QWEN", None)
    os.environ.pop("QUILL_HTTPS", None)
    os.environ["QUILL_HOSTS"] = "testserver"
    with tempfile.TemporaryDirectory() as d:
        os.environ["QUILL_DATA"] = d
        with TestClient(main.app, headers={"X-Quill": "1"}) as client:
            client.post(
                "/api/setup", json={"name": "owner", "password": secrets.token_hex(12)}
            ).raise_for_status()
            client.post("/api/demo").raise_for_status()
            with store.db() as c:
                rows = store.sources(
                    c, 1, [r["id"] for r in store.catalog(c, 1) if r["latest"]]
                )
            for q, name, page, expected in CASES:

                def correct(r):
                    return (
                        r["name"] == name
                        and r["page"] == page
                        and expected.lower() in r["quote"].lower()
                    )

                ranked = search.rank(q, rows)[:5]
                rank = next((i for i, r in enumerate(ranked, 1) if correct(r)), None)
                out = (
                    client.post("/api/ask", json={"question": q})
                    .raise_for_status()
                    .json()
                )
                refs = out["sources"]
                faithful = []
                for line in out["lines"]:
                    if line["ref"] is None:
                        continue
                    r = refs[line["ref"]]
                    doc = client.get("/api/documents/" + str(r["doc"])).json()
                    faithful.append(
                        line["text"] == r["quote"]
                        and r["quote"] in doc["pages"][r["page"] - 1]
                    )
                samples.append(
                    dict(
                        question=q,
                        expected=expected,
                        document=name,
                        page=page,
                        rank=rank,
                        answered=bool(refs),
                        hit=any(correct(r) for r in refs),
                        correct_refs=sum(map(correct, refs)),
                        refs=len(refs),
                        verbatim=sum(faithful),
                        ms=out["elapsed"],
                    )
                )
            unknown = []
            for q in UNKNOWN:
                o = (
                    client.post("/api/ask", json={"question": q})
                    .raise_for_status()
                    .json()
                )
                unknown.append(
                    dict(question=q, refused=not o["sources"], ms=o["elapsed"])
                )
    refs = sum(s["refs"] for s in samples)
    mean = lambda seq: round(statistics.mean(seq), 4)
    return dict(
        environment=f"Python {sys.version.split()[0]} on {platform.system()} {platform.machine()} · CPU · extractive · single client",
        corpus="6 fictional files, latest revisions, owner, 5 searchable documents",
        metrics=dict(
            recall_at_5=mean(bool(s["rank"]) for s in samples),
            mrr_at_5=mean(1 / s["rank"] if s["rank"] else 0 for s in samples),
            answer_hit_rate=mean(s["hit"] for s in samples),
            citation_precision=round(
                sum(s["correct_refs"] for s in samples) / max(1, refs), 4
            ),
            verbatim_support=round(
                sum(s["verbatim"] for s in samples) / max(1, refs), 4
            ),
            rejection_rate=mean(s["refused"] for s in unknown),
            median_ms=statistics.median(s["ms"] for s in samples + unknown),
        ),
        answerable=samples,
        unsupported=unknown,
    )


if __name__ == "__main__":
    report = run()
    (models.ROOT / "bench" / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(report["metrics"])
    print(
        "Review:",
        [s["question"] for s in report["answerable"] if not s["hit"]]
        + [s["question"] for s in report["unsupported"] if not s["refused"]],
    )
