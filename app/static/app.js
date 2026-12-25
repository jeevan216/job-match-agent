"use strict";

// All text goes on the page through textContent, never innerHTML,
// because postings and model replies cannot be trusted.

const LIMIT = 20000;
const VERDICTS = {
  apply: ["Apply", "good"],
  skip: ["Skip", "bad"],
  check_first: ["Check first", "warning"],
};
const RESULTS = { met: ["Met", "good"], partial: ["Partial", "warning"], missing: ["Missing", "bad"] };
const NOTE_STATES = { approved: ["Approved", "good"], rejected: ["Rejected", "bad"] };
const TOOLS = {
  search_profile: "Searched your profile",
  get_project: "Opened a project",
  find_past_applications: "Looked for an earlier application",
  ask_person: "Asked you a question",
  save_assessment: "Saved the assessment",
  save_cover_note: "Saved a cover note",
};

const $ = (id) => document.getElementById(id);
const form = $("job-form");
const result = $("result");
let checking = false;
let shownId = null;

// --- Helpers ---

function el(tag, options = {}, ...children) {
  const { text, className, ...rest } = options;
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  Object.assign(node, rest);
  node.append(...children.filter(Boolean));
  return node;
}

function word([text, colour]) {
  return el("span", { text, className: `word ${colour}` });
}

function button(text, onclick, className = "") {
  return el("button", { type: "button", text, onclick, className });
}

function section(title, ...children) {
  return el("section", {}, el("h2", { text: title }), ...children);
}

function list(items, className = "") {
  return el("ul", { className }, ...items.map((text) => el("li", { text })));
}

async function api(method, path, body) {
  let reply;
  try {
    reply = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Could not reach the app. Check that it is still running, then try again.");
  }
  const data = await reply.json().catch(() => null);
  if (reply.ok) return data;
  if (typeof data?.detail === "string") throw new Error(data.detail);
  if (reply.status === 422) throw new Error("Something is empty or too long. Check the text and try again.");
  throw new Error("Something went wrong in the app. Try again.");
}

// --- Job list ---

const UNFINISHED = { failed: "Failed", needs_person: "Not finished", running: "Checking" };

function listStatus(job) {
  if (UNFINISHED[job.status]) return UNFINISHED[job.status];
  const verdict = `${VERDICTS[job.verdict]?.[0] ?? "No verdict"}${job.score === null ? "" : `, ${job.score}`}`;
  return job.status === "applied" ? `${verdict}. Applied` : verdict;
}

async function refreshList() {
  const jobs = await api("GET", "/jobs");
  $("job-list").replaceChildren(...jobs.map((job) => {
    const link = el("a", { href: `#job-${job.id}` },
      el("span", { text: job.role, className: "job-role" }),
      el("span", { text: job.company, className: "small quiet" }),
      el("span", { text: listStatus(job), className: "small quiet" }));
    if (job.id === shownId) link.setAttribute("aria-current", "page");
    return el("li", {}, link);
  }));
  $("job-list-empty").hidden = jobs.length > 0;
}

function toggleList(open) {
  $("jobs").classList.toggle("open", open);
  $("jobs-toggle").setAttribute("aria-expanded", String(open));
}

// --- Result view ---

function headline(job) {
  const score = job.score === null ? "" : `Score ${job.score} of 100`;
  let verdict = VERDICTS[job.verdict] ?? ["No verdict", ""];
  let side = score;
  if (job.status === "failed") {
    [verdict, side] = [["Check failed", "bad"], ""];
  } else if (job.status === "needs_person") {
    side = job.verdict ? `So far: ${verdict[0]}. ${score}` : "";
    verdict = ["Not finished", "warning"];
  } else if (job.status === "running") {
    [verdict, side] = [["Checking this job", ""], ""];
  }
  return el("div", { className: "headline" },
    el("p", { text: verdict[0], className: `verdict ${verdict[1]}` }),
    side && el("p", { text: side, className: "small quiet" }));
}

function scamWarning(job) {
  if (!job.scam_signs.length) return null;
  return section("Scam warning",
    el("p", { className: "warning", text: "Check this company yourself before you reply. The posting says:" }),
    list(job.scam_signs.map((s) => `“${s}”`)));
}

function blockers(job) {
  if (!job.blockers.length) return null;
  return section("What rules you out",
    el("p", { className: "quiet", text: "The posting says:" }),
    list(job.blockers.map((s) => `“${s}”`)));
}

