"""Compile LaTeX and run the automatic checks the tailor and reviewer rely on."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

from . import db
from .config import APPS, PROFILE, ROOT, settings

EDU_START, EDU_END = "% BEGIN EDUCATION", "% END EDUCATION"
# Macros that start a CV bullet. Add your template's macro here if it uses another one.
BULLET_PATTERNS = [r"\\item\b", r"\\resumeItem\s*\{", r"\\cvitem\s*\{"]
FACTS_RX = re.compile(r"%\s*facts?\s*:\s*([A-Za-z0-9_,\s-]+)")
PLACEHOLDER_RX = re.compile(r"\b(TODO|TBD|XXX|PLACEHOLDER|lorem ipsum)\b|\[(company|role|name)\]", re.I)


def master_path() -> Path | None:
    resdir = PROFILE / "resume"
    name = settings().get("resume", {}).get("master")
    if name and (resdir / name).exists():
        return resdir / name
    for p in sorted(resdir.rglob("*.tex")):
        if "\\documentclass" in p.read_text(encoding="utf-8", errors="ignore"):
            return p
    return None


def _env() -> dict:
    env = dict(os.environ)
    paths = [str(PROFILE / "resume") + "//", str(PROFILE / "variants"), str(ROOT / "templates")]
    env["TEXINPUTS"] = os.pathsep.join(paths) + os.pathsep + env.get("TEXINPUTS", "")
    return env


def compile_tex(tex: Path, outdir: Path | None = None) -> Path:
    tex = Path(tex).resolve()
    outdir = (outdir or tex.parent).resolve()
    tool = settings().get("resume", {}).get("build_tool", "latexmk")
    if tool == "latexmk" and not shutil.which("latexmk"):
        tool = "pdflatex" if shutil.which("pdflatex") else "tectonic"
    if tool == "latexmk":
        cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", f"-outdir={outdir}", tex.name]
    elif tool == "tectonic":
        cmd = ["tectonic", "--outdir", str(outdir), tex.name]
    else:
        cmd = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"-output-directory={outdir}", tex.name]
    runs = 2 if tool == "pdflatex" else 1
    for _ in range(runs):
        p = subprocess.run(cmd, cwd=tex.parent, env=_env(), capture_output=True, text=True, timeout=180)
    pdf = outdir / (tex.stem + ".pdf")
    if p.returncode != 0 or not pdf.exists():
        log = outdir / (tex.stem + ".log")
        tail = log.read_text(errors="ignore")[-1500:] if log.exists() else (p.stdout + p.stderr)[-1500:]
        raise RuntimeError(f"LaTeX build failed for {tex.name}:\n{tail}")
    for ext in (".aux", ".fls", ".fdb_latexmk", ".out", ".synctex.gz"):
        f = outdir / (tex.stem + ext)
        if f.exists():
            f.unlink()
    return pdf


def build_app(lid: str) -> list[str]:
    with db.connect() as con:
        row = db.get(con, lid)
    if not row or not row["app_dir"]:
        raise SystemExit(f"{lid}: no app_dir (run: python3 -m jobagent appdir {lid})")
    d = ROOT / row["app_dir"]
    built = []
    for name in ("resume.tex", "cover_letter.tex"):
        if (d / name).exists():
            built.append(str(compile_tex(d / name).relative_to(ROOT)))
    if not built:
        raise SystemExit(f"{lid}: nothing to build in {row['app_dir']}")
    return built


def pdf_pages(pdf: Path) -> int:
    try:
        from pypdf import PdfReader
        return len(PdfReader(str(pdf)).pages)
    except ImportError:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        m = re.search(r"Pages:\s+(\d+)", out)
        return int(m.group(1)) if m else -1


def pdf_text(pdf: Path) -> str:
    if shutil.which("pdftotext"):
        return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
    try:
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf)).pages)
    except ImportError:
        return ""


def edu_block(text: str) -> str | None:
    i, j = text.find(EDU_START), text.find(EDU_END)
    if i == -1 or j == -1 or j < i:
        return None
    return text[i:j + len(EDU_END)]


def load_facts() -> dict[str, dict]:
    path = PROFILE / "facts.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(f["id"]): f for f in data.get("facts", []) or [] if isinstance(f, dict) and "id" in f}


def check_tex(tex: Path, keywords: Path | None = None) -> dict:
    tex = Path(tex)
    res = {"file": str(tex.relative_to(ROOT)) if tex.is_relative_to(ROOT) else str(tex),
           "fails": [], "warnings": [], "info": {}}
    src = tex.read_text(encoding="utf-8", errors="ignore")

    # 1. compiles + one page
    try:
        pdf = compile_tex(tex)
        pages = pdf_pages(pdf)
        res["info"]["pages"] = pages
        if pages != 1:
            res["fails"].append(f"PDF has {pages} pages; must be exactly 1")
    except Exception as e:
        res["fails"].append(str(e)[:800])
        return res

    # 2. education block untouched
    m = master_path()
    if m is None:
        res["warnings"].append("no master resume found in profile/resume/")
    else:
        mb = edu_block(m.read_text(encoding="utf-8", errors="ignore"))
        tb = edu_block(src)
        if mb is None:
            res["warnings"].append("master has no % BEGIN/END EDUCATION markers (run /setup step 2)")
        elif tex.resolve() != m.resolve() and tb != mb:
            res["fails"].append("education block differs from master (or markers missing)")

    # 3. bullet count (info only). Tailoring selects whole entries from the
    #    pre-approved master resume, so every bullet shown is already an approved
    #    fact; we do not require a per-bullet '% facts:' tag (dropped by request).
    body = src.split("\\begin{document}", 1)[-1]
    edu = edu_block(body)
    if edu:
        body = body.replace(edu, "")
    bullet_rx = re.compile("|".join(BULLET_PATTERNS))
    res["info"]["bullets"] = sum(
        1 for line in body.splitlines()
        if not line.lstrip().startswith("%") and bullet_rx.search(line.split("%", 1)[0]))

    # 4. text layer + placeholders (advisory: never block an application)
    text = pdf_text(pdf)
    res["info"]["text_chars"] = len(text)
    if len(text.strip()) < 400:
        res["warnings"].append("PDF text layer is nearly empty; ATS parsers may fail")
    ph = PLACEHOLDER_RX.search(text)
    if ph:
        res["warnings"].append(f"placeholder text in PDF: '{ph.group(0)}'")
    if "??" in text:
        res["warnings"].append("'??' in PDF text (broken reference?)")

    # 5. keyword coverage (information only: never stuff keywords the facts don't support)
    if keywords and keywords.exists():
        kws = [k.strip() for k in keywords.read_text(encoding="utf-8").splitlines() if k.strip() and not k.startswith("#")]
        low = re.sub(r"\s+", " ", text.lower())
        hit = [k for k in kws if k.lower() in low]
        cov = round(100 * len(hit) / len(kws)) if kws else 100
        res["info"]["keyword_coverage"] = f"{cov}% ({len(hit)}/{len(kws)})"
        res["info"]["keywords_missing"] = [k for k in kws if k not in hit]
        if cov < 40:
            res["warnings"].append(f"keyword coverage {cov}%: check whether approved facts cover more of the JD")
    return res


def check_app(lid: str) -> dict:
    with db.connect() as con:
        row = db.get(con, lid)
    if not row or not row["app_dir"]:
        raise SystemExit(f"{lid}: no app_dir")
    d = ROOT / row["app_dir"]
    res = check_tex(d / "resume.tex", d / "keywords.txt") if (d / "resume.tex").exists() else \
        {"fails": ["resume.tex missing"], "warnings": [], "info": {}}
    for name in ("apply.md", "answers.md", "prep.md"):
        if not (d / name).exists():
            res["warnings"].append(f"{name} missing")
    for name in ("cover_letter.md", "email.md", "answers.md"):
        p = d / name
        if p.exists():
            ph = PLACEHOLDER_RX.search(p.read_text(encoding="utf-8", errors="ignore"))
            if ph:
                res["warnings"].append(f"placeholder in {name}: '{ph.group(0)}'")
    res["passed"] = not res["fails"]
    (d / "check.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res
