"""One-time, offline: convert the bank's PDFs to clean Markdown with Docling (IBM, MIT licence).

Docling reads tables and two-column layouts far better than plain PDF text extraction. It needs PyTorch (about
1 GB), so it runs once in its own environment and the server never loads it:

    uv venv docling-env && VIRTUAL_ENV=docling-env uv pip install docling
    docling-env/bin/python scripts/convert_pdfs_with_docling.py au_pages/pdfs au_pages/pdfs_docling/au_pdfs_docling.jsonl

Input: batch files with {"url", "title", "pdf_b64"} records. Output: {"url", "title", "markdown"} records, which
`saathi import` uses in place of the raw PDFs. Re-running skips PDFs already converted.
"""
import base64
import glob
import io
import json
import sys
import time

from docling.datamodel.base_models import DocumentStream
from docling.document_converter import DocumentConverter


def main(src: str, out: str) -> None:
    conv = DocumentConverter()
    try:
        done = {json.loads(line)["url"] for line in open(out, encoding="utf-8") if line.strip()}
    except FileNotFoundError:
        done = set()
    with open(out, "a", encoding="utf-8") as fh:
        for f in sorted(glob.glob(f"{src}/*.jsonl")):
            for line in open(f, encoding="utf-8"):
                rec = json.loads(line)
                if rec["url"] in done:
                    continue
                t = time.time()
                try:
                    stream = DocumentStream(name="doc.pdf", stream=io.BytesIO(base64.b64decode(rec["pdf_b64"])))
                    md = conv.convert(stream).document.export_to_markdown()
                    fh.write(json.dumps({"url": rec["url"], "title": rec["title"], "markdown": md}, ensure_ascii=False) + "\n")
                    fh.flush()
                    print(f"ok {time.time() - t:.0f}s {rec['title'][:60]}", flush=True)
                except Exception as e:  # one bad file should not stop the batch
                    print(f"FAILED {rec['title'][:60]}: {e}", flush=True)
                done.add(rec["url"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
