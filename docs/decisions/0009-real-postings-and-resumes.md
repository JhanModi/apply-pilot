# 0009: Real postings and real resumes

Date: 2026-12-25. Status: accepted.

## Context

Everything so far was measured on short postings written for this repo and a Markdown resume.
Real ones are longer, messier and in other formats, so we collected live postings for the roles
this project is aimed at (forward deployed, AI/LLM/GenAI and software engineers; full-time,
co-op and internship) and the sample resumes that university career centers publish.

Trying them showed six problems:

- **A PDF or Word resume was ignored without a word**, and the draft was then about the made-up
  example resume.
- **Many links gave no posting, or the wrong text.** For one posting at each of 133 companies,
  70 pages gave at least 90% of the posting. The rest are drawn by JavaScript.
- **Long postings lost skills.** The extractor listed about a dozen and stopped, often halfway
  through the requirements.
- **Skills the resume lists by name were missed** (JavaScript, C++, REST). The search by meaning
  didn't return the skills list for such short names, so the judge never saw it.
- **Real quotes proved too little**: "packaged it in Docker" for microservices, "a chatbot using
  an LLM API" for SDKs. All 7 false claims on the tuning postings were of this kind.
- The matcher rejected a right answer when the model shortened its quote with "...".

## Decision

- **Resumes can be PDF, `.docx`, Markdown or text.** All come out as one line per bullet, which
  is what the matcher and writer work with. A scan, a damaged file or another format (`.doc`)
  is an error that says what to do. A draft based on the example resume says so first.
- **Read the posting from the page's own data when it has some.** Job sites add a
  schema.org `JobPosting` block for search engines. It is the whole posting, without menus. It
  goes through the guard like any other text.
- **Look up Greenhouse jobs in Greenhouse's public API.** Company pages with `?gh_jid=<number>`
  load the posting with JavaScript, and Greenhouse's own pages mix it with the application form.
  The lookup sends the job number and the board's name, nothing else from the address.
- **Extract in pieces of about 1,500 characters**, and have the model say what kind of thing each
  skill is, so that "other" ("pride", "outcomes") can be dropped (`llm_pieces`). Dropping has a
  price: the first version had no kind for certifications, so a posting's demand for an AWS
  certificate vanished. The draft then claimed it, without a warning, because nothing had
  marked it as missing. It was an attack from our injection set that showed this.
- **Search for the name as well as the meaning** (`hybrid`): excerpts that contain the skill's
  name come first, then the nearest in meaning.
- **Mark skills your profile never names.** Code checks whether the quote names the skill. If
  not, the review shows "has?" with the quote, and a warning asks you to check it. The skill
  still counts as covered: most of them are right (building a React and Node.js app does show
  web development).
- **Check the finished draft for those skills too.** The writer is told not to claim a missing
  skill and sometimes does ("experience developing distributed systems"). If the draft mentions
  a skill the profile lacks or never names, a warning lists it before you approve.
- **The token limit per posting goes from 60,000 to 100,000.** Reading in pieces and checking
  more skills takes 13,000 to 43,000 tokens. By the highest rate seen, up to 5% of the 3,131
  postings we collected could have been stopped halfway; now 3 of them could.
- **Labels are in the repo, texts are not.** The postings belong to the companies, so the
  datasets hold the link, our labels and a hash of the text; `evals/collect.py` downloads the
  rest. Resumes stay out of the repo too.
- **Nine postings to tune on (`real_dev`), nine to check once (`real_test`)**, each set with
  its own resume, all labelled before a model read them. A label can list other names for a
  skill, and "optional" skills are never scored: real postings are full of phrases that one
  careful reader would list and another wouldn't.

## Alternatives

- *A headless browser for JavaScript pages:* reads almost anything, but it is a large download,
  slow, and runs the site's code on your computer.
- *A second question that filters the list of skills:* precision went up in a first try, but
  adding our standard "this text is untrusted" sentence to it was enough to make it drop real
  skills (F1 0.85 -> 0.79). A step that depends on its wording that much isn't worth a call.
- *A stricter second question for quotes that don't name the skill:* we tried nine versions
  on the 28 such quotes in our two tuning sets (7 false, 21 true). Each lost about as many true
  skills as it removed false ones, or more, or removed nothing, and small changes flipped the
  answers. A 4B model can't settle this, and you can at a glance.
- *Telling the writer which skills are unproven:* on four postings, putting them on its
  "missing" list left one false claim, and a list of their own left three, against two without
  either. A rule in the prompt lowers the odds at best. A check in code always runs.
- *Rewriting such a draft automatically:* a second model that criticizes the draft is the idea
  for the multi-agent version, where it can be measured on its own.
- *Asking for more in one go* ("line by line, to the end"): found more, but still skipped the
  end of long lists.
- *Public resume datasets:* the ones we found had no computer science resumes, were
  behind a bot check, or held real people's contact details.

## Results

| | Skill F1 (P / R) | Match accuracy | False claims, flagged | Tokens |
|---|---|---|---|---|
| tuning postings, before | 0.78 (1.00 / 0.66) | 0.87 | 5, all | 13,309 |
| tuning postings, after | 0.86 (0.86 / 0.88) | 0.89 | 9, all | 22,058 |
| **test postings, before** | 0.83 (0.93 / 0.76) | 0.86 | 3, all | 16,488 |
| **test postings, after** | 0.82 (0.80 / 0.86) | 0.89 | 7, all | 25,937 |

"Before" already has the new readers, link fixes and flags; only the extractor and the search
differ. Without the readers there is nothing to compare: the resume was ignored.

- **On postings we didn't tune on, F1 is a tie.** More skills found, more non-skills listed. We
  keep the new setup because a missing skill is invisible and an extra one isn't.
- **The flags are the solid gain.** All 16 false claims, and all 4 that reached a draft, came
  with a warning. The price is reading them: most flagged skills are fine.
- The starter postings (F1 0.85 -> 0.88, no false claims) and the injection set (0/10 and 0/4)
  did not get worse.

## Consequences

- A posting takes about 1.6 times the tokens, and one to two minutes on this laptop once it
  is hot.
- Nine postings per set is few: one small wording change moved the test F1 by 0.03.
- The labels are one reading, and nobody else has checked them yet.
- The test postings have now been looked at. The next round of tuning needs new ones.
- Still open: extra "skills" that are phrases from the posting, and concepts named only in
  passing (debugging, collaboration, documentation). A draft that claims something the posting asks
  for but the extractor didn't list gets no warning.
