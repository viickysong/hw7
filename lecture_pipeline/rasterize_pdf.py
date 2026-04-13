"""Rasterize each PDF page to PNG under slide_images/."""

from __future__ import annotations

from pathlib import Path


def rasterize_pdf_to_pngs(pdf_path: Path, out_dir: Path, *, dpi: int = 150) -> list[Path]:
    import fitz  # PyMuPDF

    pdf_path = pdf_path.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf_path)
    try:
        n = doc.page_count
        if n < 1:
            raise ValueError(f"PDF has no pages: {pdf_path}")
        paths: list[Path] = []
        for i in range(n):
            page = doc.load_page(i)
            pix = page.get_pixmap(dpi=dpi)
            name = f"slide_{i + 1:03d}.png"
            p = out_dir / name
            pix.save(p.as_posix())
            paths.append(p)
        return paths
    finally:
        doc.close()
