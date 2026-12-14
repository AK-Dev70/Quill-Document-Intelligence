"""Extract page text without retaining original files. Serialize PDFium and OCR."""

import io
import re
import threading
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from docx import Document
from PIL import Image, ImageOps

LOCK = threading.Lock()
LIMIT = 10 * 1024 * 1024
PIXELS = 16_000_000


@lru_cache(maxsize=1)
def reader():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def scan(im):
    if im.width * im.height > PIXELS:
        raise ValueError("Image exceeds 16 megapixels.")
    rgb = ImageOps.exif_transpose(im).convert("RGB")
    result, _ = reader()(np.asarray(rgb)[:, :, ::-1].copy())
    return "\n".join(row[1] for row in (result or []))


def sections(text):
    parts = []
    while text:
        n = len(text)
        if n > 2600:
            n = max(text.rfind("\n", 0, 2600), text.rfind(". ", 0, 2600)) + 1
            if n < 1000:
                n = 2600
        parts.append(text[:n])
        text = text[n:]
    return parts


def parse(name, body):
    ext = Path(name).suffix.lower()
    if not body or len(body) > LIMIT:
        raise ValueError("Choose a non-empty file up to 10 MB.")
    used = []
    pages = []
    if ext in (".txt", ".md"):
        if b"\x00" in body:
            raise ValueError("Use a UTF-8 text file.")
        pages = sections(body.decode("utf-8-sig"))
    elif ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            if (
                len(z.infolist()) > 1000
                or sum(i.file_size for i in z.infolist()) > 30_000_000
            ):
                raise ValueError("Word document is too large after extraction.")
        doc = Document(io.BytesIO(body))
        lines = []
        for block in doc.iter_inner_content():
            if hasattr(block, "rows"):
                for row in block.rows:
                    lines.append(" | ".join(c.text for c in row.cells))
            else:
                lines.append(block.text)
        pages = sections("\n".join(lines))
    elif ext in (".png", ".jpg", ".jpeg"):
        with LOCK, Image.open(io.BytesIO(body)) as im:
            pages = [scan(im)]
            used = [1]
    elif ext == ".pdf":
        with LOCK, pdfium.PdfDocument(body) as pdf:
            if len(pdf) > 100:
                raise ValueError("Split PDFs above 100 pages.")
            for i, page in enumerate(pdf):
                txt = page.get_textpage().get_text_bounded()
                if len(txt.strip()) < 12:
                    if len(used) >= 15:
                        raise ValueError("Split scans into groups of up to 15 pages.")
                    scale = min(2.2, 3600 / max(page.get_size()))
                    if scale <= 0:
                        raise ValueError("Invalid PDF dimensions.")
                    txt = scan(page.render(scale=scale).to_pil()) or txt
                    used.append(i + 1)
                pages.append(txt)
                page.close()
    else:
        raise ValueError("Choose PDF, DOCX, TXT, MD, JPG or PNG.")
    pages = [
        "\n".join(re.sub(r"\s+", " ", s).strip() for s in p.splitlines() if s.strip())
        for p in pages
    ]
    if sum(map(len, pages)) > 200_000:
        raise ValueError("Split documents over 200,000 characters.")
    if not any(pages):
        raise ValueError("No readable text found.")
    return pages, used, "Section" if ext in (".docx", ".txt", ".md") else "Page"


def passages(pages):
    for n, page in enumerate(pages, 1):
        # Index headings separately so each excerpt is a literal page substring.
        for line in page.splitlines():
            if re.fullmatch(r".{0,45}Page [0-9]+ of [0-9]+", line, re.I):
                continue
            for s in re.split(r"(?<=[.?!])\s+(?=[A-Z0-9])", line):
                s = s.strip()
                while len(s) > 620:
                    pos = s.rfind(" ", 200, 620)
                    if pos < 0:
                        pos = 620
                    yield n, s[:pos]
                    s = s[max(0, pos - 60) :].strip()
                if s:
                    yield n, s
