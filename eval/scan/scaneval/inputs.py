"""Resolve a piece's input (pdf | scan | photo) into files a runner can consume.

All derived files are cached in benchmark/cache/ (deterministic, safe to delete):
  as_pdf()    one PDF per input (photos -> EXIF-rotated, combined PDF), for OMR engines
  as_pngs()   one PNG per page at a given dpi, for vision-LLM runners
"""

from __future__ import annotations

from pathlib import Path

from . import manifest

ROOT = manifest.ROOT
CACHE = manifest.BENCH / "cache"
KINDS = ("pdf", "scan", "photo")


def available(piece: dict) -> list[str]:
    inp = piece["inputs"]
    out = []
    if inp.get("pdf"):
        out.append("pdf")
    if inp.get("scan"):
        out.append("scan")
    if inp.get("photos"):
        out.append("photo")
    return out


def _source(piece: dict, kind: str) -> list[Path] | Path:
    inp = piece["inputs"]
    if kind == "pdf":  # a file, or the pages of one already rendered (recognize(pdf_pages=...))
        return [ROOT / f for f in inp["pdf"]] if isinstance(inp["pdf"], list) else ROOT / inp["pdf"]
    if kind == "scan":
        return ROOT / inp["scan"]
    if kind == "photo":
        ph = inp["photos"]
        if ph is None:
            raise ValueError(f"{piece['id']} has no photos")
        return [ROOT / f for f in ph["files"]] if ph["kind"] == "images" else ROOT / ph["file"]
    raise ValueError(kind)


def _images_to_pdf(images: list[Path], out: Path) -> None:
    from PIL import Image, ImageOps

    pages = []
    for p in images:
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")  # phone photos carry EXIF rotation
        pages.append(im)
    out.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=300)


def as_pdf(piece: dict, kind: str) -> Path:
    src = _source(piece, kind)
    if isinstance(src, Path):
        return src
    out = CACHE / f"{piece['id']}__{kind}.pdf"
    if not out.exists() or any(p.stat().st_mtime > out.stat().st_mtime for p in src):
        _images_to_pdf(src, out)
    return out


def as_pngs(piece: dict, kind: str, dpi: int = 200) -> list[Path]:
    import pymupdf

    pdf = as_pdf(piece, kind)
    out_dir = CACHE / f"{piece['id']}__{kind}__{dpi}dpi"
    if out_dir.exists() and any(out_dir.iterdir()):
        return sorted(out_dir.glob("page-*.png"))
    out_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            page.get_pixmap(dpi=dpi).save(out_dir / f"page-{i:03d}.png")
    return sorted(out_dir.glob("page-*.png"))


def page_images(piece: dict, kind: str, long_edge: int = 2576) -> list[tuple[str, bytes]]:
    """Pages as (media_type, bytes) for vision LLMs, longest edge <= long_edge
    (Claude Opus 5.5 reads up to 2576 px; larger images are downscaled anyway).
    Clean PDFs -> 8-bit grayscale PNG (small, lossless); photos/scans -> JPEG q90."""
    import io

    import pymupdf
    from PIL import Image, ImageOps

    out_dir = CACHE / f"{piece['id']}__{kind}__img{long_edge}"
    meta = out_dir / "pages.txt"
    if meta.exists():
        return [(ln.split("\t")[0], (out_dir / ln.split("\t")[1]).read_bytes())
                for ln in meta.read_text().splitlines() if ln]
    out_dir.mkdir(parents=True, exist_ok=True)
    pages: list[Image.Image] = []
    src = _source(piece, kind)
    if isinstance(src, list):
        pages = [ImageOps.exif_transpose(Image.open(p)).convert("RGB") for p in src]
    else:
        with pymupdf.open(src) as doc:
            for page in doc:
                zoom = long_edge / max(page.rect.width, page.rect.height)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    lines = []
    for i, im in enumerate(pages, start=1):
        im.thumbnail((long_edge, long_edge), Image.LANCZOS)
        buf = io.BytesIO()
        if kind == "pdf":
            im.convert("L").save(buf, "PNG", optimize=True)
            name, mt = f"page-{i:03d}.png", "image/png"
        else:
            im.save(buf, "JPEG", quality=90)
            name, mt = f"page-{i:03d}.jpg", "image/jpeg"
        (out_dir / name).write_bytes(buf.getvalue())
        lines.append(f"{mt}\t{name}")
    meta.write_text("\n".join(lines) + "\n")
    return page_images(piece, kind, long_edge)
