# Company promises: a test set

Can a tool find the numbers that management promised on earnings calls, and tell whether the company kept them? This folder lets you measure that for your own tool.

| Set | Companies | Promises | Use it for |
|---|---|---|---|
| `practice` | 3 | 29 | Building and tuning |
| `blind` | 7 | 46 | Testing |
| `blind2` | 10 | 62 | Testing |

All 20 companies are listed in India, and the filings cover April 2025 to March 2026: four earnings calls and one full-year results document for each.

**What is in the key:** the promise, its period, the exact quote and page, the reported number with its own quote and page, a verdict, and a flag for entries that a fair person could dispute.

## Score your own tool

You need Python 3.11 or newer. Your tool can be anything that writes a JSON file.

**1. Get the filings.** They belong to the companies, so this repo only has links. The script downloads them from the original sites and checks that each file is the one the key was written from.

```
python evaluation/promises/get_filings.py blind2 --to filings
```

If a link has moved, the script says so. Scores are only comparable if you have all the files.

**2. Run your tool** on the PDFs, and write one entry for each promise it finds:

```json
[
  {
    "company": "dixon",
    "call": "q1fy26_call",
    "metric": "capex",
    "due": "FY26",
    "low": 1150,
    "high": 1200,
    "verdict": "kept"
  }
]
```

- `call`: `q1fy26_call`, `q2fy26_call`, `q3fy26_call` or `q4fy26_call`.
- `metric`: one of the names in [LABELLING.md](LABELLING.md), which also says what counts as a promise.
- `due`: a fiscal period such as `FY26`, `Q4 FY26` or `H1 FY27`. FY26 ends in March 2026.
- `low` and `high`: one number goes in both. "At least 15" fills only `low`. Leave the other one `null`.
- `verdict`: `kept`, `missed`, `not_due` or `cant_tell`, as of 31 March 2026.

**3. Score it.**

```
python -m pip install pydantic
python evaluation/promises/score_mine.py blind2 my_answers.json --details
```

## What the scores mean

- **Found:** same call, metric, period and number, within 1%.
- **Right:** found, with the right verdict. This is the main score.
- **Extra:** in your list but not in the key. Some may be fair promises that the key left out.
- **Wrongly called "missed":** the worst mistake, because it accuses a real company of something it didn't do. An extra promise called "missed" counts here too. Always give this number next to the main score.

## Please keep it fair

- Tune on `practice` only. If you looked at `blind` or `blind2` while building, say so next to your score.
- Run the final version once and report that run. If you run it again, give every result.
- The answers are public, so a model trained on this repo may have seen them.

## Scores so far

| Tool | `blind`: right | Wrongly "missed" | `blind2`: right | Wrongly "missed" |
|---|---|---|---|---|
| Keyword rules | 7 of 46 | 21 | 2 of 62 | 12 |
| Earlier version of this project | 22 of 46 | 4 | 14 of 62 | 2 |
| Promise checker, blind run | 28 of 46 | 0 | 29 of 62 | 1 |

The checker was changed between the two sets, and each set was unseen when it ran.

## Limits of the key

- **AI agents wrote it and no person has checked it yet.** For each company, one agent read the filings and wrote the key, and a second one checked it. For `blind2`, the second one also read all the calls and wrote its own list before it opened the first draft. None of them were given the checker's code or its results.
- A person's check has been prepared but not done. `human_check.py sheet check.html` draws 20 entries with a fixed seed and hides the key's verdicts. `human_check.py score` then counts how often the person agrees. Its result will be published here, whatever it is.
- The flag `unsure` marks entries that a fair person could dispute: 15 of 46 in `blind` and 27 of 62 in `blind2`. The script also gives a score without them.
- It covers one financial year, one country and companies that publish text PDFs in English.
- It says what was promised and reported. It is not investment advice.

Found a mistake in the key? Please open an issue with the company, the page and the right quote.

## Licence

The answer keys are under [CC BY 4.0](keys/LICENSE), so you can use and change them if you credit this project (link to https://github.com/HeetHappysoul/RAG_Search). The scripts are under [MIT](../../LICENSE). The quotes in the keys belong to the companies and aren't covered.

## Files

| File | What it is |
|---|---|
| `keys/` | The answer keys, one file for each company |
| `filings.json` | Links to the filings, with dates and fingerprints (SHA-256) |
| `LABELLING.md` | The rules the keys follow |
| `get_filings.py` | Downloads and checks the filings |
| `score_mine.py` | Scores your answers |
| `score.py`, `run.py`, `baselines.py` | The scoring code, and the runs behind the published results |
| `results/` | Every published result, with each quote |