function reason(job) {
  const actions = el("div", { className: "buttons" });
  const status = el("p", { role: "status" });
  if (job.status === "failed" || job.status === "needs_person") {
    if (!job.cover_note || job.cover_note.status === "waiting") {
      actions.append(button("Try again", (event) => retry(job, event.target, status),
        job.status === "failed" ? "main-button" : ""));
    }
  }
  const intro = job.status === "needs_person"
    ? el("p", { text: "The agent stopped before finishing. What it found so far is below." }) : null;
  return section({ failed: "What went wrong", needs_person: "What happened" }[job.status] ?? "Why",
    intro,
    el("p", { text: job.message || "The agent gave no reason.", className: "kept-lines" }),
    actions.childElementCount ? actions : null, status);
}

function requirements(job) {
  if (!job.requirements.length) return null;
  const head = ["Requirement", "Must or nice", "Result", "Proof"];
  const rows = job.requirements.map((r) => [
    el("td", { text: r.name }),
    el("td", { text: r.importance === "must" ? "Must" : "Nice" }),
    el("td", {}, word(RESULTS[r.status])),
    el("td", { text: r.fact_name ?? r.fact_id ?? "No proof", className: r.fact_id ? "" : "quiet" }),
  ]);
  const table = el("table", {},
    el("thead", {}, el("tr", {}, ...head.map((text) => el("th", { text, scope: "col" })))),
    el("tbody", {}, ...rows.map((cells) => el("tr", {}, ...cells))));
  // The phone layout changes "display", which can hide the table from screen readers.
  const roles = { table: "table", thead: "rowgroup", tbody: "rowgroup", tr: "row", th: "columnheader", td: "cell" };
  for (const node of [table, ...table.querySelectorAll("*")]) {
    const role = roles[node.localName];
    if (role) node.setAttribute("role", role);
  }
  return section("Requirements", table);
}

function questions(job) {
  if (!job.questions.length) return null;
  return section("Questions to find out", list(job.questions.map((q) => q.question)));
}

function coverNote(job) {
  const note = job.cover_note;
  if (!note) return null;
  const status = el("p", { role: "status" });
  const copy = (text) => async () => {
    try {
      await navigator.clipboard.writeText(text());
      status.textContent = "Copied.";
    } catch {
      status.textContent = "Could not copy. Select the text and copy it yourself.";
    }
  };
  if (note.status !== "waiting") {
    const approved = note.status === "approved";
    return section("Cover note", el("p", {}, word(NOTE_STATES[note.status])),
      el("p", { text: note.text, className: approved ? "decided" : "decided quiet" }),
      approved && el("div", { className: "buttons" }, button("Copy", copy(() => note.text))),
      status);
  }
  return waitingNote(job, note, status, copy);
}

function waitingNote(job, note, status, copy) {
  const box = el("textarea", { id: "note", value: note.text, className: "note-box", rows: 10 });
  const url = `/cover-notes/${note.id}`;
  let saved = note.text;
  const save = async () => {
    if (box.value === saved) return;
    saved = (await api("PUT", url, { text: box.value })).text;
    box.value = saved;
  };
  // Turns the buttons off while a request runs, and shows what happened.
  const run = (work) => async () => {
    const buttons = actions.querySelectorAll("button");
    buttons.forEach((b) => { b.disabled = true; });
    try {
      await work();
    } catch (error) {
      status.textContent = error.message;
    }
    buttons.forEach((b) => { b.disabled = false; });
  };
  const decide = (decision) => run(async () => {
    if (decision === "approve") await save();
    await api("POST", `${url}/${decision}`);
    await openJob(job.id);
  });
  const actions = el("div", { className: "buttons" },
    button("Approve", decide("approve"), job.status === "needs_person" ? "" : "main-button"),
    button("Save", run(async () => { await save(); status.textContent = "Saved."; })),
    button("Copy", copy(() => box.value)),
    button("Reject", decide("reject")));
  return el("section", {}, el("label", { htmlFor: "note", text: "Cover note" }),
    el("p", { className: "small quiet", text: "Waiting for you. Check every claim before you approve it." }),
    box, actions, status);
}

function agentLog(job) {
  if (!job.agent_log.length) return null;
  const show = (value) => (typeof value === "string" ? value : JSON.stringify(value));
  return el("section", {}, el("details", {},
    el("summary", { text: "How the agent decided" }),
    el("ol", {}, ...job.agent_log.map((entry) => el("li", {},
      el("p", { text: `Step ${entry.step}. ${TOOLS[entry.tool_name] ?? entry.tool_name}` }),
      el("p", { className: "small quiet", text: `Sent: ${show(entry.arguments)}` }),
      el("p", { className: "small quiet", text: `Got back: ${show(entry.result)}` }))))));
}

