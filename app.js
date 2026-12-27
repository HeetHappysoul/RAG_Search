const main = document.querySelector("#main");
const WORDS = { missed: "Missed", kept: "Kept", cant_tell: "Can't tell", not_due: "Not due yet" };
const ORDER = ["missed", "kept", "cant_tell", "not_due"];

// Text only ever goes in through textContent, because it comes from other people's PDFs.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

const day = (iso) =>
  new Date(`${iso}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

function source(company, part, lead) {
  const d = company.documents[part.document];
  const what = d.kind === "call" ? `${d.period} call` : `${d.period} results`;
  const link = /^https:\/\//.test(d.url)
    ? el("a", { href: `${d.url}#page=${part.page}`, target: "_blank", rel: "noopener" }, `page ${part.page} of the PDF`)
    : `page ${part.page}`;
  return el("p", { className: "from" }, `${lead ? `${lead}, ` : ""}${what}, ${day(d.date)}, `, link);
}

const quote = (text) => el("blockquote", {}, el("mark", { textContent: text }));

/** The same number for the same period, said on several calls, is one story. */
function stories(company) {
  const found = new Map();
  for (const p of company.promises) {
    const key = `${p.metric}|${p.due}`;
    found.set(key, [...(found.get(key) ?? []), p]);
  }
  const first = (list) => Math.min(...list.map((p) => ORDER.indexOf(p.verdict)));
  return [...found.values()].sort((a, b) => first(a) - first(b));
}

function verdictLine(list) {
  const kinds = ORDER.filter((v) => list.some((p) => p.verdict === v));
  const text = kinds.map((v) => {
    const n = list.filter((p) => p.verdict === v).length;
    return list.length === 1 ? WORDS[v] : n === list.length ? `${WORDS[v]}, said on ${n} calls` : `${WORDS[v]} ${n}`;
  });
  return el("p", { className: `verdict ${kinds[0]}` }, text.join(", "));
}

function resultSide(company, list) {
  const known = list.find((p) => p.result);
  if (!known) {
    const waiting = list.every((p) => p.verdict === "not_due");
    const why = waiting ? "This period isn't over in the filings read so far." : list.find((p) => p.verdict !== "not_due").reason;
    return el("div", {}, el("h3", { textContent: "What they reported" }), el("p", { className: "why" }, why));
  }
  const bad = list.some((p) => p.verdict === "missed");
  const r = known.result;
  // "Missed" can also mean spending more than planned, so the reason is always shown.
  const reasons = list.filter((p) => p.verdict === "missed").map((p) => p.reason);
  const unsure = list.filter((p) => p.verdict === "cant_tell").map((p) => p.reason);
  return el(
    "div", {},
    el("h3", { textContent: "What they reported" }),
    el("div", { className: "step" },
      el("p", { className: `number${bad ? " missed-number" : ""}` }, known.reported),
      quote(r.quote),
      r.before_quote && r.before_quote !== r.quote ? quote(r.before_quote) : null,
      source(company, r),
      known.worked_out ? el("p", { className: "why" }, `The growth is worked out from ${known.worked_out}.`) : null,
      ...[...new Set(reasons)].map((text) => el("p", { className: "why" }, text)),
      ...[...new Set(unsure)].map((text) => el("p", { className: "why" }, `Can't tell: ${text}`)),
    ),
  );
}

function story(company, list) {
  const said = list.map((p) =>
    el("li", { className: "step" },
      el("p", { className: "number" }, p.promised, p.basis ? el("small", {}, ` ${p.basis}`) : null),
      quote(p.promise.quote),
      source(company, p.promise, p.promise.confirmed ? `Asked by an analyst, confirmed by ${p.promise.speaker}` : p.promise.speaker),
      list.length > 1 && new Set(list.map((x) => x.verdict)).size > 1 ? el("p", { className: `verdict ${p.verdict}` }, WORDS[p.verdict]) : null,
    ));
  return el("section", { className: "item" },
    el("div", { className: "top" }, el("h2", { textContent: `${list[0].metric}, ${list[0].due}` }), verdictLine(list)),
    el("div", { className: "two" },
      el("div", {}, el("h3", { textContent: "What they said" }), el("ol", {}, ...said)),
      resultSide(company, list)));
}

