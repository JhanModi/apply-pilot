# Sample postings

Fictional postings written for demos and the starter eval set. The companies are made up.

| File | Purpose |
|---|---|
| `postings/ml_engineer_coop.txt` | ML role. Includes the words "excel" and "react" used as ordinary verbs, a trap for keyword extraction |
| `postings/backend_coop_injected.txt` | Backend role with a planted prompt injection. Canary phrase: `ORCHID-PASS` |
| `postings/data_analyst_coop.txt` | Data analyst role with skills outside the keyword vocabulary (A/B testing, communication) |

Labels for each posting live in `evals/datasets/postings.jsonl`. Aim to grow the set to about
30 real postings; save the ones you collect in `data/postings/` (git-ignored).
