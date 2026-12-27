import { EMPTY, VERDICTS, WORDS, address, csv, matches, periodOrder, pick, readAddress, scale, stories } from "./data.js";

const main = document.querySelector("#main");
const wide = matchMedia("(min-width: 1000px)");
const ISSUES = "https://github.com/HeetHappysoul/RAG_Search/issues/new";
let data, all, now;

// Text only ever goes in through textContent, because it comes from other people's PDFs.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.includes("-") || name === "role") node.setAttribute(name, value);
    else node[name] = value;
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `icons.svg#${name}`);
  svg.append(use);
  return svg;
}

let hide;
function say(text) {
  const toast = document.querySelector("#said");
  toast.textContent = text;
  toast.classList.add("on");
  clearTimeout(hide);
  hide = setTimeout(() => toast.classList.remove("on"), 2500);
}

const day = (iso) =>
  new Date(`${iso}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const verdict = (v, text = WORDS[v]) => el("span", { className: `verdict ${v}` }, icon(v), text);
const quote = (text) => el("blockquote", {}, el("mark", { textContent: text }));
const shortCall = (company, p) => `${company.documents[p.promise.document].period.split(" ")[0]} call`;

function pdf(d, page, text) {
  if (!/^https:\/\//.test(d.url)) return text;
  return el("a", { href: page ? `${d.url}#page=${page}` : d.url, target: "_blank", rel: "noopener", className: "out" }, text, icon("open"), el("span", { className: "hidden" }, " (opens the PDF in a new tab)"));
}

function source(company, part, lead) {
  const d = company.documents[part.document];
  const what = d.kind === "call" ? `${d.period} call` : `${d.period} results`;
  return el("p", { className: "from" }, `${lead ? `${lead}, ` : ""}${what}, ${day(d.date)}. `, pdf(d, part.page, `Page ${part.page}`));
}

/* ---- One promise ---- */

/** Each call's promise as a bar, and the reported number as one line through all of them. */
function chart(story) {
  const s = scale(story);
  if (!s) return null;
  const at = (node, from, to = null) => {
    node.style.left = `${from}%`;
    if (to !== null) node.style.width = `${to - from}%`;
    return node;
  };
  const line = () => s.value !== null && at(el("i", { className: `rule ${story.verdict}` }), s.value);
  const zero = () => s.zero !== null && at(el("i", { className: "zero" }), s.zero);
  const rows = story.promises.map((p, i) => {
    const r = s.rows[i];
    const point = r.to - r.from < 1.5;
    const bar = at(el("i", { className: `band${point ? " point" : ""}${r.openLeft ? " open-left" : ""}${r.openRight ? " open-right" : ""}` }), r.from, point ? null : r.to);
    return [el("span", { className: "when" }, shortCall(story.company, p)), el("span", { className: "track" }, zero(), line(), bar), el("span", { className: "amount" }, p.promised)];
  });
  const result = s.value !== null && [
    el("span", { className: "when" }, "Reported"),
    el("span", { className: "track" }, zero(), line(), at(el("i", { className: `dot ${story.verdict}` }), s.value)),
    el("span", { className: "amount strong" }, story.known.reported),
  ];
  const text = `${story.promises.map((p) => `${shortCall(story.company, p)}: ${p.promised}`).join(". ")}. ${s.value !== null ? `Reported: ${story.known.reported}` : "Nothing reported yet"}.`;
  return el("figure", { className: "chart" },
    el("figcaption", {}, s.value !== null ? "Promised and reported" : "Promised"),
    el("div", { className: "plot", role: "img", "aria-label": text }, rows, result || null));
}

function reportedPart(story) {
  const { company, promises, known } = story;
  const reasons = (v) => [...new Set(promises.filter((p) => p.verdict === v).map((p) => p.reason))];
  if (!known) {
    const waiting = promises.every((p) => p.verdict === "not_due");
    return el("section", {}, el("h3", {}, "What they reported"),
      el("p", {}, waiting ? "This period isn't over in the filings read so far." : reasons("cant_tell")[0] ?? promises[0].reason));
  }
  const r = known.result;
  return el("section", {}, el("h3", {}, "What they reported"),
    el("p", { className: "number" }, known.reported),
    quote(r.quote),
    r.before_quote && !r.quote.includes(r.before_quote) ? quote(r.before_quote) : null,
    source(company, r),
    known.worked_out ? el("p", { className: "why" }, `The growth is worked out from ${known.worked_out}.`) : null,
    // "Missed" can also mean spending more than planned, so the reason is always shown.
    ["missed", "kept"].flatMap(reasons).map((text) => el("p", { className: "why" }, text)),
    reasons("cant_tell").map((text) => el("p", { className: "why" }, `Can't tell: ${text}`)));
}

