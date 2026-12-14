# Quill · Enterprise Document Intelligence

Search internal documents, check every answer against its source and compare policy revisions. Quill runs on a CPU and includes six fictional Northstar documents for a reproducible demonstration.

[Explore the interactive walkthrough](https://ak-dev70.github.io/Quill-Document-Intelligence/) · [Download the project](https://github.com/AK-Dev70/Quill-Document-Intelligence/archive/refs/heads/main.zip) · [View build checks](https://github.com/AK-Dev70/Quill-Document-Intelligence/actions)

The walkthrough uses four recorded examples. Run the app locally to upload files and ask your own questions.

**Project owner** · [Aniket Kumar Shaw](https://www.linkedin.com/in/aniket-kumar-shaw07/)

![Quill workspace with three suggested questions](docs/workspace.png)

## The problem

A travel desk receives a question about hotel reimbursements. The shared folder contains two nearly identical policies. The older document sets a lower limit, and a separate finance brief is private. A useful answer must select the right revision, respect the employee's permissions and show where the amount came from.

Quill filters documents by account before ranking passages. Ask “What is the hotel reimbursement limit?” and open the citation. Ask “What about 2025?” in the same chat to see the previous limit. Use **Compare** for a side-by-side review.

![Highlighted evidence for the hotel limit](docs/citation.png)

## Run locally

For 64-bit Windows with Python 3.12, extract the project and open **Start Quill.cmd**. Follow [START_HERE.txt](START_HERE.txt). To use the optional local language model, stop the first launcher and run **Start with Qwen.cmd**. Both launchers download their dependencies on first use.

For a Python 3.12 terminal on Linux, macOS or Windows, run this from the project root.

```bash
python launch.py
```

Open [the local app](http://127.0.0.1:8765), create the first administrator, and choose **Load demo documents**. For a Docker build use `docker compose up --build`. Docker uses a separate persistent volume and the default extractive mode. Stop it with `docker compose down`.

## What the application does

| Capability | Implementation |
| --- | --- |
| Ingestion | PDFium for PDF text, RapidOCR for image-only PDF pages and PNG/JPEG, python-docx for paragraphs and tables, UTF-8 for text and Markdown |
| Retrieval | Sentence passages, 384-dimensional MiniLM embeddings, exact cosine ranking, BM25 keyword scores and an MS MARCO cross-encoder |
| Answers | Extractive answers by default, optional local Qwen or an explicit chat-completions endpoint, per-claim citations, refusal and source fallback |
| Review | Clickable highlighted excerpts, extractive summaries and semantic version comparison with possible conflicts flagged |
| Accounts | Administrator, editor and reader roles. Owner-only private files and workspace sharing. One account's chat history stays separate |
| Operations | FastAPI with a local HTML, CSS and JavaScript client, SQLite with vector blobs, usage reporting, Docker Compose and a GitHub Actions test workflow |

## How a question is answered

```mermaid
flowchart TD
  A[File upload] --> B{Text present?}
  B -->|Yes| C[Extract and split]
  B -->|Scanned page| D[OCR]
  D --> C
  C --> E[SQLite passages and embeddings]
  Q[Question and recent context] --> F[Check permissions and revision]
  E --> F
  F --> G[BM25 and cosine search]
  G --> H[Cross-encoder reranking]
  H --> I{Enough evidence?}
  I -->|No| J[Decline]
  I -->|Yes| K{Generation enabled?}
  K -->|No| L[Quoted passages]
  K -->|Yes| M[Generate and check claims]
  M -->|Check fails| L
  M -->|Pass| N[Answer with citations]
  L --> N
```

The hybrid score weights cosine similarity at 63% and normalized BM25 at 37%. The cross-encoder rescores up to 18 candidates. The app uses relevance thresholds and checks opposing conditions. **Find passages** returns the top five results without presenting them as answers. A simple context rule carries the preceding question into short follow-ups. Compound questions with a second interrogative can draw on multiple documents.

For generated answers, the app checks source indices, numbers, selected qualifiers and content words. An invalid reply falls back to excerpts. These checks can miss changes in meaning. Always open the sources when accuracy matters.

![Two travel policy revisions compared](docs/comparison.png)

## Measured results

The [evaluation output](bench/results.json) records 24 answerable questions and 8 unsupported questions over the fictional demo. This is a small development benchmark. Some examples informed the thresholds. It does not estimate accuracy on unseen enterprise data.

| Metric | Observed |
| --- | ---: |
| Expected evidence in top 5 | 24/24 |
| Mean reciprocal rank at 5 | 1.00 |
| Answers containing expected evidence | 20/24 |
| Unsupported questions declined | 8/8 |
| Citation precision on emitted answers | 100% |
| Verbatim source support on emitted answers | 100% |
| Median server time for 32 warm, extractive requests | 65 ms |

The four abstentions involved lodging, taxi receipts, a missing work computer and guest internet. Search ranked the expected passage first in each case. The answer threshold still rejected them. Inspect [individual results](bench/results.json) before quoting metrics.

A [separate on-device Qwen run](bench/local_llm_results.json) recorded three checked answers and one refusal. The extractive benchmark does not measure generated-answer faithfulness. Verbatim support checks whether quoted text appears on its cited page. It cannot establish whether a policy is true or applicable.

## Reproduce the tests

Use Python 3.12 in a virtual environment. The commands below assume that environment is active. They use temporary workspaces. The benchmark commands replace their JSON reports.

```bash
python -m pip install -r requirements-dev.txt
python -m app.models
python -m pytest -q
python -m bench.run
```

After local Qwen setup, run `python -m bench.check_llm` in that environment. For the optional browser test, install `playwright`, run `python -m playwright install chromium` and then `python tests/browser_smoke.py`. Add `--capture` to refresh the screenshots. The browser test needs port 8814 free.

## Design limits and next steps

This portfolio app targets small trusted workspaces and English-language documents. SQLite stores embeddings alongside passages. Each query scans authorized vectors in memory. Large libraries would benefit from a permission-aware vector index and background workers. The comparison uses similarity and wording rules. A flag calls for review, and a missing flag does not imply agreement.

The application defaults to loopback. It has no managed identity provider, automated password recovery, application-level database encryption, malware scanner or external security audit. Keep it private until the [deployment and security checklist](docs/OPERATIONS.md) is addressed. GitHub stores this source. Hosting the running service requires a Python or container runtime with persistent storage.

## Implementation map

- [Document extraction](app/ingest.py), [model setup](app/models.py) and [local Qwen](app/local.py)
- [Retrieval and verification](app/search.py), [storage](app/store.py) and [API](app/main.py)
- [Browser client](app/static), [system tests](tests/test_system.py) and [benchmark](bench/run.py)
- [Configuration and API guide](docs/OPERATIONS.md) and [third-party components](docs/COMPONENTS.md)
