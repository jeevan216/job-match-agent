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
let editing = null; // the fact being edited, or null when adding one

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
  const isFile = body instanceof File;
  const type = isFile ? "application/octet-stream" : "application/json";
  let reply;
  try {
    reply = await fetch(path, {
      method,
      headers: body ? { "Content-Type": type } : {},
      body: isFile ? body : body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach the app. Check that it is still running, then try again.");
  }
  const data = await reply.json().catch(() => null);
  if (reply.ok) return data;
  if (typeof data?.detail === "string") throw new Error(data.detail);
  const problem = data?.detail?.[0];
  if (problem?.type === "value_error") throw new Error(`${problem.msg.replace("Value error, ", "")}.`);
  if (reply.status === 422) throw new Error("Something is empty or too long. Check the text and try again.");
  throw new Error("Something went wrong in the app. Try again.");
}

// A coloured square with a company's initials. The same name always gets the same colour.
function initials(company) {
  const letters = company.split(/[^\p{L}\p{N}]+/u).filter(Boolean).map((part) => [...part][0]);
  const total = [...company].reduce((sum, letter) => sum + letter.codePointAt(0), 0);
  const square = el("span", {
    className: `initials tone-${total % 4}`, text: letters.slice(0, 2).join("").toUpperCase() });
  square.setAttribute("aria-hidden", "true"); // the full name is always beside it
  return square;
}

// --- Job list ---

const LIST_STATES = {
  failed: ["Failed", "bad"],
  needs_person: ["Not finished", "warning"],
  running: ["Checking", "quiet"],
  applied: ["Applied", "quiet"],
};

function listState(job) {
  return LIST_STATES[job.status] ?? VERDICTS[job.verdict] ?? ["No verdict", "quiet"];
}

async function refreshList() {
  const jobs = await api("GET", "/jobs");
  $("job-list").replaceChildren(...jobs.map((job) => {
    const [state, colour] = listState(job);
    const finished = job.status === "finished" || job.status === "applied";
    const link = el("a", { href: `#job-${job.id}` },
      initials(job.company),
      el("span", { text: job.role, className: "job-role clip" }),
      finished && el("span", { text: job.score, className: "job-score" }),
      el("span", { text: job.company, className: "small quiet clip" }),
      el("span", { text: state, className: `job-verdict ${colour}` }));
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

const PASS_MARK = 60; // the same number as in app/scoring.py and styles.css

function outcomeNote(job) {
  if (job.scam_signs.length) return "The posting has a warning sign.";
  if (job.blockers.length) return "Something in the posting rules you out.";
  const musts = job.requirements.filter((r) => r.importance === "must");
  if (!musts.length) return "";
  return `You fully meet ${musts.filter((r) => r.status === "met").length} of ${musts.length} must-haves.`;
}

function scoreBar(score) {
  const fill = el("span");
  fill.style.width = `${score}%`;
  const bar = el("div", { className: "bar" }, fill);
  bar.setAttribute("aria-hidden", "true"); // the words around it say the same
  return el("div", { className: "score" },
    el("p", {}, el("strong", { text: score }), " of 100"), bar,
    el("p", { className: "small", text: `${PASS_MARK} or more is needed to apply` }));
}

function headline(job) {
  let [verdict, colour] = VERDICTS[job.verdict] ?? ["No verdict", ""];
  let note = outcomeNote(job);
  let score = job.score;
  if (job.status === "failed") {
    [verdict, colour, note, score] = ["Check failed", "bad", "", null];
  } else if (job.status === "needs_person") {
    note = job.verdict ? `So far: ${verdict}. The agent did not finish.` : "The agent did not finish.";
    [verdict, colour] = ["Not finished", "warning"];
  } else if (job.status === "running") {
    [verdict, colour, note, score] = ["Checking", "", "This can take a minute or two.", null];
  }
  return el("div", { className: `outcome ${score === null ? "alone" : ""}` },
    el("div", {}, el("p", { text: `${verdict}.`, className: `verdict ${colour} ${verdict.length > 6 ? "long" : ""}` }),
      note && el("p", { text: note, className: "note" })),
    score !== null && scoreBar(score));
}

function scamWarning(job) {
  if (!job.scam_signs.length) return null;
  return section("Scam warning",
    el("p", { text: "Check this company yourself before you reply. The posting says:" }),
    list(job.scam_signs.map((s) => `“${s}”`), "quotes warning"));
}

function blockers(job) {
  if (!job.blockers.length) return null;
  return section("What rules you out",
    el("p", { text: "The posting says:" }),
    list(job.blockers.map((s) => `“${s}”`), "quotes bad"));
}

function reason(job) {
  const actions = el("div", { className: "buttons" });
  const status = el("p", { role: "status" });
  if (job.status === "failed" || job.status === "needs_person") {
    if (canCheckAgain(job)) {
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

function canCheckAgain(job) {
  return ["finished", "failed", "needs_person"].includes(job.status)
    && (!job.cover_note || job.cover_note.status === "waiting");
}

function questions(job) {
  if (!job.questions.length) return null;
  if (!canCheckAgain(job)) {
    return section("Questions to find out",
      list(job.questions.map((q) => (q.answer ? `${q.question} ${q.answer}` : q.question))));
  }
  const status = el("p", { role: "status" });
  const boxes = job.questions.map((q) => [q, el("input", {
    id: `question-${q.id}`, value: q.answer ?? "", maxLength: 1000, autocomplete: "off" })]);
  const save = button("Save answers and check again", async () => {
    const answered = boxes.filter(([, box]) => box.value.trim());
    if (!answered.length) {
      status.textContent = "Write at least one answer first.";
      return;
    }
    save.disabled = true;
    try {
      for (const [q, box] of answered) await api("PUT", `/questions/${q.id}`, { answer: box.value });
      await retry(job, save, status);
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    }
  });
  return section("Questions to find out",
    el("p", { className: "quiet", text: "The posting does not say. Answer what you can." }),
    ...boxes.map(([q, box]) => el("div", { className: "field" },
      el("label", { htmlFor: box.id, text: q.question }), box)),
    el("div", { className: "buttons" }, save), status);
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
  return el("section", { className: "peach" }, el("label", { htmlFor: "note", text: "Cover note", className: "tab" }),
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
  if (job.status === "applied") return el("section", { className: "bare" }, el("p", { text: "You marked this job as applied." }));
  const status = el("p", { role: "status" });
  return el("section", { className: "bare" },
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

function checkAgain(job) {
  if (job.status !== "finished" || !canCheckAgain(job)) return null;
  const status = el("p", { role: "status" });
  return el("section", { className: "bare" },
    el("p", { className: "quiet", text: "Changed your profile? A new check replaces this result and its cover note." }),
    el("div", { className: "buttons" },
      button("Check again", (event) => retry(job, event.target, status))), status);
}

function showJob(job) {
  const title = el("h1", { text: job.role, tabIndex: -1 });
  result.replaceChildren(...[
    el("section", { className: "lead" },
      el("div", { className: "company" }, initials(job.company), el("p", { text: job.company })),
      title, headline(job)),
    scamWarning(job),
    blockers(job),
    job.status === "running" ? null : reason(job),
    requirements(job),
    questions(job),
    job.status === "failed" ? null : coverNote(job),
    agentLog(job),
    posting(job),
    applied(job),
    checkAgain(job),
  ].filter(Boolean));
  document.title = `${job.role} at ${job.company}`;
  title.focus({ preventScroll: true });
}

async function retry(job, pressed, status) {
  pressed.disabled = true;
  status.className = "working";
  status.textContent = "Checking this job. This can take a minute or two.";
  try {
    await api("POST", `/jobs/${job.id}/retry`);
  } catch (error) {
    status.className = "bad";
    status.textContent = error.message;
    pressed.disabled = false;
    return;
  }
  if (shownId === job.id) {
    await openJob(job.id);
    window.scrollTo(0, 0);
  }
  else await refreshList();
}

// --- Profile view ---

const TYPES = { project: "Project", skill: "Skill", education: "Education", certificate: "Certificate" };

function describeFact(fact) {
  return [el("p", { className: "small quiet", text: TYPES[fact.type] }),
    fact.skills.length ? list(fact.skills, "tags") : ""];
}

function factView(fact) {
  const status = el("p", { role: "status" });
  const remove = async () => {
    if (!window.confirm(`Delete "${fact.name}" from your profile?`)) return;
    try {
      await api("DELETE", `/profile/${encodeURIComponent(fact.fact_id)}`);
      if (editing?.fact_id === fact.fact_id) editFact(null);
      await showFacts();
    } catch (error) {
      status.textContent = error.message;
    }
  };
  return el("section", {}, el("h2", { text: fact.name }),
    ...describeFact(fact),
    fact.details && el("p", { className: "kept-lines", text: fact.details }),
    fact.link && el("p", { className: "small quiet", text: fact.link }),
    el("div", { className: "buttons" },
      button("Edit", () => { editFact(fact); $("fact-name").focus(); }), button("Delete", remove)),
    status);
}

async function showFacts() {
  $("facts").replaceChildren(...(await api("GET", "/profile")).map(factView));
}

// The resume step starts open only while the profile is empty.
async function showProfile() {
  await showFacts();
  $("import-details").open = !$("facts").childElementCount || $("drafts").childElementCount > 0;
}

function editFact(fact) {
  editing = fact;
  $("fact-type").value = fact?.type ?? "project";
  $("fact-name").value = fact?.name ?? "";
  $("fact-details").value = fact?.details ?? "";
  $("fact-skills").value = fact?.skills.join(", ") ?? "";
  $("fact-link").value = fact?.link ?? "";
  $("fact-title").textContent = fact ? `Edit ${fact.name}` : "Add a skill or project";
  $("fact-form").querySelector("[type=submit]").textContent = fact ? "Save changes" : "Add to profile";
  $("fact-cancel").hidden = !fact;
  $("fact-message").textContent = "";
}

async function saveFact(event) {
  event.preventDefault();
  const submit = event.target.querySelector("[type=submit]");
  const fact = {
    type: $("fact-type").value,
    name: $("fact-name").value,
    details: $("fact-details").value,
    skills: $("fact-skills").value.split(",").map((s) => s.trim()).filter(Boolean),
    link: $("fact-link").value,
  };
  submit.disabled = true;
  try {
    if (editing) await api("PUT", `/profile/${encodeURIComponent(editing.fact_id)}`, fact);
    else await api("POST", "/profile", fact);
    await showFacts();
    editFact(null);
    $("fact-message").textContent = "Saved.";
  } catch (error) {
    $("fact-message").textContent = error.message;
  }
  submit.disabled = false;
}

// --- Filling the profile from a resume ---

async function readResume() {
  const [file] = $("resume-file").files;
  if (!file) return;
  $("resume-message").textContent = "Reading the file.";
  try {
    $("resume-text").value = (await api("POST", "/resume/text", file)).text;
    $("resume-message").textContent = "Read. Check the text above before you go on.";
  } catch (error) {
    $("resume-message").textContent = error.message;
  }
  $("resume-file").value = ""; // so the same file can be chosen again
}

async function findFacts(event) {
  event.preventDefault();
  const submit = event.target.querySelector("[type=submit]");
  submit.disabled = true;
  $("drafts").replaceChildren();
  $("resume-message").textContent = "Reading your resume. This can take a minute.";
  try {
    const found = await api("POST", "/resume/facts", { text: $("resume-text").value });
    const saved = new Set((await api("GET", "/profile")).map((fact) => fact.name.toLowerCase()));
    $("resume-message").textContent = "";
    showDrafts(found, saved);
  } catch (error) {
    $("resume-message").textContent = error.message;
  }
  submit.disabled = false;
}

function draftView(fact, number, isSaved) {
  const box = el("input", { type: "checkbox", id: `draft-${number}`, checked: !isSaved });
  const row = el("div", { className: "draft" }, box, el("div", {},
    el("label", { htmlFor: box.id, text: fact.name }),
    ...describeFact(fact),
    isSaved && el("p", { className: "small warning", text: "Already in your profile. Tick it to add a second copy." }),
    fact.details && el("p", { className: "small kept-lines", text: fact.details })));
  return { fact, box, row };
}

function showDrafts(found, saved) {
  const status = el("p", { role: "status" });
  if (!found.facts.length) {
    $("drafts").replaceChildren(el("p", { text: "Nothing was found. Check that the text above is your resume." }));
    return;
  }
  const drafts = found.facts.map((fact, i) => draftView(fact, i, saved.has(fact.name.toLowerCase())));
  const save = button("Add ticked to profile", async () => {
    const ticked = drafts.filter((draft) => draft.box.checked);
    if (!ticked.length) {
      status.textContent = "Tick at least one first.";
      return;
    }
    save.disabled = true;
    try {
      for (const draft of ticked) {
        await api("POST", "/profile", draft.fact);
        draft.box.checked = false; // so a second try does not add it twice
        draft.row.remove();
      }
      $("drafts").replaceChildren();
      $("resume-text").value = "";
      $("resume-message").textContent = `Added ${ticked.length}. Use Edit below to correct anything.`;
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    }
    await showFacts();
  });
  $("drafts").replaceChildren(
    el("h2", { text: "Check these before you add them" }),
    el("p", { className: "quiet", text: "Untick anything that is wrong or that you could not talk about for two minutes." }),
    ...drafts.map((draft) => draft.row),
    found.left_out.length ? el("p", { className: "small quiet",
      text: `Left out, because the exact words are not in your resume: ${found.left_out.join("; ")}` }) : "",
    el("div", { className: "buttons" }, save), status);
  $("drafts").focus();
}

// --- New job view ---

async function showSetup() {
  const setup = await api("GET", "/setup");
  const steps = [];
  if (!setup.facts) {
    steps.push(el("li", {}, "Fill in your profile, from your resume or by hand, on the ",
      el("a", { href: "#profile", text: "profile page" }), "."));
  }
  if (!setup.has_key) {
    steps.push(el("li", { text: "Open the file .env in the project folder, put your Gemini key after GEMINI_API_KEY= and save it." }));
  }
  $("setup").hidden = !steps.length;
  $("setup").replaceChildren(el("h2", { text: "Before your first check" }), el("ol", {}, ...steps));
}

// Keeps what was typed if the page is reloaded. The browser forgets it when the tab closes.
const DRAFT = ["company", "role", "posting"];

function saveDraft() {
  for (const id of DRAFT) sessionStorage.setItem(id, $(id).value);
}

function loadDraft() {
  for (const id of DRAFT) $(id).value = sessionStorage.getItem(id) ?? "";
}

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
  const submit = form.querySelector("[type=submit]");
  checking = submit.disabled = true;
  submit.textContent = "Checking this job";
  $("form-message").className = "working";
  $("form-message").textContent = "The agent is reading the posting. This can take a minute or two.";
  try {
    const job = await api("POST", "/jobs", {
      company: $("company").value, role: $("role").value, posting_text: $("posting").value,
    });
    form.reset();
    saveDraft();
    countPosting();
    $("form-message").className = "";
    $("form-message").textContent = "";
    if (shownId === null && location.hash !== "#profile") location.hash = `job-${job.id}`;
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

function showOnly(view) {
  for (const each of [form, result, $("profile")]) each.hidden = each !== view;
}

async function openJob(id) {
  const job = await api("GET", `/jobs/${id}`);
  if (shownId !== id) return; // another job was opened while this one loaded
  showOnly(result);
  showJob(job);
  await refreshList();
}

function markCurrent() {
  const current = { "": "new-job", "#profile": "open-profile" }[location.hash];
  for (const name of ["new-job", "open-profile"]) {
    if (name === current) $(name).setAttribute("aria-current", "page");
    else $(name).removeAttribute("aria-current");
  }
}

async function route() {
  const id = Number(location.hash.match(/^#job-(\d+)$/)?.[1]) || null;
  shownId = id;
  markCurrent();
  toggleList(false);
  try {
    if (id) {
      await openJob(id);
      window.scrollTo(0, 0);
      return;
    }
    const onProfile = location.hash === "#profile";
    const view = onProfile ? $("profile") : form;
    showOnly(view);
    window.scrollTo(0, 0);
    document.title = onProfile ? "Your profile" : "New job";
    view.querySelector("h1").focus({ preventScroll: true });
    await (onProfile ? showProfile() : showSetup());
    await refreshList();
  } catch (error) {
    showOnly(result);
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
$("open-profile").onclick = () => {
  if (location.hash === "#profile") route();
  else location.hash = "profile";
};
$("resume-file").onchange = readResume;
$("resume-form").onsubmit = findFacts;
$("fact-form").onsubmit = saveFact;
$("fact-cancel").onclick = () => editFact(null);
$("posting").oninput = countPosting;
form.addEventListener("input", saveDraft);
form.onsubmit = checkJob;
window.onhashchange = route;
loadDraft();
countPosting();
route();
