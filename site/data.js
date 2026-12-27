// Everything about the data that doesn't touch the page, so it can be tested alone.

export const VERDICTS = ["missed", "kept", "cant_tell", "not_due"];
export const WORDS = { missed: "Missed", kept: "Kept", cant_tell: "Can't tell", not_due: "Not due yet" };

const slug = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** "Q4 FY26" comes after "H1 FY26" and just before "FY26". */
export function periodOrder(due) {
  const [, part, year] = due.match(/^(?:(\w+) )?FY(\d+)$/) ?? [];
  const month = { Q1: 3, Q2: 6, H1: 6.5, Q3: 9, "9M": 9.5, Q4: 11, H2: 11.5 }[part] ?? 12;
  return Number(year ?? 99) * 12 + month;
}

/** The same number for the same period, said on several calls, is one story. */
export function stories(companies) {
  const found = new Map();
  for (const company of companies) {
    for (const p of company.promises) {
      const id = [company.slug, slug(p.metric), slug(p.due)].join(".");
      if (!found.has(id)) found.set(id, { id, company, metric: p.metric, due: p.due, promises: [] });
      found.get(id).promises.push(p);
    }
  }
  return [...found.values()].map((s) => {
    const date = (p) => company_date(s.company, p);
    s.promises.sort((a, b) => date(a).localeCompare(date(b)));
    s.verdict = VERDICTS.find((v) => s.promises.some((p) => p.verdict === v));
    // The number next to the verdict has to be the one that the verdict is about.
    s.shown = s.promises.findLast((p) => p.verdict === s.verdict);
    s.known = s.promises.find((p) => p.verdict === s.verdict && p.result) ?? s.promises.find((p) => p.result);
    return s;
  });
}

const company_date = (company, p) => company.documents[p.promise.document].date;

export const EMPTY = { q: "", verdict: "", company: "", metric: "", due: "", sort: "" };

export function matches(story, f, skip = "") {
  const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
  const text = [
    story.company.name, story.company.sector, story.metric, story.due, WORDS[story.verdict],
    ...story.promises.flatMap((p) => [p.promise.quote, p.promise.speaker, p.basis]),
  ].join(" ").toLowerCase();
  return words.every((w) => text.includes(w))
    && (skip === "verdict" || !f.verdict || story.promises.some((p) => p.verdict === f.verdict))
    && (!f.company || story.company.slug === f.company)
    && (!f.metric || story.metric === f.metric)
    && (!f.due || story.due === f.due);
}

const byName = (a, b) => a.company.name.localeCompare(b.company.name) || a.metric.localeCompare(b.metric);
const SORTS = {
  "": (a, b) => VERDICTS.indexOf(a.verdict) - VERDICTS.indexOf(b.verdict) || byName(a, b),
  company: (a, b) => byName(a, b) || periodOrder(a.due) - periodOrder(b.due),
  period: (a, b) => periodOrder(a.due) - periodOrder(b.due) || byName(a, b),
};

export const pick = (all, f) => all.filter((s) => matches(s, f)).sort(SORTS[f.sort] ?? SORTS[""]);

/** Reads "#/?verdict=missed&open=x". Links from the first version of the page still work. */
export function readAddress(hash, companies = []) {
  const old = hash.slice(1);
  if (old === "tested") return { page: "accuracy", filters: { ...EMPTY }, open: "" };
  if (companies.some((c) => c.slug === old)) return { page: "", filters: { ...EMPTY, company: old }, open: "" };
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const given = new URLSearchParams(query);
  const filters = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, given.get(k) ?? ""]));
  if (!VERDICTS.includes(filters.verdict)) filters.verdict = "";
  return { page: ["companies", "accuracy"].includes(path) ? path : "", filters, open: given.get("open") ?? "" };
}

export function address(filters, open = "") {
  const kept = Object.entries({ ...filters, open }).filter(([, v]) => v);
  return kept.length ? `#/?${new URLSearchParams(kept)}` : "#/";
}

/** A cell that starts with = + - or @ would run as a formula in a spreadsheet. */
export function cell(value) {
  let text = String(value ?? "");
  if (/^[=+@\t\r]/.test(text) || /^-(?!\d)/.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

export function csv(list) {
  const head = ["Company", "Measure", "Period", "Promised", "Basis", "Reported", "Verdict", "Reason", "Said on", "Speaker",
    "Promise quote", "Promise source", "Result quote", "Result source"];
  const where = (company, part) => (part ? `${company.documents[part.document].url}#page=${part.page}` : "");
  const rows = list.flatMap((s) => s.promises.map((p) => [
    s.company.name, s.metric, s.due, p.promised, p.basis, p.reported, WORDS[p.verdict], p.reason,
    company_date(s.company, p), p.promise.speaker, p.promise.quote, where(s.company, p.promise),
    p.result?.quote, where(s.company, p.result),
  ]));
  return `\ufeff${[head, ...rows].map((r) => r.map(cell).join(",")).join("\r\n")}\r\n`;
}

/** Where each promise and the result sit on one shared line, from 0 to 100. */
export function scale(story) {
  const numbers = story.promises.flatMap((p) => [p.low, p.high]).concat(story.known?.value).filter((n) => typeof n === "number");
  if (!numbers.length) return null;
  let [from, to] = [Math.min(...numbers), Math.max(...numbers)];
  const room = (to - from) * 0.18 || Math.abs(to) * 0.15 || 1;
  [from, to] = [from - room, to + room];
  const at = (n) => ((n - from) / (to - from)) * 100;
  return {
    zero: from < 0 && to > 0 ? at(0) : null,
    value: typeof story.known?.value === "number" ? at(story.known.value) : null,
    rows: story.promises.map((p) => ({
      from: p.low === null ? 0 : at(p.low),
      to: p.high === null ? 100 : at(p.high),
      openLeft: p.low === null,
      openRight: p.high === null,
    })),
  };
}
