"""Build benchmark/manifest.yaml from the raw tier folders (leicht/mittel/schwer).

The raw folders are left untouched. Ground truth is normalized into
benchmark/gt/<piece_id>.musicxml (uncompressed MusicXML, bytes unchanged for
.xml/.musicxml, extracted root file for .mxl).
"""

from __future__ import annotations

import os
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml

# The code lives in the repository; the scores (photos, PDFs, ground truth), page caches and run
# outputs do not (copyright, size). $SCANEVAL_DATA names the private folder that holds them, with the
# layout described in eval/scan/README.md. Without it ROOT is the code folder, where only
# benchmark/manifest.yaml exists: everything that needs a score then fails or is skipped.
CODE_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ["SCANEVAL_DATA"]).expanduser().resolve() if os.environ.get("SCANEVAL_DATA") else CODE_ROOT
BENCH = ROOT / "benchmark"
GT_DIR = BENCH / "gt"
MANIFEST = BENCH / "manifest.yaml"
if not MANIFEST.exists():  # a data folder without its own manifest uses the one in the repository
    MANIFEST = CODE_ROOT / "benchmark" / "manifest.yaml"

TIERS = ("leicht", "mittel", "schwer")
GT_EXT = {".mxl", ".musicxml", ".xml"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff"}


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name.strip()).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s


def extract_musicxml_bytes(path: Path) -> bytes:
    if path.suffix.lower() != ".mxl":
        return path.read_bytes()
    with zipfile.ZipFile(path) as z:
        root_file = None
        if "META-INF/container.xml" in z.namelist():
            c = ET.fromstring(z.read("META-INF/container.xml"))
            for el in c.iter():
                if el.tag.endswith("rootfile") and el.get("full-path"):
                    root_file = el.get("full-path")
                    break
        if root_file is None:
            cands = [n for n in z.namelist() if n.endswith((".xml", ".musicxml")) and not n.startswith("META-INF")]
            root_file = cands[0]
        return z.read(root_file)


def pdf_page_count(path: Path) -> int | None:
    try:
        import pymupdf as fitz

        with fitz.open(path) as doc:
            return doc.page_count
    except Exception:
        return None


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def scan_piece(tier: str, piece_dir: Path) -> dict:
    files = [p for p in piece_dir.rglob("*") if p.is_file() and not p.name.startswith(".")]
    gts = [p for p in files if p.suffix.lower() in GT_EXT]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    photo_pdfs = [p for p in pdfs if "foto" in p.name.lower()]
    clean_pdfs = [p for p in pdfs if p not in photo_pdfs]
    photo_imgs = sorted(p for p in files if p.suffix.lower() in IMG_EXT)

    warnings: list[str] = []
    if len(gts) != 1:
        warnings.append(f"expected 1 ground-truth file, found {len(gts)}")
    if len(clean_pdfs) != 1:
        warnings.append(f"expected 1 clean PDF, found {len(clean_pdfs)}")
    if not photo_pdfs and not photo_imgs:
        warnings.append("no photos")

    pid = slugify(piece_dir.name)
    entry: dict = {
        "id": pid,
        "title": piece_dir.name.strip(),
        "complexity": tier,
        "source_dir": rel(piece_dir),
        "inputs": {
            "pdf": rel(clean_pdfs[0]) if clean_pdfs else None,
            "scan": None,  # TODO: 300 dpi scan of printout (tier "Scan") not yet in dataset
            "photos": (
                {"kind": "images", "files": [rel(p) for p in photo_imgs]}
                if photo_imgs
                else {"kind": "pdf", "file": rel(photo_pdfs[0])}
                if photo_pdfs
                else None
            ),
        },
        "ground_truth": {"original": rel(gts[0]) if gts else None, "normalized": None},
        "warnings": warnings,
    }
    if clean_pdfs:
        entry["inputs"]["pdf_pages"] = pdf_page_count(clean_pdfs[0])
    if photo_imgs:
        entry["inputs"]["photo_pages"] = len(photo_imgs)
    elif photo_pdfs:
        entry["inputs"]["photo_pages"] = pdf_page_count(photo_pdfs[0])

    if gts:
        GT_DIR.mkdir(parents=True, exist_ok=True)
        out = GT_DIR / f"{pid}.musicxml"
        out.write_bytes(extract_musicxml_bytes(gts[0]))
        entry["ground_truth"]["normalized"] = rel(out)
    return entry


def exclude_photos(p: dict) -> dict:
    """`photos_excluded: <reason>` keeps a piece's photos out of every run, e.g. when they show
    another edition than the ground truth (If Music, Come Again, 2026-12-14)."""
    if p.get("photos_excluded") and p["inputs"].get("photos"):
        p["inputs"]["photos"] = None
        p["inputs"].pop("photo_pages", None)
    return p


def build() -> dict:
    pieces = []
    for tier in TIERS:
        tdir = ROOT / tier
        if not tdir.is_dir():
            continue
        for piece_dir in sorted(p for p in tdir.iterdir() if p.is_dir()):
            pieces.append(scan_piece(tier, piece_dir))
    manifest = {"version": 1, "pieces": pieces}
    BENCH.mkdir(exist_ok=True)
    # keep a hand-edited split / notes if present
    if MANIFEST.exists():
        old = yaml.safe_load(MANIFEST.read_text()) or {}
        old_by_id = {p["id"]: p for p in old.get("pieces", [])}
        if "conventions" in old:
            manifest["conventions"] = old["conventions"]
        for p in pieces:
            for key in ("split", "gt_status", "notes", "photos_are_scan", "photos_excluded"):
                if key in old_by_id.get(p["id"], {}):
                    p[key] = old_by_id[p["id"]][key]
    for p in pieces:
        exclude_photos(p)
        if p.get("photos_are_scan") and p["inputs"].get("photos"):
            ph = p["inputs"].pop("photos")
            p["inputs"]["scan"] = ph.get("file") or ph.get("files")
            p["inputs"]["scan_pages"] = p["inputs"].pop("photo_pages", None)
            p["inputs"]["photos"] = None
        p.setdefault("split", "dev")
        p.setdefault("gt_status", "unverified")
    MANIFEST.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=120))
    return manifest


def load() -> dict:
    return yaml.safe_load(MANIFEST.read_text())


def piece(pid: str) -> dict:
    for p in load()["pieces"]:
        if p["id"] == pid:
            return p
    raise KeyError(f"unknown piece id {pid!r}")
