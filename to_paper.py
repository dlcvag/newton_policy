#!/usr/bin/env python3
"""Rebuild the manuscript's figures and tables and place them in the paper.

    python to_paper.py             rebuild from runs/, then update ../figs and ../tables
    python to_paper.py --list      show which files the manuscript receives
    python to_paper.py --out DIR   update DIR/figs and DIR/tables instead

This repository is expected in the `code/` folder of the paper's Overleaf
clone. The two generators (make_paper_figures.py, make_phase123_tables.py) are
run unchanged into reruns/paper/, which git ignores. Only the files the
manuscript uses are then copied, under the names the manuscript uses.

A figure whose PNG has the same pixels as the one already in the paper is left
alone, so an unchanged figure does not show up as a change on Overleaf (the
files themselves differ on every run: the PDF carries a creation date).

figs/PROVENANCE.txt records, for each file, the commit of this repository that
produced it or, for a file left alone, that reproduces it.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "reruns" / "paper"

# Figures the manuscript includes: each is written as PDF and PNG.
# The supplementary fig_sweep_slices is not included in the manuscript and is
# not sent; it evaluates saved models with torch and stays in figures/ here.
FIGURES = [
    "fig_exp1_main",
    "fig_sweep_main",
    "fig_sweep_cost",
    "fig_sweep_budget",
    "fig_ablation",
    "fig_wide",
]

# Packages whose version changes how the manuscript's figures are drawn.
DRAWING_PACKAGES = {"matplotlib", "numpy"}

# Generated table -> file name the manuscript inputs.
TABLES = {
    "sweep_table.tex": "sweep_table.tex",
    "baselines_table_edited.tex": "baselines_table_edited.tex",
    "adaptive_table.tex": "adaptive_table_edited.tex",
}


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(HERE), *args], capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def code_version() -> str:
    commit = git("rev-parse", "--short", "HEAD") or "no-commit"
    dirty = bool(git("status", "--porcelain"))
    return commit + ("+uncommitted" if dirty else "")


def default_out() -> Path:
    paper = HERE.parent
    if HERE.name == "code" and (paper / ".git").exists():
        return paper
    return HERE / "paper_out"


def read_provenance(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#") or "\t" not in line:
                continue
            name, version = line.split("\t", 1)
            entries[name] = version
    return entries


def write_provenance(path: Path, entries: dict[str, str]) -> None:
    lines = [
        "# Written by code/to_paper.py. Do not edit.",
        "# file<TAB>commit of the code repository that produces it",
    ]
    lines += [f"{name}\t{entries[name]}" for name in sorted(entries)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def same_bytes(a: Path, b: Path) -> bool:
    return a.exists() and b.exists() and a.read_bytes() == b.read_bytes()


def same_pixels(a: Path, b: Path) -> bool:
    """True when two PNG files show exactly the same image."""
    if not (a.exists() and b.exists()):
        return False
    import numpy as np
    from PIL import Image  # installed with matplotlib

    with Image.open(a) as image_a, Image.open(b) as image_b:
        if image_a.size != image_b.size:
            return False
        return np.array_equal(
            np.asarray(image_a.convert("RGBA")), np.asarray(image_b.convert("RGBA"))
        )


def environment_problems() -> list[str]:
    """Packages that differ from the versions pinned in requirements.txt.

    Another matplotlib draws slightly different pixels, which would make every
    figure look changed, so the paper is only updated from the pinned versions.
    """
    problems = []
    for line in (HERE / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "==" not in line or line.startswith("#"):
            continue
        name, wanted = (part.strip() for part in line.split("==", 1))
        if name not in DRAWING_PACKAGES:
            continue
        try:
            found = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            problems.append(f"{name} {wanted} is not installed")
            continue
        if found.split("+")[0] != wanted:
            problems.append(f"{name} is {found}, the figures were made with {wanted}")
    return problems


def build() -> None:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    fig_dir, tab_dir = BUILD / "figures", BUILD / "tables"
    commands = [
        [sys.executable, "make_paper_figures.py",
         "--fig_dir", str(fig_dir), "--tab_dir", str(tab_dir)],
        [sys.executable, "make_phase123_tables.py", "--tab-dir", str(tab_dir)],
    ]
    for command in commands:
        subprocess.run(command, cwd=HERE, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--list", action="store_true", help="list the files")
    parser.add_argument("--out", type=Path, help="paper folder to update")
    parser.add_argument("--any-environment", action="store_true",
                        help="run even if packages differ from requirements.txt")
    args = parser.parse_args()

    if args.list:
        for stem in FIGURES:
            print(f"figs/{stem}.pdf\nfigs/{stem}.png")
        for source, target in TABLES.items():
            print(f"tables/{target}    (generated as {source})")
        return 0

    problems = environment_problems()
    if problems and not args.any_environment:
        print("Stop: this Python does not match requirements.txt; "
              "the paper was not touched.", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print("Use an environment with the versions in requirements.txt "
              "(torch is only needed for the supplementary slice figure).",
              file=sys.stderr)
        return 1

    out = (args.out or default_out()).resolve()
    figs, tables = out / "figs", out / "tables"
    version = code_version()
    if version.endswith("+uncommitted"):
        print("Note: the code has uncommitted changes; commit before sending.")

    try:
        build()
    except subprocess.CalledProcessError as error:
        print(f"Stop: {error.cmd[1]} failed; the paper was not touched.",
              file=sys.stderr)
        return 1

    # Check the whole build before touching the paper: all files or none.
    expected = [BUILD / "figures" / f"{stem}{suffix}"
                for stem in FIGURES for suffix in (".pdf", ".png")]
    expected += [BUILD / "tables" / source for source in TABLES]
    missing = [path.name for path in expected if not path.exists()]
    if missing:
        print("Stop: the build did not produce " + ", ".join(missing)
              + "; the paper was not touched.", file=sys.stderr)
        return 1

    figs.mkdir(parents=True, exist_ok=True)
    tables.mkdir(parents=True, exist_ok=True)
    provenance = figs / "PROVENANCE.txt"
    recorded = read_provenance(provenance)
    updated: dict[str, str] = {}
    confirmed: dict[str, str] = {}  # left alone, and not yet in the record

    for stem in FIGURES:
        new_png = BUILD / "figures" / f"{stem}.png"
        new_pdf = BUILD / "figures" / f"{stem}.pdf"
        if same_pixels(new_png, figs / f"{stem}.png") and (figs / f"{stem}.pdf").exists():
            print(f"unchanged  figs/{stem}")
            for suffix in (".pdf", ".png"):
                if f"figs/{stem}{suffix}" not in recorded:
                    confirmed[f"figs/{stem}{suffix}"] = version
            continue
        for new in (new_pdf, new_png):
            shutil.copyfile(new, figs / new.name)
            updated[f"figs/{new.name}"] = version
        print(f"updated    figs/{stem}")

    for source, target in TABLES.items():
        new = BUILD / "tables" / source
        if same_bytes(new, tables / target):
            print(f"unchanged  tables/{target}")
            if f"tables/{target}" not in recorded:
                confirmed[f"tables/{target}"] = version
            continue
        shutil.copyfile(new, tables / target)
        updated[f"tables/{target}"] = version
        print(f"updated    tables/{target}")

    # A file first written from uncommitted code is re-recorded once the same
    # output comes from a clean commit.
    if not version.endswith("+uncommitted"):
        for name, old_version in recorded.items():
            if old_version.endswith("+uncommitted") and name not in updated:
                confirmed[name] = version
    entries = {**recorded, **confirmed, **updated}
    entries = {name: v for name, v in entries.items() if (out / name).exists()}
    if entries != recorded or not provenance.exists():
        write_provenance(provenance, entries)
    print(f"{len(updated)} file(s) updated in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
