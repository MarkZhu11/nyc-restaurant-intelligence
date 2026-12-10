import {
  EXAMPLES,
  escapeHtml,
  functionUrl,
  pickLanguage,
  plainExcerpt,
  renderAnswerHtml,
  rowsTable,
  sourceTitle,
  toMarkdownReport,
} from "./lib/assistant.mjs";

const endpoint = functionUrl(window.ASSISTANT_CONFIG ?? {});

const elements = {
  status: document.querySelector("#assistant-status"),
  log: document.querySelector("#log"),
  form: document.querySelector("#ask-form"),
  question: document.querySelector("#question"),
  askButton: document.querySelector("#ask-button"),
  clearButton: document.querySelector("#clear-button"),
  count: document.querySelector("#char-count"),
  message: document.querySelector("#form-message"),
  examples: document.querySelector("#examples"),
  template: document.querySelector("#turn-template"),
};

const state = { history: [], busy: false, turns: 0 };

// The assistant is for signed-in users: the page shows a sign-in card instead of the form, and
// the Edge Function answers only requests that carry a signed-in user's token.
const authReady = import("../restaurant/lib/auth.mjs").catch(() => null);

async function authHeaders() {
  const gate = await authReady;
  if (!gate || !gate.auth.configured) return {};
  return (await gate.auth.authHeaders()) ?? null;
}

async function signInLink() {
  const gate = await authReady;
  const link = document.createElement("a");
  link.textContent = "Sign in again";
  link.href = gate ? gate.auth.signInUrl() : "../../login.html";
  return link;
}

function setMessage(text, isError = false) {
  elements.message.textContent = text;
  elements.message.classList.toggle("is-error", isError);
}

function renderSource(source, prefix) {
  const item = document.createElement("li");
  item.className = `aa-source${source.cited ? "" : " is-uncited"}`;
  item.id = `${prefix}src-${source.id}`;
  const kind = source.type === "doc" ? "Document" : "Data query";
  let body = "";
  if (source.type === "doc") {
    body = `<p>${escapeHtml(plainExcerpt(source.excerpt))}</p><p><code>${escapeHtml(source.path)}</code></p>`;
  } else {
    const table = rowsTable(source.rows);
    body = `<p>${source.rowCount.toLocaleString("en-US")} row${source.rowCount === 1 ? "" : "s"} returned.</p>`;
    if (table.columns.length) {
      body +=
        `<div class="table-scroll"><table><thead><tr>${table.columns
          .map((column) => `<th scope="col">${escapeHtml(column)}</th>`)
          .join("")}</tr></thead><tbody>${table.rows
          .map((row) => `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`)
          .join("")}</tbody></table></div>`;
      const more = [];
      if (table.hiddenRows) more.push(`${table.hiddenRows} more rows`);
      if (table.hiddenColumns) more.push(`${table.hiddenColumns} more columns`);
      if (more.length) body += `<p>${more.join(" and ")} not shown.</p>`;
    }
  }
  item.innerHTML =
    `<div class="aa-source-head"><a class="cite cite-${source.type === "doc" ? "doc" : "data"}" ` +
    `href="#${prefix}src-${source.id}">${source.id}</a><span class="aa-source-kind">${kind}` +
    `${source.cited ? "" : " · not cited"}</span></div>` +
    `<p><strong>${escapeHtml(sourceTitle(source))}</strong></p>${body}`;
  return item;
}

function bindCitations(turn, details) {
  turn.addEventListener("click", (event) => {
    const link = event.target.closest("a.cite");
    if (!link) return;
    event.preventDefault();
    details.open = true;
    const target = turn.querySelector(link.getAttribute("href"));
    if (!target) return;
    const folded = target.closest("details.aa-uncited");
    if (folded) folded.open = true;
    target.scrollIntoView({ behavior: "smooth", block: "nearest" });
    target.classList.add("is-flash");
    setTimeout(() => target.classList.remove("is-flash"), 1600);
  });
}

function addTurn(question) {
  state.turns += 1;
  const prefix = `t${state.turns}-`;
  const fragment = elements.template.content.cloneNode(true);
  const turn = fragment.querySelector(".aa-turn");
  turn.querySelector(".aa-question").textContent = question;
  const answer = turn.querySelector(".aa-answer");
  answer.classList.add("is-loading");
  turn.querySelector(".aa-answer-body").textContent = "Looking up the data";
  elements.log.append(fragment);
  turn.scrollIntoView({ behavior: "smooth", block: "end" });
  return { turn, prefix };
}

