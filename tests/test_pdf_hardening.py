"""Runnable check for SEC-14 PDF parsing hardening."""

import asyncio

from app.services.ingest import _extract_pdf_text, extract_text_from_file, PdfParseError

import fitz

# 1. Corrupt PDF -> PdfParseError (maps to 422)
for junk in [b"not a pdf at all", b"%PDF-", b""]:
    try:
        _extract_pdf_text(junk)
        raise AssertionError(f"corrupt pdf accepted: {junk!r}")
    except PdfParseError:
        pass

# 2. Valid small PDF parses and cap not hit
doc = fitz.open()
page = doc.new_page()
page.insert_text((50, 72), "hello certivane")
pdf_bytes = doc.tobytes()
doc.close()
assert "hello certivane" in extract_text_from_file(pdf_bytes, "application/pdf", "a.pdf")

# 3. Page cap enforced
doc = fitz.open()
pages = 201
for _ in range(pages):
    doc.new_page()
big_bytes = doc.tobytes()
doc.close()
try:
    _extract_pdf_text(big_bytes)
    raise AssertionError("page cap not enforced")
except ValueError as e:
    assert "page limit" in str(e), str(e)
    assert not isinstance(e, PdfParseError)  # page cap -> 400 family, not 422

# 4. Text path unchanged
assert extract_text_from_file(b"some text", "text/plain", "x.txt") == "some text"

print("SEC-14 PDF hardening passing: corrupt->422 ValueError, cap enforced, valid PDF parses")
