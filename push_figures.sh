#!/bin/bash
# Send the generated figures and tables to Overleaf.
#
#   ./push_figures.sh       commit figs/ and tables/ in the paper, then push
#   ./push_figures.sh -n    only show what would be sent
#
# Only figs/ and tables/ are committed. Edits to the .tex files stay as they
# are, and this code folder never reaches Overleaf (the paper ignores code/).

set -euo pipefail

dry=0
if [ "${1:-}" = "-n" ]; then dry=1; fi

here="$(cd "$(dirname "$0")" && pwd -P)"
paper="$(cd "$here/.." && pwd -P)"
pgit() { GIT_TERMINAL_PROMPT=0 git -C "$paper" "$@"; }

top="$(pgit rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$top" ] || [ "$(cd "$top" && pwd -P)" != "$paper" ]; then
  echo "Stop: $paper is not the paper's git clone." >&2
  echo "This repository must sit in the code/ folder of the Overleaf clone." >&2
  exit 1
fi
if ! pgit check-ignore -q code; then
  echo "Stop: the paper does not ignore code/. Add '/code/' to its .gitignore." >&2
  exit 1
fi

paths=()
for d in figs tables; do
  if [ -d "$paper/$d" ]; then paths+=("$d"); fi
done
if [ "${#paths[@]}" -eq 0 ]; then
  echo "Nothing to send: run make_paper_figures.py first."
  exit 0
fi

changes="$(pgit status --porcelain -- "${paths[@]}")"
if [ -z "$changes" ]; then
  echo "Figures and tables in the paper are already up to date."
  exit 0
fi
echo "Changed in the paper:"
echo "$changes"

version="$(git -C "$here" rev-parse --short HEAD 2>/dev/null || echo no-commit)"
if [ -n "$(git -C "$here" status --porcelain)" ]; then
  version="$version+uncommitted"
  echo "Warning: the code has uncommitted changes; these figures do not match a commit."
fi

if [ "$dry" -eq 1 ]; then
  echo "Dry run: nothing committed, nothing pushed."
  exit 0
fi

# Bring in what coauthors changed on Overleaf, if that can be done untouched.
pgit fetch --quiet
if [ "$(pgit rev-list --count 'HEAD..@{u}')" -gt 0 ]; then
  if ! pgit merge --ff-only --quiet '@{u}'; then
    echo "Stop: Overleaf has newer changes that do not apply cleanly here." >&2
    echo "Pull in the paper folder first, then run this again. Nothing was committed." >&2
    exit 1
  fi
fi

pgit add -A -- "${paths[@]}"
pgit commit --quiet -m "Figures and tables from code $version" -- "${paths[@]}"
pgit push --quiet
echo "Sent to Overleaf: figures and tables from code $version."
