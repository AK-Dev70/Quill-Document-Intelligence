# Operating Quill

## First use and storage

Keep the server on a trusted loopback interface while creating the first account. The first person who completes setup becomes the administrator. Only that account can create readers and editors. A reader can inspect accessible files, ask questions, compare versions and view personal history. Editors and administrators can upload files, change visibility and delete files they own. Even the administrator cannot read another user's private file through the app.

The server stores extracted text, embeddings, sessions, password hashes, usage and chat history in `data/quill.sqlite3`. File uploads are parsed without retaining the original binary in the database. Preserve your originals separately. PDF page numbers count from the first physical page. Word, Markdown and plain text use approximate sections. The source viewer displays extracted text. Check OCR, complex layouts and tables against originals.

For a backup, stop the application and copy the entire data directory to encrypted storage. Restore that folder with the service stopped. Use a separate backup for the Compose volume. Avoid concurrent writers across multiple app instances. The app has no password recovery flow.

## File and revision rules

- The upload limit is 10 MiB per file. PDFs are limited to 100 pages and at most 15 OCR pages. The app runs PDF OCR when fewer than 12 readable characters are found on a page. Mixed text-and-image pages can lose image content.
- A file may contain up to 200,000 extracted characters and 1,200 indexed passages. Images are limited to 16 megapixels. Split larger files or export complex documents to searchable PDF.
- For a revision, use the same owner and series with a higher positive integer. Only one file per revision is allowed. Latest means the highest visible number. An explicit four-digit year selects matching year revisions alongside ordinary numbered documents. Select a single document or all versions to override this behavior.
- Changing a document to private or deleting it clears chats that cited it, including the owner's linked chats. Usage aggregates remain. Anyone who previously viewed a file may still have a copy.

## Configuration

Set environment variables before launching. No configuration file is required. The application does not load a .env file automatically.

| Variable | Purpose |
| --- | --- |
| QUILL_DATA | Path to the private SQLite directory |
| QUILL_MODELS | Path for downloaded models |
| QUILL_PORT | Python launcher's port, default 8765 |
| QUILL_NO_BROWSER | Set to 1 to skip auto-opening the browser |
| QUILL_LOCAL_QWEN | Set to 1 for local Qwen after its installation. Overrides remote settings |
| QUILL_LLM_URL | Full compatible chat-completions URL, HTTPS or loopback HTTP |
| QUILL_LLM_MODEL | Model identifier for that endpoint |
| QUILL_LLM_KEY | Optional bearer token, held on the server |
| QUILL_INPUT_USD and QUILL_OUTPUT_USD | Provider input and output prices in USD per million tokens |
| QUILL_HOSTS | Comma-separated trusted hostnames without ports |
| QUILL_HTTPS | Set to 1 to require secure cookies when served through HTTPS |

The optional external model receives the question, any previous question used for context and selected excerpts, including private passages when authorized. Use a provider only with explicit approval for that data. Without a model endpoint or Qwen, answers are extractive. The base and on-device modes use local inference after setup. No external model key is included.

For a local chat-completions server already running on port 8080, a PowerShell example is below.

```powershell
$env:QUILL_LLM_URL = "http://127.0.0.1:8080/v1/chat/completions"
$env:QUILL_LLM_MODEL = "local"
py -3.12 launch.py
```

The built-in Qwen launcher needs no separate inference service. The Windows launcher uses a pinned CPU wheel. Linux installations of the optional runtime may need CMake and a C++ toolchain. The default Docker image includes only the search stack. A container's loopback address refers to the container itself.

## REST API

The FastAPI schema is at `/openapi.json`. Pass `X-Quill: 1` on every write and use the session cookie returned by setup or login. Sessions last eight hours. GET requests use the same session cookie except for health, status and static files. The request body is JSON except for file uploads.

| Method | Path | Input or result |
| --- | --- | --- |
| GET | /health, /api/status | Health or initialization and signed-in account |
| POST | /api/setup, /api/login | name, password |
| POST | /api/logout | End this session |
| GET, POST | /api/users | Admin list or create with name, password and role |
| POST | /api/demo | Load missing sample revisions as administrator |
| GET, POST | /api/documents | List visible files or send multipart file, series, revision and access |
| GET, PATCH, DELETE | /api/documents/{id} | Read text, change access or remove |
| POST | /api/ask | question, optional doc, versions and thread |
| POST | /api/search | question, optional doc and versions. Returns ranked evidence |
| GET | /api/summary/{id} | Up to six diverse passages |
| GET | /api/compare?left=5&right=6 | Use actual IDs to compare aligned passages |
| GET | /api/history | Up to 50 recent conversations |
| GET, DELETE | /api/history/{thread} | Read or delete your conversation |
| GET | /api/usage | Personal aggregate requests, reported tokens, estimated charges and latency |

Request example after creating an account and loading the sample documents.

```python
from getpass import getpass
import httpx

with httpx.Client(
    base_url="http://127.0.0.1:8765", headers={"X-Quill": "1"}, timeout=90
) as c:
    c.post(
        "/api/login", json={"name": input("Username "), "password": getpass()}
    ).raise_for_status()
    first = (
        c.post("/api/ask", json={"question": "What is the hotel reimbursement limit?"})
        .raise_for_status()
        .json()
    )
    print(first["lines"], first["sources"])
    again = c.post(
        "/api/ask", json={"question": "What about 2025?", "thread": first["thread"]}
    ).raise_for_status()
    print(again.json()["lines"])
    c.post("/api/logout", json={}).raise_for_status()
```

## GitHub and deployment review

The source archive includes the browser client, backend, tests, evaluation reports, example data, launchers, Compose file and workflow. Keep models, credentials, private records, virtual environments and local databases out of Git. The workflow runs on push, pull requests and manual dispatch. It tests Windows and Linux, records evaluation JSON, then builds and health-checks the container. It has read-only repository permissions. GitHub Pages separately serves the static walkthrough from the docs directory on main. Only place public material in that directory. The walkthrough uses previously recorded answers and never receives user documents.

Before serving other people, review access policies and provider terms. Initialize the administrator privately, restrict allowed hosts, configure TLS and secure cookies, and protect the service with managed authentication and rate limits. Enforce body limits and timeouts at the proxy, isolate untrusted file processing, provision encrypted storage, test restore procedures and audit access. Benchmark on representative held-out documents before setting operational targets. A GitHub push alone does not host FastAPI.
