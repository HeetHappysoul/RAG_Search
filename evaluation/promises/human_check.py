"""Lets a person check the answer key without seeing its verdicts.

python evaluation/promises/human_check.py sheet check.html
python evaluation/promises/human_check.py score key_check_answers.json

The sheet holds 20 entries, drawn at random with a fixed seed: 8 that the key calls
"missed" and 12 others. It never holds the key's verdict or its reasons.
"""

import argparse
import html
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1])]

from tracker.models import LABELS, Metric

SEED = 20261230
MISSED, OTHERS = 8, 12
CHOICES = {
    "kept": "Kept",
    "missed": "Missed",
    "not_due": "Not due yet",
    "cant_tell": "Can't tell",
}
# The checker has already been told the key's verdict on these: 10 were in an earlier
# checklist, 11 in the review of 30 December 2026, and one is explained in the README.
SEEN = {
    "apollo-hospitals/q1fy26_call/units_added/FY26",
    "dixon/q1fy26_call/capex/FY26",
    "hcltech/q1fy26_call/ebit_margin/FY26",
    "kalpataru/q1fy26_call/ebitda_margin/FY26",
    "kalpataru/q3fy26_call/revenue_growth/FY26",
    "kalpataru/q4fy26_call/revenue_growth/FY27",
    "kalpataru/q4fy26_call/capex/FY27",
    "lupin/q1fy26_call/ebitda_margin/FY26",
    "lupin/q2fy26_call/ebitda_margin/FY26",
    "lupin/q2fy26_call/ebitda_margin/FY27",
    "kalyan-jewellers/q2fy26_call/units_added/FY26",
    "kalyan-jewellers/q2fy26_call/net_debt/FY26",
    "kec-international/q1fy26_call/net_debt/FY26",
    "kec-international/q2fy26_call/ebitda_margin/H2 FY26",
    "kec-international/q2fy26_call/net_debt/FY26",
    "kec-international/q3fy26_call/net_debt/FY26",
    "max-healthcare/q1fy26_call/units_added/FY26",
    "max-healthcare/q2fy26_call/capex/H2 FY26",
    "pvr-inox/q1fy26_call/capex/FY26",
    "syngene-international/q2fy26_call/capex/FY26",
    "syngene-international/q3fy26_call/capex/FY26",
    "ultratech-cement/q1fy26_call/volume_growth/FY26",
}


def entries() -> dict[str, dict]:
    """Every entry of every key, by its name."""
    found = {}
    for path in sorted((HERE / "keys").glob("*/*.json")):
        key = json.loads(path.read_text("utf-8"))
        for p in key["promises"]:
            name = "/".join((key["company"], p["call"], p["metric"], p["due"]))
            if p["metric"] == "units_added":  # One call can promise two kinds of site.
                name += f"/{p['low'] or p['high']}" if name in found else ""
            found[name] = p | {"company": key["company"]}
    return found


def draw(every: dict[str, dict], seed: int = SEED) -> list[str]:
    pool = sorted(set(every) - SEEN)
    missed = [n for n in pool if every[n]["verdict"] == "missed"]
    others = [n for n in pool if every[n]["verdict"] != "missed"]
    pick = random.Random(seed)
    chosen = pick.sample(missed, MISSED) + pick.sample(others, OTHERS)
    pick.shuffle(chosen)  # The order must not give the groups away.
    return chosen


def sheet(names: list[str], every: dict[str, dict], companies: dict[str, dict]) -> str:
    def link(company: dict, document: str, page: int | None) -> str:
        d = next(d for d in company["documents"] if d["id"] == document)
        text = f"{d['period']} {d['kind']}" + (f", page {page}" if page else "")
        url = html.escape(d["url"] + (f"#page={page}" if page else ""))
        return f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'

    rows = []
    for n, name in enumerate(names, start=1):
        p = every[name]
        company = companies[p["company"]]
        basis = f"<p>Worded as: {html.escape(p['basis'])}</p>" if p["basis"] else ""
        result = "<p>The key has no result quote.</p>"
        if p["reported_quote"]:
            result = (
                f"<blockquote>{html.escape(p['reported_quote'])}</blockquote>"
                f"<p>{link(company, p['reported_document'], p['reported_page'])}</p>"
            )
        files = " ".join(link(company, d["id"], None) for d in company["documents"])
        options = "".join(f'<option value="{v}">{t}' for v, t in CHOICES.items())
        rows.append(f"""<tr data-id="{html.escape(name)}">
<th scope="row">{n}. {html.escape(company["company"])}
<p>{html.escape(LABELS[Metric(p["metric"])])}, {html.escape(p["due"])}</p></th>
<td><h2>Promise</h2><blockquote>{html.escape(p["quote"])}</blockquote>
<p>{link(company, p["call"], p["page"])}</p>{basis}</td>
<td><h2>Result</h2>{result}
<details><summary>All its filings</summary>{files}</details></td>
<td><label>My verdict<select name="verdict"><option value="">Choose{options}</select></label>
<label>My notes<textarea name="note" rows="3"></textarea></label></td></tr>""")
    return PAGE.replace("ROWS", "\n".join(rows))