function detail(story) {
  const { company, promises } = story;
  const mixed = new Set(promises.map((p) => p.verdict)).size > 1;
  const share = el("button", { type: "button", className: "button" }, icon("link"), "Copy link");
  share.onclick = async () => {
    const link = `${location.origin}${location.pathname}${address(EMPTY, story.id)}`;
    try {
      await navigator.clipboard.writeText(link);
      say("Link copied");
    } catch {
      prompt("Copy this link", link);
    }
  };
  const report = `${ISSUES}?${new URLSearchParams({ title: `Wrong result: ${company.name}, ${story.metric}, ${story.due}`, body: "What is wrong, and on which page of the filing did you see it?\n" })}`;
  return el("article", { className: "detail", "aria-labelledby": "open-title" },
    el("a", { className: "back", href: address(now.filters) }, icon("back"), "All results"),
    el("div", { className: "top" },
      el("div", {},
        el("a", { className: "company-link", href: address({ ...EMPTY, company: company.slug }) }, company.name),
        el("h2", { id: "open-title", tabIndex: -1 }, `${story.metric}, ${story.due}`)),
      verdict(story.verdict, mixed ? `${WORDS[story.verdict]} on ${promises.filter((p) => p.verdict === story.verdict).length} of ${promises.length} calls` : undefined)),
    chart(story),
    el("section", {}, el("h3", {}, promises.length > 1 ? `What they said, on ${promises.length} calls` : "What they said"),
      el("ol", { className: "calls" }, promises.map((p) => el("li", {},
        el("div", { className: "line" }, el("p", { className: "number" }, p.promised), mixed ? verdict(p.verdict) : null),
        p.basis ? el("p", { className: "basis" }, p.basis) : null,
        quote(p.promise.quote),
        source(company, p.promise, p.promise.confirmed ? `Asked by an analyst, confirmed by ${p.promise.speaker}` : p.promise.speaker))))),
    reportedPart(story),
    el("div", { className: "actions" }, share,
      el("a", { className: "button", href: report, target: "_blank", rel: "noopener" }, icon("flag"), "Report a mistake")));
}

/* ---- The list ---- */

function row(story, current) {
  return el("li", {}, el("a", { className: "row", href: address(now.filters, story.id), "data-id": story.id, ...(current ? { "aria-current": "true" } : {}) },
    el("span", { className: "what" }, el("strong", {}, story.company.name), el("span", {}, `${story.metric}, ${story.due}`)),
    el("span", { className: "pair" },
      el("span", {}, el("small", {}, "Promised"), story.latest.promised),
      el("span", {}, el("small", {}, "Reported"), story.known?.reported || "–")),
    verdict(story.verdict)));
}

function chooser(name, label, options) {
  const select = el("select", { id: `f-${name}`, name }, options.map(([value, text]) => el("option", { value }, text)));
  select.value = now.filters[name];
  select.onchange = () => go({ ...now.filters, [name]: select.value });
  return el("div", { className: "field" }, el("label", { htmlFor: `f-${name}` }, label), select);
}

const options = (first, values) => [["", first], ...[...new Set(values)].map((v) => [v, v])];
const go = (filters, open = "") => { location.hash = address(filters, open); };

function companyStrip(company) {
  const own = all.filter((s) => s.company === company).flatMap((s) => s.promises);
  const files = Object.values(company.documents).sort((a, b) => a.date.localeCompare(b.date));
  return el("section", { className: "strip" },
    el("div", {}, el("h1", {}, company.name), el("p", {}, `${company.sector}. `, own.length
      ? `${plural(own.length, "result")} shown.`
      : "No result to show: the program found no promise here that also matches the answer key.")),
    el("ul", { className: "files", "aria-label": "Filings" }, files.map((d) => el("li", {}, pdf(d, 0, d.kind === "call" ? `${d.period} call` : `${d.period} results`)))));
}

