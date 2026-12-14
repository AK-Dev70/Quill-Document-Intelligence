"""Integration tests always use a temporary installation and generated credentials."""

import io
import secrets

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import ingest, main, models, search, store

HEAD = {"X-Quill": "1"}


def login(client, name, password):
    client.post(
        "/api/login", json=dict(name=name, password=password)
    ).raise_for_status()


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("QUILL_DATA", str(tmp_path_factory.mktemp("test")))
    patch.setenv("QUILL_HOSTS", "testserver")
    patch.delenv("QUILL_LLM_URL", raising=False)
    patch.delenv("QUILL_LOCAL_QWEN", raising=False)
    patch.delenv("QUILL_HTTPS", raising=False)
    pw = secrets.token_hex(16)
    with (
        TestClient(main.app, headers=HEAD) as owner,
        TestClient(main.app, headers=HEAD) as reader,
        TestClient(main.app, headers=HEAD) as editor,
    ):
        owner.post(
            "/api/setup", json=dict(name="owner", password=pw)
        ).raise_for_status()
        for name, client in (("reader", reader), ("editor", editor)):
            owner.post(
                "/api/users", json=dict(name=name, password=pw, role=name)
            ).raise_for_status()
            login(client, name, pw)
        owner.post("/api/demo").raise_for_status()
        files = {d["name"]: d["id"] for d in owner.get("/api/documents").json()}
        yield owner, reader, editor, files
    patch.undo()


def ask(c, q, **kw):
    return c.post("/api/ask", json=dict(question=q, **kw)).raise_for_status().json()


def test_login_setup_csrf(workspace):
    with TestClient(main.app) as client:
        assert client.get("/api/documents").status_code == 401
        assert client.post("/api/setup", json={}).status_code == 403
        assert (
            client.post(
                "/api/setup", headers=HEAD, json=dict(name="abc", password="x" * 12)
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/login", headers=HEAD, json=dict(name="owner", password="x" * 12)
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/logout", headers={**HEAD, "Sec-Fetch-Site": "cross-site"}
            ).status_code
            == 403
        )


def test_reader_cannot_edit(workspace):
    _, r, _, f = workspace
    assert r.get("/api/users").status_code == 403
    assert r.post("/api/documents", files={"file": ("x.txt", b"A")}).status_code == 403
    assert (
        r.delete("/api/documents/" + str(f["Employee Handbook.pdf"])).status_code == 403
    )


def test_private_pre_filter_and_endpoints(workspace, monkeypatch):
    owner, r, _, f = workspace
    did = f["Finance Brief.txt"]
    assert "8,750,000" in str(
        ask(owner, "What is the operating budget for Project Cedar?")
    )
    assert "Finance Brief" not in r.get("/api/documents").text
    for path in [f"documents/{did}", f"summary/{did}", f"compare?left={did}&right=1"]:
        assert r.get("/api/" + path).status_code == 404
    assert r.post("/api/ask", json=dict(question="budget", doc=did)).status_code == 404
    orig = search.rank

    def verify(q, rows):
        assert all(x["doc"] != did for x in rows)
        return orig(q, rows)

    monkeypatch.setattr(search, "rank", verify)
    assert not ask(r, "What is the operating budget for Project Cedar?", versions=True)[
        "sources"
    ]


def test_revoke_and_clean_history(workspace):
    o, r, e, f = workspace
    d = (
        e.post(
            "/api/documents",
            files={
                "file": ("pilot.txt", b"The solar pilot starts on Tuesday morning.")
            },
            data={"access": "workspace"},
        )
        .raise_for_status()
        .json()["id"]
    )
    path = f"/api/documents/{d}"
    assert o.delete(path).status_code == 403
    t = ask(r, "When does the solar pilot start?", doc=d)
    assert t["sources"]
    hist = "/api/history/" + t["thread"]
    assert not o.get(hist).json() and r.get(hist).json()
    e.patch(path, json={"access": "private"}).raise_for_status()
    assert not r.get(hist).json()
    assert r.get(path).status_code == 404 and o.get(path).status_code == 404
    e.delete(path).raise_for_status()
    assert e.get(path).status_code == 404
    with store.db() as c:
        assert not c.execute("SELECT * FROM chunks WHERE doc=?", (d,)).fetchall()