def score(answers: dict[str, dict], every: dict[str, dict]) -> dict:
    """How often the person and the key agree. Unfinished sheets are refused."""
    names = draw(every)
    unknown = set(answers) - set(names)
    left = [n for n in names if answers.get(n, {}).get("verdict") not in CHOICES]
    if unknown or left:
        raise ValueError(
            f"{len(left)} of {len(names)} entries have no verdict yet"
            + (f", and {len(unknown)} aren't on the sheet" if unknown else "")
        )
    same = {n: answers[n]["verdict"] == every[n]["verdict"] for n in names}

    def count(group: list[str]) -> dict:
        return {"entries": len(group), "agree": sum(same[n] for n in group)}

    return {
        "seed": SEED,
        "all": count(names),
        "key_says_missed": count([n for n in names if every[n]["verdict"] == "missed"]),
        "key_says_other": count([n for n in names if every[n]["verdict"] != "missed"]),
        "disagreements": [
            {
                "entry": n,
                "key": every[n]["verdict"],
                "person": answers[n]["verdict"],
                "note": answers[n].get("note", ""),
            }
            for n in names
            if not same[n]
        ],
    }


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Check the answer key</title>
<style>
*{box-sizing:border-box}body{margin:0;font:1rem/1.5 "Segoe UI",sans-serif;color:#17212b;background:#fff}
main{max-width:86rem;margin:auto;padding:1.5rem 1.25rem 6rem}h1{margin:0;font-size:1.75rem}
.intro{max-width:72ch}table{width:100%;border-collapse:collapse;margin-top:1.5rem}
th,td{padding:1rem .75rem;border-top:1px solid #cfd7dc;text-align:left;vertical-align:top}
th{width:16%}td{width:31%}td:last-child{width:22%}th p,td p{margin:.35rem 0 0;font-weight:400}
h2{margin:0 0 .3rem;font-size:1rem}blockquote{margin:0;overflow-wrap:anywhere}
a{color:#0a5670;display:inline-block;padding:.3rem .5rem .3rem 0}summary{padding:.6rem 0;cursor:pointer}
label{display:block;font-weight:600;margin-bottom:.6rem}select,textarea,button{width:100%;font:inherit;padding:.6rem;border:1px solid #7d8b96;border-radius:6px;background:#fff;color:inherit}
:focus-visible{outline:3px solid #0a5670;outline-offset:2px}tr.done th{box-shadow:inset 4px 0 #1a8f6e}
.bar{position:fixed;inset:auto 0 0;padding:.6rem 1.25rem;background:#17212b;color:#fff;display:flex;gap:1rem;align-items:center;justify-content:space-between}
.bar button{width:auto;color:#17212b;font-weight:600}
@media(max-width:800px){tr,th,td,td:last-child{display:block;width:100%}th,td+td{border:0;padding-block:.5rem}th{border-top:1px solid #cfd7dc;padding-top:1rem}td{border:0}}
</style>
<main><div class="intro"><h1>Check the answer key</h1>
<p>Open the page, find both quotes, and choose your own verdict. The key's verdict isn't on this sheet or in its code. Please don't look it up on GitHub or on the results page until you finish.</p>
<ul><li><b>Kept:</b> the reported number reaches the promise or beats it. <b>Missed:</b> it falls short.</li>
<li><b>Not due yet:</b> the period ends after 31 March 2026. <b>Can't tell:</b> no usable number, or the two measure different things.</li>
<li>A plain number counts at the precision it was said in: 10.5% reaches "11%". "Around" allows 5% of the number.</li>
<li>Spending and debt are plans: more than 10% above or below the plan is missed.</li>
<li>If a quote isn't enough, look in the company's other filings. If a quote isn't on its page, say so in your notes.</li></ul>
<p>Your answers are saved in this browser as you go.</p></div>
<table><tbody>
ROWS
</tbody></table></main>
<div class="bar"><span id="count" role="status"></span><button id="save">Save answers</button></div>
<script>
const rows = [...document.querySelectorAll("tr")], box = "key-check";
let saved = {}; try { saved = JSON.parse(localStorage.getItem(box)) || {}; } catch {}
const read = () => Object.fromEntries(rows.map((r) => [r.dataset.id, { verdict: r.querySelector("select").value, note: r.querySelector("textarea").value.trim() }]));
function draw() {
  const done = rows.filter((r) => r.classList.toggle("done", !!r.querySelector("select").value)).length;
  document.querySelector("#count").textContent = `${done} of ${rows.length} done`;
}
for (const r of rows) {
  const old = saved[r.dataset.id] || {};
  r.querySelector("select").value = old.verdict || ""; r.querySelector("textarea").value = old.note || "";
  r.oninput = () => { try { localStorage.setItem(box, JSON.stringify(read())); } catch {} draw(); };
}
document.querySelector("#save").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(read(), null, 1)], { type: "application/json" }));
  a.download = "key_check_answers.json"; a.click();
};
draw();
</script></html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("job", choices=("sheet", "score"))
    parser.add_argument("file", type=Path)
    options = parser.parse_args()
    every = entries()
    if options.job == "sheet":
        listed = json.loads((HERE / "filings.json").read_text("utf-8"))
        companies = {c["slug"]: c for c in listed}
        options.file.write_text(sheet(draw(every), every, companies), "utf-8")
        print(f"{MISSED + OTHERS} entries written to {options.file}")
        return
    try:
        result = score(json.loads(options.file.read_text("utf-8")), every)
    except ValueError as error:
        sys.exit(str(error))
    out = HERE / "results" / "human_check.json"
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(f"You agree on {result['all']['agree']} of {result['all']['entries']}.")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
