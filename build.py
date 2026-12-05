#!/usr/bin/env python3
"""Render the résumé templates and compile them with LuaLaTeX."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATE_DIR = ROOT / "templates"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
CONF_FILE = ROOT / "conf.yaml"
PHOTO = ROOT / "graphics" / "photo.jpeg"
AUX_SUFFIXES = (".aux", ".log", ".out", ".toc", ".fls", ".fdb_latexmk", ".synctex.gz")


def require_jinja2():
    try:
        import jinja2
    except ImportError:
        sys.exit("jinja2 is required: uv sync")
    return jinja2


def require_yaml():
    try:
        import yaml
    except ImportError:
        sys.exit("pyyaml is required: uv sync")
    return yaml


def latex_escape(value: str) -> str:
    return value.translate(
        str.maketrans(
            {
                "\\": r"\textbackslash{}",
                "&": r"\&",
                "%": r"\%",
                "$": r"\$",
                "#": r"\#",
                "_": r"\_",
                "{": r"\{",
                "}": r"\}",
                "~": r"\textasciitilde{}",
                "^": r"\textasciicircum{}",
            }
        )
    )


def load_mapping(filename: str) -> dict:
    yaml = require_yaml()
    path = DATA_DIR / filename
    if not path.is_file():
        sys.exit(f"missing {path.relative_to(ROOT)}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        sys.exit(f"{path.relative_to(ROOT)} must be a mapping")
    return data


def load_settings() -> dict[str, bool]:
    display_photo = load_mapping("settings.yaml").get("displayPhoto")
    if not isinstance(display_photo, bool):
        sys.exit("data/settings.yaml displayPhoto must be true or false")
    return {"displayPhoto": display_photo}


def load_header() -> dict[str, str]:
    header = load_mapping("header.yaml")
    required = ("name", "email", "phone", "address")
    if any(key not in header for key in required):
        sys.exit(f"data/header.yaml must contain {', '.join(required)}")
    if any(not isinstance(header[key], str) or not header[key].strip() for key in required):
        sys.exit("data/header.yaml fields must be strings")
    return {key: header[key] for key in required}


def load_summary() -> str:
    summary = load_mapping("summary.yaml").get("summary")
    if not isinstance(summary, str) or not summary.strip():
        sys.exit("data/summary.yaml must contain a summary string")
    return summary


def load_experience() -> list[dict]:
    jobs = load_mapping("experience.yaml").get("experience")
    if not isinstance(jobs, list) or not jobs:
        sys.exit("data/experience.yaml must contain an experience list")
    required = ("title", "organization", "start", "end", "highlights")
    for index, job in enumerate(jobs, start=1):
        if not isinstance(job, dict) or any(key not in job for key in required):
            sys.exit(f"experience item {index} must have {', '.join(required)}")
        highlights = job["highlights"]
        fields = (job["title"], job["organization"], job["start"], job["end"])
        if any(not isinstance(field, str) or not field.strip() for field in fields):
            sys.exit(f"experience item {index} text fields must be strings")
        if (
            not isinstance(highlights, list)
            or not highlights
            or any(not isinstance(item, str) or not item.strip() for item in highlights)
        ):
            sys.exit(f"experience item {index} highlights must be a non-empty list of strings")
    return jobs


def load_education() -> list[dict]:
    entries = load_mapping("education.yaml").get("education")
    if not isinstance(entries, list) or not entries:
        sys.exit("data/education.yaml must contain an education list")
    required = ("degree", "institution", "start", "end")
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or any(key not in entry for key in required):
            sys.exit(f"education item {index} must have {', '.join(required)}")
        fields = [entry[key] for key in required]
        gpa = entry.get("gpa")
        if gpa is not None:
            fields.append(gpa)
        if any(not isinstance(field, str) or not field.strip() for field in fields):
            sys.exit(f"education item {index} text fields must be strings")
    return entries


def load_certifications() -> list[str]:
    items = load_mapping("certifications.yaml").get("certifications")
    if (
        not isinstance(items, list)
        or not items
        or any(not isinstance(item, str) or not item.strip() for item in items)
    ):
        sys.exit("data/certifications.yaml must contain a certifications list of strings")
    return items


def render_templates(dest: Path, context: dict) -> None:
    jinja2 = require_jinja2()
    # LaTeX uses {% and {#1}, so keep those characters literal.
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
        autoescape=False,
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        block_start_string="<%",
        block_end_string="%>",
        variable_start_string="<<",
        variable_end_string=">>",
        comment_start_string="<#",
        comment_end_string="#>",
    )
    env.filters["latex"] = latex_escape
    templates = sorted(
        path
        for path in TEMPLATE_DIR.rglob("*.j2")
        if path.is_file() and not path.name.startswith(".")
    )
    if not templates:
        sys.exit(f"no templates found in {TEMPLATE_DIR}")

    for path in templates:
        rel = path.relative_to(TEMPLATE_DIR)
        target = dest / rel.parent / rel.name.removesuffix(".j2")
        target.parent.mkdir(parents=True, exist_ok=True)
        template = env.get_template(rel.as_posix())
        target.write_text(template.render(**context), encoding="utf-8")
        print(f"rendered {target.relative_to(ROOT)}")


def require_photo(display_photo: bool) -> None:
    if display_photo and not PHOTO.is_file():
        sys.exit(f"photo not found: {PHOTO}")


def latex_error_excerpt(log_path: Path) -> str:
    if not log_path.is_file():
        return ""
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    excerpt = [line for line in lines if line.startswith("!")]
    return "\n".join(excerpt[-12:])


def find_lualatex() -> Path:
    configured = _configured_lualatex()
    if configured is not None:
        if not configured.is_file():
            sys.exit(f"lualatex not found: {configured}")
        return configured
    found = shutil.which("lualatex")
    if found:
        return Path(found)
    sys.exit("lualatex not found. Add it to PATH, or set lualatex in conf.yaml.")


def _configured_lualatex() -> Path | None:
    if not CONF_FILE.is_file():
        return None
    data = require_yaml().safe_load(CONF_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        sys.exit("conf.yaml must be a mapping")
    value = data.get("lualatex")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        sys.exit("conf.yaml lualatex must be a path")
    return Path(value)


def compile_pdf(dest: Path) -> None:
    lualatex = find_lualatex()

    log_path = dest / "main.log"
    for _ in range(2):
        result = subprocess.run(
            [lualatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
            cwd=dest,
            check=False,
            capture_output=True,
            text=True,
        )
        log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
        if result.returncode != 0:
            excerpt = latex_error_excerpt(log_path)
            detail = f"\n{excerpt}" if excerpt else ""
            sys.exit(f"lualatex failed (exit {result.returncode}). See {log_path.relative_to(ROOT)}{detail}")
        if "Rerun to get" not in log and "Please rerun" not in log:
            break

    for suffix in AUX_SUFFIXES:
        aux = dest / f"main{suffix}"
        if aux.is_file():
            aux.unlink()


def main() -> None:
    if not TEMPLATE_DIR.is_dir():
        sys.exit(f"missing templates: {TEMPLATE_DIR}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    settings = load_settings()
    render_templates(
        OUTPUT_DIR,
        {
            "header": load_header(),
            "settings": settings,
            "summary": load_summary(),
            "experience": load_experience(),
            "education": load_education(),
            "certifications": load_certifications(),
        },
    )
    require_photo(settings["displayPhoto"])
    compile_pdf(OUTPUT_DIR)
    pdf = OUTPUT_DIR / "main.pdf"
    if not pdf.is_file():
        sys.exit("lualatex did not produce main.pdf")
    print(f"wrote {pdf.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