function fillTurn({ turn, prefix }, question, payload) {
  const answer = turn.querySelector(".aa-answer");
  const body = turn.querySelector(".aa-answer-body");
  const actions = turn.querySelector(".aa-answer-actions");
  const details = turn.querySelector(".aa-sources");
  answer.classList.remove("is-loading");

  const sources = Array.isArray(payload.sources) ? payload.sources : [];
  body.innerHTML = renderAnswerHtml(payload.answer || "The assistant returned no answer.", sources, {
    idPrefix: prefix,
  });

  if (sources.length) {
    const cited = sources.filter((source) => source.cited).length;
    details.querySelector("summary").textContent =
      `Sources · ${cited} cited of ${sources.length} looked up`;
    const list = details.querySelector(".aa-source-list");
    for (const source of sources.filter((item) => item.cited)) list.append(renderSource(source, prefix));
    const uncited = sources.filter((item) => !item.cited);
    if (uncited.length) {
      // Looked up but not used in the answer: kept for transparency, folded away.
      const more = document.createElement("li");
      more.innerHTML = `<details class="aa-uncited"><summary>Also looked up, not cited (${uncited.length})</summary><ol class="aa-source-list"></ol></details>`;
      const nested = more.querySelector("ol");
      for (const source of uncited) nested.append(renderSource(source, prefix));
      list.append(more);
    }
    details.hidden = false;
    bindCitations(turn, details);
  }

  const askedAt = new Date().toISOString();
  const report = () =>
    toMarkdownReport({
      question,
      answer: payload.answer,
      sources,
      model: payload.model,
      askedAt,
      dataVersion: payload.dataVersion?.snapshot_id ?? null,
    });
  actions.querySelector(".aa-meta").textContent = [
    payload.dataVersion?.data_as_of_date ? `data as of ${payload.dataVersion.data_as_of_date}` : "",
    payload.model,
    payload.cached ? "cached answer" : payload.elapsedMs ? `${(payload.elapsedMs / 1000).toFixed(1)} s` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  actions.querySelector('[data-action="copy"]').addEventListener("click", async (event) => {
    try {
      await navigator.clipboard.writeText(report());
      event.currentTarget.textContent = "Copied";
    } catch {
      event.currentTarget.textContent = "Copy failed";
    }
  });
  actions.querySelector('[data-action="download"]').addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([report()], { type: "text/markdown" }));
    const link = Object.assign(document.createElement("a"), {
      href: url,
      download: `restaurant-intelligence-answer-${askedAt.slice(0, 10)}.md`,
    });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  actions.hidden = false;
}

function failTurn({ turn }, text, { signIn = null } = {}) {
  const answer = turn.querySelector(".aa-answer");
  answer.classList.remove("is-loading");
  answer.classList.add("is-error");
  const body = turn.querySelector(".aa-answer-body");
  body.textContent = text;
  const next = document.createElement("p");
  next.className = "next-step";
  if (signIn) {
    next.append(signIn, document.createTextNode(". Your question stays in the box."));
    body.after(next);
    return;
  }
  const risk = document.createElement("a");
  risk.href = "../restaurant/index.html?tool=risk";
  risk.textContent = "Inspection risk analyzer";
  const opportunity = document.createElement("a");
  opportunity.href = "../neighborhood/index.html";
  opportunity.textContent = "Neighborhood opportunity";
  next.append(
    document.createTextNode("Ask again in a minute, or shorten the question. The same data is in the "),
    risk,
    document.createTextNode(" and "),
    opportunity,
    document.createTextNode(" tools."),
  );
  body.after(next);
}

async function ask(question) {
  if (state.busy) return;
  const text = question.trim();
  if (text.length < 3) {
    setMessage("Ask a question of at least three characters.", true);
    return;
  }
  if (!endpoint) {
    setMessage("The assistant is not configured on this site.", true);
    return;
  }
  state.busy = true;
  elements.askButton.disabled = true;
  setMessage("Thinking. This usually takes 5–15 seconds.");
  const turn = addTurn(text);
  try {
    const signedIn = await authHeaders();
    if (signedIn === null) {
      failTurn(turn, "Your session ended. Sign in again to ask the assistant.", { signIn: await signInLink() });
      setMessage("");
      return;
    }
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...signedIn },
      body: JSON.stringify({
        question: text,
        history: state.history.slice(-4),
        lang: pickLanguage(window.localStorage, navigator.language),
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (response.status === 401) {
      failTurn(turn, payload.error || "Sign in to ask the assistant.", { signIn: await signInLink() });
      setMessage("");
      return;
    }
    if (!response.ok) throw new Error(payload.error || `The assistant returned ${response.status}.`);
    fillTurn(turn, text, payload);
    state.history.push({ role: "user", content: text }, { role: "assistant", content: payload.answer ?? "" });
    elements.question.value = "";
    updateCount();
    setMessage("");
  } catch (error) {
    failTurn(turn, error instanceof Error ? error.message : "The assistant could not answer.");
    setMessage("");
  } finally {
    state.busy = false;
    elements.askButton.disabled = false;
  }
}

function updateCount() {
  elements.count.textContent = `${elements.question.value.length} / 500`;
}

function renderExamples() {
  elements.examples.innerHTML = "";
  for (const example of EXAMPLES) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "aa-example";
    button.textContent = example.label;
    button.title = example.question;
    button.addEventListener("click", () => {
      elements.question.value = example.question;
      updateCount();
      ask(example.question);
    });
    item.append(button);
    elements.examples.append(item);
  }
}

async function checkStatus() {
  if (!endpoint) {
    elements.status.textContent = "Not configured";
    return;
  }
  try {
    const response = await fetch(endpoint, { method: "GET" });
    const payload = await response.json();
    if (!payload.configured) {
      elements.status.textContent = "Not switched on yet";
      setMessage("The assistant is deployed but its model key is not set yet. Until then, use the tools in the menu above.", true);
      return;
    }
    elements.status.textContent = "Online";
    elements.status.title = `Model: ${payload.model} via ${payload.provider}`;
  } catch {
    elements.status.textContent = "Offline";
    setMessage("The assistant service is not reachable right now. Try again in a minute, or use the tools in the menu above.", true);
  }
}

elements.form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(elements.question.value);
});
elements.question.addEventListener("input", updateCount);
elements.question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    ask(elements.question.value);
  }
});
elements.clearButton.addEventListener("click", () => {
  state.history = [];
  elements.log.innerHTML = "";
  setMessage("");
  elements.question.focus();
});

const initial = new URLSearchParams(window.location.search).get("q");
if (initial) {
  elements.question.value = initial.slice(0, 500);
}
updateCount();
renderExamples();
// The navigation scrolls sideways on narrow screens; keep this page's tab visible.
document.querySelector(".tool-tab.is-active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
checkStatus();