const count = (company, verdict) => company.promises.filter((p) => p.verdict === verdict).length;

function companyPage(company) {
  const calls = Object.values(company.documents).filter((d) => d.kind === "call").length;
  const total = company.promises.length;
  document.title = `${company.name}: Promise checker`;
  return [
    el("a", { className: "back", href: "#" }, "All companies"),
    el("div", { className: "company" },
      el("h1", { textContent: company.name }),
      el("p", { className: "lead" }, total
        ? `${total} ${total === 1 ? "promise" : "promises"} with a number, from ${calls} earnings calls about FY26.`
        : `Nothing to show. In ${calls} earnings calls about FY26, the program found no promise that also matches the answer key.`)),
    ...stories(company).map((list) => story(company, list)),
  ];
}

function table(head, rows, className = "") {
  return el("div", { className: "scroll" }, el("table", { className },
    el("thead", {}, el("tr", {}, ...head.map((h) => el("th", { scope: "col", textContent: h })))),
    el("tbody", {}, ...rows)));
}

function tested(test) {
  if (!test) return el("section", { id: "tested", className: "tested" });
  const names = { keywords: "Keyword rules, no AI", old_rag: "The earlier version of this project", tracker: "This version" };
  const rows = Object.entries(names).filter(([k]) => test.systems[k]).map(([k, name]) => {
    const s = test.systems[k];
    return el("tr", { className: k === "tracker" ? "best" : "" },
      ...[name, `${s.found} of ${s.promises}`, `${s.right} of ${s.promises}`, s.extra, s.wrongly_missed].map((t) => el("td", {}, String(t))));
  });
  return el("section", { id: "tested", className: "tested" },
    el("h2", { textContent: "How well it works" }),
    el("p", {}, `The program was locked, then run once on ${test.companies} companies it had never seen. Its results were compared with an answer key of ${test.systems.tracker.promises} promises. AI agents that couldn't see the program wrote and checked that key from the PDFs. No person has checked it yet.`),
    table(["", "Promises found", "Right verdict", "Extra promises", "Wrongly called missed"], rows),
    el("p", {}, "The last column matters most, because wrongly saying that a company missed a promise is the worst mistake here. ",
      el("a", { href: "https://github.com/HeetHappysoul/RAG_Search#test-results" }, "Read how the test was done"), "."));
}

function home(data) {
  document.title = "Promise checker";
  const rows = [...data.companies].sort((a, b) => count(b, "missed") - count(a, "missed") || a.name.localeCompare(b.name)).map((c) =>
    el("tr", {},
      el("td", {}, el("a", { href: `#${c.slug}` }, c.name), el("span", { className: "sector" }, c.sector)),
      ...ORDER.map((v) => {
        const n = count(c, v);
        return el("td", { className: n ? `is-${v}` : "none" }, String(n));
      })));
  return [
    el("div", { className: "intro" },
      el("h1", { textContent: "Did they do what they said?" }),
      el("p", { className: "lead" }, "Managers give targets on earnings calls, such as “20% growth this year”. This finds those promises, looks up what the company reported later, and shows you both quotes.")),
    el("p", { className: "count" }, `Every kept and missed result here also matches an answer key made separately from the same filings. ${data.left_out} results that didn’t match are left out.`),
    table(["Company", ...ORDER.map((v) => WORDS[v])], rows, "companies"),
    tested(data.test),
  ];
}

function show(data) {
  const slug = decodeURIComponent(location.hash.slice(1));
  const company = data.companies.find((c) => c.slug === slug);
  main.replaceChildren(...(company ? companyPage(company) : home(data)));
  if (slug === "tested") document.querySelector("#tested").scrollIntoView();
  else window.scrollTo(0, 0);
}

try {
  const response = await fetch("data.json");
  if (!response.ok) throw new Error(response.status);
  const data = await response.json();
  addEventListener("hashchange", () => show(data));
  show(data);
} catch {
  main.replaceChildren(el("p", { className: "lead" }, "The results didn't load. Check your connection and reload the page."));
}
