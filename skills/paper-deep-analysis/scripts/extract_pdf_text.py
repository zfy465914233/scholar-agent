#!/usr/bin/env python3
"""Extract plain text from a PDF — fallback for agents that cannot read PDFs natively.

Tries PyMuPDF first (better layout fidelity), then pypdf. Prints text to stdout.

Usage: extract_pdf_text.py <file.pdf> > paper.txt
"""

import sys


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: extract_pdf_text.py <file.pdf>", file=sys.stderr)
        sys.exit(2)
    path = sys.argv[1]

    try:
        import fitz  # PyMuPDF

        doc = fitz.open(path)
        print("\n".join(page.get_text() for page in doc))
        return
    except ImportError:
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(path)
        print("\n".join(page.extract_text() or "" for page in reader.pages))
        return
    except ImportError:
        print(
            "No PDF library found. Install one of:\n"
            "  pip install pymupdf   (recommended)\n"
            "  pip install pypdf",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
