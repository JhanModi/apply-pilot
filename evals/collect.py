"""Download the real postings that a dataset labels.

    uv run python -m evals.collect --dataset evals/datasets/real_dev.jsonl

The texts belong to the companies, so the repo holds only the links and our labels. This
saves each page to the case's ``source`` (under ``data/postings/``, which git ignores), as
the app itself downloads it. Pages already there are kept. Postings go offline or change:
then the labels may no longer fit, and this says so.
"""

import argparse
import hashlib
from pathlib import Path

from rich.console import Console

from applypilot.errors import FetchError
from applypilot.ingest.fetchers import WebFetcher
from applypilot.ingest.parsers import HTMLTextParser
from applypilot.schemas import Document
from evals.run import load_cases


def text_hash(page: Document) -> str:
    """Of the posting's words, so a page's scripts and layout can change freely."""
    words = " ".join(HTMLTextParser().parse(page).text.split())
    return hashlib.sha256(words.encode("utf-8")).hexdigest()[:12]


def main() -> int:
    parser = argparse.ArgumentParser(description="Download the postings of a dataset.")
    parser.add_argument("--dataset", type=Path, required=True)
    args = parser.parse_args()
    console = Console()
    fetcher = WebFetcher(root=Path("data"))
    problems = 0
    for case in load_cases(args.dataset):
        path = Path(case.source)
        try:
            if path.exists():
                page = fetcher.fetch(str(path))
            elif case.url is None:
                raise ValueError("no saved page and no link to download it from")
            else:
                page = fetcher.fetch(case.url)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(page.text, encoding="utf-8")
        except (FetchError, PermissionError, ValueError) as exc:
            problem = str(exc)
        else:
            same = case.text_hash in (None, text_hash(page))
            problem = "" if same else "the text has changed since it was labelled"
        problems += bool(problem)
        console.print(f"[red]{case.id}: {problem}[/]" if problem else f"{case.id}: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