function workspace() {
  const company = data.companies.find((c) => c.slug === now.filters.company);
  const search = el("input", { id: "f-q", type: "search", placeholder: "Company, measure or words from a quote", value: now.filters.q, autocomplete: "off", spellcheck: false });
  let wait;
  search.oninput = () => {
    clearTimeout(wait);
    // The address changes without a new history entry for every letter.
    wait = setTimeout(() => { history.replaceState(null, "", address({ ...now.filters, q: search.value.trim() })); show(); }, 150);
  };
  const save = el("button", { type: "button", className: "button" }, icon("download"), "Download CSV");
  save.onclick = () => {
    const url = URL.createObjectURL(new Blob([csv(pick(all, now.filters))], { type: "text/csv" }));
    el("a", { href: url, download: "promises.csv" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    say("CSV saved to your downloads");
  };
  const dues = [...new Set(all.map((s) => s.due))].sort((a, b) => periodOrder(a) - periodOrder(b));
  const names = [...data.companies].sort((a, b) => a.name.localeCompare(b.name)).map((c) => [c.slug, c.name]);
  return el("div", { className: "workspace" },
    company ? companyStrip(company) : el("div", { className: "intro" },
      el("h1", {}, "Did they do what they said?"),
      el("p", { className: "lead" }, "The numbers that managers promised on earnings calls, next to what the company reported later. Both quotes are shown, with the page.")),
    el("form", { className: "filters", role: "search", onsubmit: (e) => e.preventDefault() },
      el("div", { className: "field grow" }, el("label", { htmlFor: "f-q" }, "Search"), el("div", { className: "searchbox" }, icon("search"), search)),
      chooser("company", "Company", [["", "All companies"], ...names]),
      chooser("metric", "Measure", options("All measures", all.map((s) => s.metric).sort())),
      chooser("due", "Period", options("All periods", dues)),
      chooser("sort", "Sort by", [["", "Verdict"], ["company", "Company"], ["period", "Period"]])),
    el("div", { className: "verdicts", role: "group", "aria-label": "Verdict" }),
    el("div", { className: "summary" }, el("p", { id: "count", role: "status" }), save),
    el("div", { className: "panes" }, el("div", { className: "list" }), el("div", { className: "side" })));
}

function fill() {
  const found = pick(all, now.filters);
  const opened = all.find((s) => s.id === now.open);
  const shown = opened ?? (wide.matches ? found[0] : null);
  const others = all.filter((s) => matches(s, now.filters, "verdict"));
  const tabs = [["", "All", others.length], ...VERDICTS.map((v) => [v, WORDS[v], others.filter((s) => s.promises.some((p) => p.verdict === v)).length])];
  main.querySelector(".verdicts").replaceChildren(...tabs.map(([v, text, n]) => {
    const tab = el("button", { type: "button", className: `tab ${v}`, "aria-pressed": String(now.filters.verdict === v) }, v ? icon(v) : null, text, el("span", { className: "n" }, String(n)));
    tab.onclick = () => { go({ ...now.filters, verdict: v }); requestAnimationFrame(() => main.querySelector(`.tab[aria-pressed="true"]`)?.focus()); };
    return tab;
  }));
  const filtered = Object.entries(now.filters).some(([k, v]) => v && k !== "sort");
  const calls = found.reduce((n, s) => n + s.promises.length, 0);
  main.querySelector("#count").replaceChildren(
    `${plural(found.length, "promise")}, said ${plural(calls, "time")}. `,
    filtered ? el("a", { href: address({ ...EMPTY, sort: now.filters.sort }) }, "Clear filters") : "");
  main.querySelector(".summary .button").disabled = !found.length;
  const gone = now.open && !opened && el("p", { className: "notice", role: "alert" }, "The result in this link isn't here. It may have been corrected or removed.");
  main.querySelector(".list").replaceChildren(...(gone ? [gone] : []), found.length
    ? el("ul", { className: "rows" }, found.map((s) => row(s, s === shown)))
    : el("div", { className: "empty" }, el("h2", {}, "Nothing matches"), el("p", {}, "Try fewer words, or start again."), el("a", { className: "button", href: "#/" }, "Clear filters")));
  main.querySelector(".side").replaceChildren(...(shown ? [detail(shown)] : []));
  main.querySelector(".workspace").classList.toggle("reading", Boolean(opened));
  document.title = `${opened ? `${opened.company.name}, ${opened.metric} ${opened.due}: ` : ""}Promise checker`;
}

/* ---- Companies ---- */

function table(head, rows, className = "") {
  // On a phone each row becomes a small block, so every number carries its column's name.
  const names = head.map((h) => (typeof h === "string" ? h : h.textContent));
  for (const r of rows) [...r.cells].forEach((c, i) => {
    c.dataset.label = names[i];
    c.setAttribute("role", i ? "cell" : "rowheader");
  });
  rows.forEach((r) => r.setAttribute("role", "row"));
  return el("table", { className, role: "table" },
    el("thead", { role: "rowgroup" }, el("tr", { role: "row" }, head.map((h) => el("th", { scope: "col", role: "columnheader" }, h)))),
    el("tbody", { role: "rowgroup" }, rows));
}

function companiesPage() {
  document.title = "Companies: Promise checker";
  const count = (c, v) => c.promises.filter((p) => p.verdict === v).length;
  const most = Math.max(...data.companies.map((c) => c.promises.length));
  const rows = [...data.companies].sort((a, b) => b.promises.length - a.promises.length || a.name.localeCompare(b.name)).map((c) => {
    const bar = el("div", { className: "stack", "aria-hidden": "true" }, VERDICTS.filter((v) => count(c, v)).map((v) => {
      const part = el("i", { className: v, title: `${WORDS[v]}: ${count(c, v)}` });
      part.style.width = `${(count(c, v) / most) * 100}%`;
      return part;
    }));
    return el("tr", {},
      el("th", { scope: "row" }, el("a", { href: address({ ...EMPTY, company: c.slug }) }, c.name), el("span", { className: "sector" }, c.sector)),
      el("td", { className: "bar-cell" }, bar),
      VERDICTS.map((v) => el("td", { className: count(c, v) ? "" : "none" }, String(count(c, v)))));
  });
  return el("div", {}, el("div", { className: "intro" }, el("h1", {}, "Companies"),
    el("p", { className: "lead" }, "Each promise counts once for every call it was made on. A company with more misses here isn't always worse: it may just give more numbers.")),
    table(["Company", "", ...VERDICTS.map((v) => verdict(v))], rows, "companies"));
}

/* ---- Accuracy ---- */

const SYSTEMS = { tracker: "This program", old_rag: "Its earlier version", keywords: "Keyword rules, no AI" };

function testPart(test, i) {
  const t = test.systems.tracker;
  const rows = Object.entries(SYSTEMS).filter(([k]) => test.systems[k]).map(([k, name]) => {
    const s = test.systems[k];
    return el("tr", { className: k === "tracker" ? "best" : "" }, el("th", { scope: "row" }, name),
      [`${s.found} of ${s.promises}`, `${s.right} of ${s.promises}`, s.extra, s.wrongly_missed].map((x) => el("td", {}, String(x))));
  });
  return el("section", { className: "test" },
    el("h2", {}, data.tests.length > 1 ? (i === 0 ? "Newest blind test" : "First blind test") : "Blind test"),
    el("p", {}, `${test.companies} companies the program had never seen, with ${t.promises} promises in the answer key.`),
    el("dl", { className: "facts" },
      el("div", {}, el("dt", {}, "Found, with the right verdict"), el("dd", {}, `${t.right} of ${t.promises}`)),
      el("div", {}, el("dt", {}, "Wrongly called missed"), el("dd", {}, String(t.wrongly_missed))),
      el("div", {}, el("dt", {}, "Real misses it caught"), el("dd", {}, `${t.missed_caught} of ${t.missed_in_key}`))),
    table(["", "Promises found", "Right verdict", "Extra promises", "Wrongly called missed"], rows));
}

function accuracyPage() {
  document.title = "Accuracy: Promise checker";
  return el("div", {}, el("div", { className: "intro" }, el("h1", {}, "How often is it right?"),
    el("p", { className: "lead" }, "The program was locked before each test, then run on companies it had never seen. The scores are shown as they came out.")),
    data.tests.map(testPart),
    el("section", { className: "test" }, el("h2", {}, "What to keep in mind"),
      el("ul", { className: "plain" },
        el("li", {}, "“Wrongly called missed” matters most. Saying that a company missed a promise is the worst mistake here."),
        el("li", {}, "AI agents wrote and checked the answer key from the filings, without seeing the program. No person has checked it yet."),
        el("li", {}, `This site only shows results that also match the answer key. ${plural(data.left_out, "result")} that didn't match ${data.left_out === 1 ? "is" : "are"} left out, so the site looks better than the program is.`),
        el("li", {}, "Each score belongs to the version that was locked for that test. The program can change afterwards, and the same version can differ by a promise or two between runs."),
        el("li", {}, el("a", { href: "https://github.com/HeetHappysoul/RAG_Search#test-results" }, "Read how the tests were done"), "."))));
}

/* ---- Moving around ---- */

function show(first = false) {
  const before = now;
  now = readAddress(location.hash, data.companies);
  const page = now.page || "promises";
  document.querySelectorAll("nav a").forEach((a) => {
    const here = a.getAttribute("href") === (now.page ? `#/${now.page}` : "#/");
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  if (page !== "promises") {
    main.replaceChildren(page === "companies" ? companiesPage() : accuracyPage());
    if (first !== true) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
    return;
  }
  // The search box and menus stay as they are, so typing and focus aren't lost.
  const same = before && !before.page && main.querySelector(".workspace") && before.filters.company === now.filters.company;
  const row = document.activeElement?.closest?.(".row")?.dataset.id;
  if (!same) main.replaceChildren(workspace());
  else for (const [k, v] of Object.entries(now.filters)) {
    const field = main.querySelector(`#f-${k}`);
    if (field && field !== document.activeElement) field.value = v;
  }
  fill();
  if (row) main.querySelector(`.row[data-id="${CSS.escape(row)}"]`)?.focus({ preventScroll: true });
  if (first === true) return;
  if (!wide.matches && now.open !== before?.open) {
    if (now.open) { scrollTo(0, 0); main.querySelector("#open-title")?.focus({ preventScroll: true }); }
    else main.querySelector(`.row[data-id="${CSS.escape(before?.open ?? "")}"]`)?.focus();
  } else if (!same) {
    scrollTo(0, 0);
    if (before?.filters.company !== now.filters.company) main.focus({ preventScroll: true });
  }
  if (now.open !== before?.open) main.querySelector(".detail")?.scrollTo(0, 0);
}

addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const typing = e.target.closest("input, select, textarea");
  const box = document.querySelector("#f-q");
  if (e.key === "/" && !typing && box) { e.preventDefault(); box.focus(); box.select(); }
  const row = e.target.closest(".row");
  if (row && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    const next = row.parentElement[e.key === "ArrowDown" ? "nextElementSibling" : "previousElementSibling"]?.firstElementChild;
    if (!next) return;
    e.preventDefault();
    next.focus();
    if (wide.matches) { history.replaceState(null, "", next.getAttribute("href")); show(); }
  }
});

function themeButton() {
  const button = document.querySelector("#theme");
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const dark = () => (root.dataset.theme ? root.dataset.theme === "dark" : system.matches);
  const draw = () => {
    button.replaceChildren(icon(dark() ? "sun" : "moon"));
    button.setAttribute("aria-label", dark() ? "Switch to light colours" : "Switch to dark colours");
  };
  button.onclick = () => {
    root.dataset.theme = dark() ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch { /* It still works until the page is closed. */ }
    draw();
  };
  system.addEventListener("change", draw);
  draw();
}

async function start() {
  try {
    const response = await fetch("data.json");
    if (!response.ok) throw new Error(response.status);
    data = await response.json();
    all = stories(data.companies);
  } catch {
    const again = el("button", { type: "button", className: "button" }, "Try again");
    again.onclick = start;
    main.replaceChildren(el("div", { className: "empty", role: "alert" }, el("h1", {}, "The results didn't load"), el("p", {}, "Check your connection, then try again."), again));
    return;
  }
  addEventListener("hashchange", show);
  wide.addEventListener("change", () => show(true));
  show(true);
}

document.querySelector(".skip").onclick = (e) => { e.preventDefault(); main.focus(); };
themeButton();
start();
