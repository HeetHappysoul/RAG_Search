const $ = (id) => document.getElementById(id);
const phone = matchMedia("(max-width: 960px)");

const SAMPLE_NAME = "Made-up hospital company, quarterly call.pdf";
const SAMPLE_QUESTIONS = [
  "What interest rate is the company paying on its loans these days?",
  "Why were fewer organ transplants done than a year earlier?",
  "What does the chief executive see as the biggest risk?",
];

let documents = [];
let answersOn = false;
let current = null; // The open document.
let shown = null; // The question on screen, with its passages and answer.
let place = { page: 1, passage: null };
const asked = new Map(); // Document id -> questions asked since the page was opened.

async function call(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("RAG_Search isn't running. Start it again, then retry.");
  }
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : null;
    throw new Error(detail || "Something went wrong. Try again.");
  }
  return body;
}

const post = (path, data) =>
  call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function linkButton(text, onClick) {
  const button = make("button", "link", text);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

function notify(message) {
  $("notice").textContent = message || "";
  $("notice").hidden = !message;
}

function working(message) {
  $("busy").textContent = message || "";
  $("busy").hidden = !message;
  for (const id of ["add", "remove", "choose", "sample", "documents"]) $(id).disabled = !!message;
}

// ---- Documents ----

function drawLibrary() {
  $("documents").replaceChildren(
    ...documents.map((d) => {
      const option = make("option", "", d.name);
      option.value = d.id;
      return option;
    }),
  );
  $("library").hidden = $("desk").hidden = !documents.length;
  $("start").hidden = !!documents.length;
  const privacy = answersOn
    ? "Your PDF stays on this computer. Each question and the five passages found for it go to Gemini, which writes the answer. On its free tier Google may use them, so don't add private documents."
    : "Your PDF and your questions stay on this computer.";
  for (const node of document.querySelectorAll(".privacy")) node.textContent = privacy;
}

function open(id) {
  current = documents.find((d) => d.id === id) || documents[0] || null;
  drawLibrary();
  shown = null;
  if (!current) return;
  drawUnseen();
  $("documents").value = current.id;
  $("question").value = "";
  closeViewer();
  drawResult();
  showPage(1, null);
  if (!phone.matches) $("question").focus();
}

async function addDocument(send) {
  notify("");
  working("Reading the PDF. The first one takes longer while the search models load.");
  try {
    const added = await send();
    documents = (await call("api/status")).documents;
    open(added.id);
  } catch (error) {
    notify(error.message);
  } finally {
    working("");
  }
}

function addFile(file) {
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) return notify("That file is over 20 MB. Try a smaller PDF.");
  if (!/\.pdf$/i.test(file.name)) return notify("Only PDF files work here.");
  addDocument(() =>
    call(`api/documents?name=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/pdf" },
      body: file,
    }),
  );
}

async function removeDocument() {
  if (!confirm(`Remove "${current.name}" from RAG_Search? Your original file isn't touched.`)) return;
  notify("");
  try {
    await call(`api/documents/${current.id}`, { method: "DELETE" });
    asked.delete(current.id);
    documents = documents.filter((d) => d.id !== current.id);
    open();
  } catch (error) {
    notify(error.message);
  }
}

// The app reads the stored text, but a person sees the page. Say where the two part ways.
function drawUnseen() {
  const { unseen, checked, sizes } = current;
  let message = "";
  if (!unseen) {
    message = "This PDF was added before the app checked for text that can't be seen. Add it again to check it.";
  } else if (unseen.length) {
    const [first] = unseen;
    const where = unseen.length === 1 ? `Page ${first.page} stores` : `${unseen.length} pages store`;
    message = `${where} text that you can't see on the page. It may be covered, or a picture may show the same words. Page ${first.page} stores: “${first.text.slice(0, 80)}”. Compare the answer with the page.`;
  }
  if (unseen && checked < sizes.length) message += ` Only the first ${checked} pages were checked for this.`;
  $("unseen").textContent = message.trim();
  $("unseen").hidden = !message;
}

const hasUnseen = (places) => places.some((p) => current.unseen?.some((u) => u.page === p.page));

// ---- Questions ----

async function ask(text) {
  const query = text.trim();
  if (!query) return $("question").focus();
  notify("");
  $("question").value = query;

  const history = asked.get(current.id) || [];
  const item = { query, document: current.id, passages: null, answer: null, state: "searching" };
  asked.set(current.id, [item, ...history.filter((h) => h.query !== query)]);
  shown = item;
  drawResult();

  try {
    const { passages } = await post("api/search", { query, document: item.document });
    item.passages = passages;
    item.state = answersOn ? "writing" : "off";
  } catch (error) {
    item.state = "failed";
    item.problem = error.message;
  }
  if (shown === item) {
    drawResult();
    if (item.passages?.length) showPassage(0, !phone.matches);
  }
  if (item.state === "writing") await writeAnswer(item);
}

async function writeAnswer(item) {
  item.state = "writing";
  if (shown === item) drawAnswer();
  try {
    const { answer, found } = await post("api/ask", { query: item.query, document: item.document });
    item.answer = answer;
    item.state = found ? "answered" : "absent";
  } catch (error) {
    item.state = "unwritten";
    item.problem = error.message;
  }
  if (shown === item) drawAnswer();
}

function drawAnswer() {
  const box = $("answer");
  const say = {
    searching: ["aside", "Searching the document…"],
    writing: ["aside", "Writing the answer from the passages below…"],
    answered: ["", shown.answer],
    absent: ["aside", "The document doesn't seem to answer this. These are the closest passages."],
    off: ["aside", "Written answers are off because no Gemini key is set. These are the closest passages."],
    failed: ["problem", shown.problem],
    unwritten: ["problem", shown.problem],
  }[shown.state];
  box.className = `answer ${say[0]}`;
  box.textContent = say[1];
  if (shown.state === "failed") {
    box.append(linkButton("Search again", () => ask(shown.query)));
  } else if (shown.state === "unwritten") {
    const item = shown;
    box.append(linkButton("Try again", () => writeAnswer(item)));
  }
}

function pageLabel(places) {
  const pages = places.map((p) => p.page);
  return pages.length > 1 ? `Pages ${pages[0]} and ${pages.at(-1)}` : `Page ${pages[0]}`;
}

function drawResult() {
  $("result").hidden = !shown;
  drawHelp();
  drawEarlier();
  if (!shown) return;
  drawAnswer();
  const passages = shown.passages || [];
  $("passages-title").hidden = !passages.length;
  $("passages").replaceChildren(
    ...passages.map((passage, index) => {
      const button = make("button", "passage");
      button.type = "button";
      button.append(
        make(
          "span",
          "place",
          pageLabel(passage.places) + (hasUnseen(passage.places) ? ", which has text you can't see" : ""),
        ),
        make("span", "text", `… ${passage.text} …`),
      );
      button.addEventListener("click", () => showPassage(index, true));
      const row = make("li");
      row.append(button);
      return row;
    }),
  );
}

function drawHelp() {
  const help = $("help");
  help.hidden = !!shown;
  if (current?.name === SAMPLE_NAME) {
    const list = make("ul");
    for (const question of SAMPLE_QUESTIONS) {
      const row = make("li");
      row.append(linkButton(question, () => ask(question)));
      list.append(row);
    }
    help.replaceChildren(make("p", "", "Some things to ask the sample:"), list);
  } else {
    help.replaceChildren(
      make("p", "", "Ask it the way you'd ask a person. Your words don't have to match the document's."),
    );
  }
}

function drawEarlier() {
  const earlier = (asked.get(current?.id) || []).filter((item) => item !== shown);
  $("earlier").hidden = !earlier.length;
  $("earlier-list").replaceChildren(
    ...earlier.map((item) => {
      const row = make("li");
      row.append(
        linkButton(item.query, () => {
          if (!item.passages) return ask(item.query);
          shown = item;
          $("question").value = item.query;
          drawResult();
          showPassage(0, !phone.matches);
          $("question").scrollIntoView({ block: "nearest" });
        }),
      );
      return row;
    }),
  );
}

// ---- The page on the right ----

function showPassage(index, openViewer) {
  const passage = shown.passages[index];
  [...$("passages").querySelectorAll(".passage")].forEach((button, i) =>
    button.setAttribute("aria-current", String(i === index)),
  );
  // If a passage crosses a page break, open the page that holds most of it.
  const main = passage.places.reduce((a, b) => (b.marks.length > a.marks.length ? b : a));
  if (openViewer && phone.matches) {
    $("viewer").classList.add("open");
    $("back").focus();
  }
  showPage(main.page, passage);
}

function showPage(number, passage) {
  place = { page: number, passage };
  const [width, height] = current.sizes[number - 1];
  $("sheet").style.aspectRatio = `${width} / ${height}`;
  $("page").src = `api/documents/${current.id}/pages/${number}.png`;
  $("page").alt = `Page ${number} of ${current.name}`;
  $("where").textContent = `Page ${number} of ${current.sizes.length}`;
  $("previous").disabled = number === 1;
  $("next").disabled = number === current.sizes.length;

  for (const old of $("sheet").querySelectorAll(".mark")) old.remove();
  const here = passage?.places.find((p) => p.page === number);
  const marks = (here?.marks || []).map(([left, top, w, h]) => {
    const mark = make("div", "mark");
    Object.assign(mark.style, {
      left: `${left * 100}%`, top: `${top * 100}%`, width: `${w * 100}%`, height: `${h * 100}%`,
    });
    return mark;
  });
  $("sheet").append(...marks);
  const scroller = $("scroller");
  scroller.scrollTop = marks.length
    ? $("sheet").offsetTop - scroller.offsetTop + marks[0].offsetTop - scroller.clientHeight / 4
    : 0;
  // On a phone the page is wider than the screen, so skip its left margin.
  scroller.scrollLeft = marks.length ? Math.min(...marks.map((m) => m.offsetLeft)) - 8 : 0;
}

function closeViewer() {
  if (!$("viewer").classList.contains("open")) return;
  $("viewer").classList.remove("open");
  $("passages").querySelector('[aria-current="true"]')?.focus();
}

// ---- Wiring ----

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (shown?.state !== "searching") ask($("question").value);
});
$("documents").addEventListener("change", (event) => open(event.target.value));
$("choose").addEventListener("click", () => $("file").click());
$("add").addEventListener("click", () => $("file").click());
$("remove").addEventListener("click", removeDocument);
$("sample").addEventListener("click", () => addDocument(() => call("api/sample", { method: "POST" })));
$("file").addEventListener("change", (event) => {
  addFile(event.target.files[0]);
  event.target.value = "";
});
$("previous").addEventListener("click", () => showPage(place.page - 1, place.passage));
$("next").addEventListener("click", () => showPage(place.page + 1, place.passage));
$("back").addEventListener("click", closeViewer);
addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeViewer();
});
addEventListener("dragover", (event) => {
  event.preventDefault();
  document.body.classList.add("dragging");
});
addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) document.body.classList.remove("dragging");
});
addEventListener("drop", (event) => {
  event.preventDefault();
  document.body.classList.remove("dragging");
  if ($("busy").hidden) addFile(event.dataTransfer.files[0]);
});

try {
  const status = await call("api/status");
  documents = status.documents;
  answersOn = status.answers;
  open();
} catch (error) {
  notify(error.message);
}