function posting(job) {
  if (job.status !== "failed" && job.status !== "needs_person") return null;
  return el("section", {}, el("details", {},
    el("summary", { text: "The posting you pasted" }),
    el("div", { className: "small kept-lines", text: job.posting_text })));
}

function applied(job) {
  if (job.status === "failed" || job.status === "running") return null;
  if (job.status === "applied") return el("section", {}, el("p", { text: "You marked this job as applied." }));
  const status = el("p", { role: "status" });
  return el("section", {},
    el("p", { className: "quiet", text: "Press this after you apply yourself. Nothing is sent." }),
    el("div", { className: "buttons" }, button("I applied", async () => {
      try {
        await api("POST", `/jobs/${job.id}/applied`);
        await openJob(job.id);
      } catch (error) {
        status.textContent = error.message;
      }
    })), status);
}

function showJob(job) {
  const title = el("h1", { text: job.role, tabIndex: -1 });
  result.replaceChildren(...[
    el("header", {}, title, el("p", { text: job.company, className: "quiet" })),
    headline(job),
    scamWarning(job),
    blockers(job),
    job.status === "running" ? null : reason(job),
    requirements(job),
    questions(job),
    job.status === "failed" ? null : coverNote(job),
    agentLog(job),
    posting(job),
    applied(job),
  ].filter(Boolean));
  document.title = `${job.role} at ${job.company}`;
  title.focus();
}

async function retry(job, pressed, status) {
  pressed.disabled = true;
  status.textContent = "Checking this job. This can take a minute or two.";
  try {
    await api("POST", `/jobs/${job.id}/retry`);
  } catch (error) {
    status.textContent = error.message;
    pressed.disabled = false;
    return;
  }
  if (shownId === job.id) await openJob(job.id);
  else await refreshList();
}

// --- New job view ---

function countPosting() {
  const length = [...$("posting").value.trim()].length;
  const tooLong = length > LIMIT;
  const count = `${length.toLocaleString("en-IN")} of ${LIMIT.toLocaleString("en-IN")} characters`;
  $("posting-count").textContent = tooLong ? `Too long: ${count}. Remove some text.` : count;
  $("posting-count").className = `small ${tooLong ? "bad" : "quiet"}`;
  $("posting").setCustomValidity(tooLong ? "This posting is too long." : "");
}

async function checkJob(event) {
  event.preventDefault();
  if (checking) return;
  const submit = form.querySelector("button");
  checking = submit.disabled = true;
  submit.textContent = "Checking this job";
  $("form-message").className = "";
  $("form-message").textContent = "The agent is reading the posting. This can take a minute or two.";
  try {
    const job = await api("POST", "/jobs", {
      company: $("company").value, role: $("role").value, posting_text: $("posting").value,
    });
    form.reset();
    countPosting();
    $("form-message").textContent = "";
    if (shownId === null) location.hash = `job-${job.id}`;
    else await refreshList();
  } catch (error) {
    $("form-message").className = "bad";
    $("form-message").textContent = error.message;
  } finally {
    checking = submit.disabled = false;
    submit.textContent = "Check this job";
  }
}

// --- Moving between views. The address decides what is shown. ---

async function openJob(id) {
  const job = await api("GET", `/jobs/${id}`);
  if (shownId !== id) return; // another job was opened while this one loaded
  form.hidden = true;
  result.hidden = false;
  showJob(job);
  await refreshList();
}

async function route() {
  const id = Number(location.hash.match(/^#job-(\d+)$/)?.[1]) || null;
  shownId = id;
  toggleList(false);
  try {
    if (id) {
      await openJob(id);
      return;
    }
    result.hidden = true;
    form.hidden = false;
    document.title = "New job";
    form.querySelector("h1").focus();
    await refreshList();
  } catch (error) {
    form.hidden = true;
    result.hidden = false;
    result.replaceChildren(el("p", { text: error.message }),
      el("div", { className: "buttons" }, button("Try again", route)));
  }
}

$("new-job").onclick = () => {
  if (location.hash) location.hash = "";
  else route();
};
$("jobs-toggle").onclick = () => toggleList(!$("jobs").classList.contains("open"));
$("job-list").onclick = (event) => { if (event.target.closest("a")) toggleList(false); };
$("posting").oninput = countPosting;
form.onsubmit = checkJob;
window.onhashchange = route;
countPosting();
route();