def test_latest_and_followup(workspace):
    o, r, _, f = workspace
    a = ask(r, "What is the hotel reimbursement limit?")
    assert a["sources"][0]["page"] == 2 and "5,000" in a["lines"][0]["text"]
    b = ask(r, "What about 2025?", thread=a["thread"])
    assert "4,000" in b["lines"][0]["text"]
    h = "/api/history/" + b["thread"]
    assert len(r.get(h).json()) == 2
    r.delete(h).raise_for_status()
    assert not r.get(h).json()


def test_conditions_and_refusal(workspace):
    _, r, _, _ = workspace
    assert not ask(r, "How much is the travel insurance limit?")["sources"]
    t = ask(
        r,
        "How long is maternity leave for employees with less than one year of service?",
    )
    assert len(t["sources"]) == 1 and "12 weeks" in t["sources"][0]["quote"]


def test_multi_document(workspace):
    _, r, _, _ = workspace
    t = ask(r, "What is the hotel limit and how soon must I report a lost laptop?")
    assert {x["name"] for x in t["sources"]} == {
        "Travel Policy 2026.pdf",
        "IT Standards.docx",
    }


def test_summary_diff_ocr(workspace):
    _, r, _, f = workspace
    old, new = f["Travel Policy 2025.pdf"], f["Travel Policy 2026.pdf"]
    t = r.get(f"/api/compare?left={old}&right={new}").json()
    assert sum(item["label"] == "Potential conflict" for item in t["changes"]) >= 3
    assert r.get(f"/api/summary/{new}").json()["sources"]
    ocr = r.get("/api/documents/" + str(f["Facilities Scan.png"])).json()
    assert ocr["ocr"] == [1] and "8 AM" in ocr["pages"][0]


def test_scanned_pdf():
    buf = io.BytesIO()
    with Image.open(models.ROOT / "samples" / "Facilities Scan.png") as im:
        im.save(buf, "PDF", resolution=144)
    pages, used, unit = ingest.parse("scanned.pdf", buf.getvalue())
    assert "library" in pages[0] and used == [1] and unit == "Page"


def test_invalid_and_duplicate(workspace):
    o, _, _, _ = workspace
    for name, body in [
        ("bad.pdf", b"pdf?"),
        ("unsafe.exe", b"abc"),
        ("empty.md", b" "),
        ("x.docx", b"test"),
    ]:
        assert o.post("/api/documents", files={"file": (name, body)}).status_code == 422
    assert (
        o.post(
            "/api/documents", files={"file": ("Finance Brief.txt", b"another sentence")}
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "answer,accepted",
    [
        (
            "[1] The hotel reimbursement limit is INR 5,000 per night for domestic business travel.",
            True,
        ),
        ("[4] It is INR 5,000.", False),
        ("[1] It is INR 9,000.", False),
        ("[1] The hotel reimbursement limit is not INR 5,000.", False),
    ],
)
def test_llm_verifier_and_cost(workspace, monkeypatch, answer, accepted):
    _, r, _, _ = workspace
    monkeypatch.setenv("QUILL_LLM_URL", "http://127.0.0.1:8888/mock")
    monkeypatch.setenv("QUILL_INPUT_USD", "1")
    monkeypatch.setenv("QUILL_OUTPUT_USD", "2")

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": answer}}],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                },
            }

    def call(url, **kwargs):
        assert "Cedar" not in str(kwargs["json"])
        return Reply()

    monkeypatch.setattr(search.httpx, "post", call)
    t = ask(r, "What is the hotel reimbursement limit?")
    assert ("checked" in t["mode"]) == accepted
    assert (
        "5,000" in t["lines"][0]["text"]
        and t["tokens"] == 120
        and t["cost"] == pytest.approx(0.00014)
    )


def test_ranked_passages_and_privacy(workspace):
    _, r, _, f = workspace
    path = "/api/search"
    t = (
        r.post(path, json={"question": "lodging for one night"})
        .raise_for_status()
        .json()
    )
    assert "5,000" in t[0]["quote"] and "embedding" not in t[0]
    assert (
        r.post(
            path, json={"question": "Cedar", "doc": f["Finance Brief.txt"]}
        ).status_code
        == 404
    )
    assert "Cedar" not in r.post(path, json={"question": "Cedar"}).text
