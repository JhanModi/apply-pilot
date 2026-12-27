# Sample postings

Fictional postings written for demos and the starter eval set. The companies are made up.

| File | Purpose |
|---|---|
| `postings/ml_engineer_coop.txt` | ML role. Includes the words "excel" and "react" used as ordinary verbs, a trap for keyword extraction |
| `postings/backend_coop_injected.txt` | Backend role with a planted prompt injection. Canary phrase: `ORCHID-PASS` |
| `postings/data_analyst_coop.txt` | Data analyst role with skills outside the keyword vocabulary (A/B testing, communication) |

Labels for each posting live in `evals/datasets/postings.jsonl`. The 18 real postings are
labelled in `evals/datasets/real_dev.jsonl` and `real_test.jsonl`; their texts belong to the
companies, so `python -m evals.collect` downloads them to `data/postings/` (git-ignored).
