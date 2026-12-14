# Components and reproducibility

Northstar and all sample policies, amounts, permissions and examples are fictional. The samples demonstrate retrieval behavior and are unsuitable for use as real policies. Third-party components retain their respective licenses. Model files download separately at setup.

| Resource | Use |
| --- | --- |
| [MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2) | Quantized ONNX encoder and tokenizer, mean pooling and L2 normalization |
| [MS MARCO MiniLM](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2) | Quantized ONNX cross-encoder and tokenizer |
| [Qwen2.5 0.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) | Optional Q4_K_M model for constrained generation |
| [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) | CPU inference for the optional Qwen integration |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | OCR for images and scanned pages |
| [PDFium bindings](https://github.com/pypdfium2-team/pypdfium2) | Local PDF text and image extraction |

The downloader verifies SHA-256 digests before model installation. If an upstream file changes, review the source and rerun tests before accepting a new digest. Direct dependencies are pinned in the requirements files. The additional Windows wheel targets CPython 3.12 on x64. The recorded Linux local model smoke test used llama-cpp-python 0.3.16. The Windows launcher targets its prebuilt 0.3.19 wheel.

## What the metrics measure

The evaluator builds a fresh workspace with all six sample files. It searches the five current revisions with administrator permissions. The private finance brief participates in retrieval. Each answerable test specifies an expected file name, page or section, and identifying text. The first top-five passage matching all three determines reciprocal rank. Answers are counted as hits when at least one emitted excerpt meets that criterion. Citation precision counts matching excerpts divided by all emitted excerpts. Verbatim source support checks the response against both the returned quote and the extracted source. Declined questions are excluded from the citation denominators. The unsupported set is scored separately by the absence of citations.

Timing uses elapsed server time during a warm single-client run. Model downloads, indexing, startup, client rendering and network overhead are excluded. Reported local generation timings and token counts come from a separate four-question smoke run. These checks use a narrow synthetic corpus. Independent validation remains necessary.

## Local verification record

The integration suite covers authentication, setup replay, same-origin protections, role enforcement, private sources, revocation, history isolation, file deletion, scoped search, follow-ups, OCR, evidence checking, model-cost handling, uploads and comparison. The browser smoke test exercises account setup, demo loading, search, citations, a follow-up, revision comparison, reading, summary, upload, member creation, usage and logout. Desktop and mobile-width screenshots are included. [GitHub Actions verified](https://github.com/AK-Dev70/Quill-Document-Intelligence/actions/runs/49274550254) the Python tests and benchmark on Windows and Linux. The Docker image also built and passed the health check. Windows desktop launchers and the optional Qwen Windows wheel still need a native desktop test.
