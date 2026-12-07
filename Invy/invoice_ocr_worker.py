"""Local OCR for scanned invoices; runs in the installed Python runtime."""
import json
import sys
import unicodedata
import fitz
import numpy as np
from rapidocr_onnxruntime import RapidOCR


def extract(path):
    engine = RapidOCR()
    lines = []
    with fitz.open(path) as document:
        if len(document) > 30:
            raise ValueError("O PDF excede o limite de 30 paginas para OCR.")
        for page in document:
            pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
            data = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            results, _ = engine(data)
            rows = []
            for box, text, score in results or []:
                x = min(p[0] for p in box)
                y = sum(p[1] for p in box) / 4
                height = max(p[1] for p in box) - min(p[1] for p in box)
                row = next((r for r in reversed(rows) if abs(r[0] - y) < max(5, height * .55)), None)
                if row is None:
                    row = [y, []]
                    rows.append(row)
                row[1].append((x, unicodedata.normalize("NFKC", text)))
            lines.extend("  ".join(t for _, t in sorted(r[1])) for r in sorted(rows))
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        print(json.dumps({"text": extract(sys.argv[1])}, ensure_ascii=True))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True))
        sys.exit(1)
