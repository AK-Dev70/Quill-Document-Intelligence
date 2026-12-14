const $ = (s) => document.querySelector(s);
const esc = (x) =>
  String(x ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const svg = {
  find: "M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  chat: "M21 11a9 9 0 0 1-9 9H3l1.7-4A9 9 0 1 1 21 11ZM8 10h8M8 14h4",
  library: "M4 4v16M9 4v16M13 5l4-1 4 15-4 1z",
  compare: "M3 7h17l-4-4m4 14H3l4 4",
  activity: "M4 20V9m8 11V4m8 16v-7",
  users:
    "M2 20v-2a6 5 0 0 1 12 0v2M8 11a4 4 0 1 1 0-8 4 4 0 0 1 0 8Zm7-8a4 4 0 0 1 0 8m2 3a5 5 0 0 1 5 5",
  plus: "M12 4v16M4 12h16",
  up: "M12 20V4m-7 7 7-7 7 7",
  logout: "M10 3H4v18h6m-1-9h13l-4-4m4 4-4 4",
  file: "M14 2H5v20h14V7l-5-5v6h5M9 12h6m-6 4h4",
  arrow: "M5 19 19 5M6 5h13v13",
  close: "M5 5l14 14M5 19 19 5",
  menu: "M3 5h18M3 12h18M3 19h18",
  remove: "M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6",
  check: "m4 12 5 5L20 6",
};
const icon = (k) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${svg[k]}"/></svg>`;
const brand =
  '<div class="brand"><img src="/static/mark.svg" alt="">Quill</div>';
let statusInfo,
  docs = [],
  historyList = [],
  thread = null,
  scope = "",
  tab = "chat",
  timer,
  busy = false;
const modal = $("#modal");
const message = (msg) => {
  clearTimeout(timer);
  $("#message").textContent = msg;
  timer = setTimeout(() => ($("#message").textContent = ""), 5000);
};
const api = async (path, data, method) => {
  const opts = {
    method: method || (data ? "POST" : "GET"),
    headers: { "X-Quill": "1" },
  };
  if (data instanceof FormData) opts.body = data;
  else if (data) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(data);
  }
  const r = await fetch("/api/" + path, opts);
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    if (r.status === 401 && statusInfo?.user) location.reload();
    throw Error(
      typeof err.detail === "string"
        ? err.detail
        : "Check your inputs and try again.",
    );
  }
  return r.json();
};
function dialog(title, body) {
  modal.innerHTML = `<div class="row"><h2>${esc(title)}</h2><button class="plain" aria-label="Close" data-a="close">${icon("close")}</button></div>${body}`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
const fields = `<label>Username<input name="name" required minlength="3" maxlength="32" autocomplete="username" placeholder="Your username"></label><label>Password<input type="password" name="password" required minlength="12" maxlength="256" placeholder="At least 12 characters"></label>`;
const admin = () => statusInfo.user.role === "admin";
const writer = () => statusInfo.user.role !== "reader";
const names = {
  chat: "Ask Quill",
  library: "Documents",
  compare: "Compare",
  activity: "Usage",
  users: "Members",
};
const upload = () =>
  writer()
    ? `<button data-a="upload" class="primary">${icon("upload")} Upload</button>`
    : "";
const demo = () =>
  admin() ? '<button data-a="demo">Load demo documents</button>' : "";
async function boot() {
  statusInfo = await api("status");
  if (!statusInfo.user) {
    let setup = statusInfo.setup;
    $("#app").innerHTML =
      `<div class="sign"><form id="auth">${brand}<h1>${setup ? "Create your workspace" : "Welcome back"}</h1><p>${setup ? "Choose the administrator account for this installation." : "Sign in to your document workspace."}</p>${fields}<button class="primary">${setup ? "Create account" : "Sign in"} ${icon("arrow")}</button></form></div>`;
    return;
  }
  $("#app").innerHTML =
    `<aside></aside><main><header></header><section></section></main>`;
  await refresh();
  await view("chat");
}
async function refresh() {
  [docs, historyList] = await Promise.all([api("documents"), api("history")]);
  if (scope && scope !== "all" && !docs.find((d) => d.id === Number(scope)))
    scope = "";
}
function nav() {
  let u = statusInfo.user;
  $("aside").innerHTML =
    `${brand}<button class="new" data-a="chat">${icon("plus")} New conversation</button><nav>${Object.keys(
      names,
    )
      .filter((k) => k !== "users" || admin())
      .map(
        (k) =>
          `<button data-a="${k}" class="${tab === k ? "active" : ""}">${icon(k)}${names[k]}${k === "library" ? "<small>" + docs.length + "</small>" : ""}</button>`,
      )
      .join(
        "",
      )}</nav><div class="tiny">Recent chats</div><div class="recent">${historyList.map((h) => `<button class="${h.thread === thread ? "active" : ""}" data-a="history" data-id="${h.thread}">${esc(h.query)}</button>`).join("") || "<p>Your conversations appear here.</p>"}</div><div class="account"><b>${esc(u.name[0].toUpperCase())}</b><div>${esc(u.name)}<small>${u.role}</small></div><button data-a="logout" aria-label="Sign out">${icon("logout")}</button></div>`;
  $("header").innerHTML =
    `<div><button class="plain menu" data-a="menu" aria-label="Menu">${icon("menu")}</button>${names[tab]}</div><div><small class="online">${statusInfo.llm ? "LLM configured" : "Local retrieval"}</small>${upload()}</div>`;
}
const options = (value) =>
  docs
    .map(
      (d) =>
        `<option value="${d.id}" ${d.id == value ? "selected" : ""}>${esc(d.name)} · v${d.revision}</option>`,
    )
    .join("");
function composer() {
  return `<form id="ask"><textarea aria-label="Question" required maxlength="600" placeholder="${thread ? "Ask a follow-up question…" : "Ask a question about your documents…"}"></textarea><div class="row"><select aria-label="Search scope" id="scope"><option value="">Latest versions</option><option value="all" ${scope === "all" ? "selected" : ""}>All versions</option>${options(scope)}</select><button type="button" class="plain find" aria-label="Find passages" title="Find passages" data-a="find">${icon("find")} <span>Find passages</span></button><button aria-label="Ask question" class="primary send">${icon("up")}</button></div></form>`;
}
const suggestions = [
  ["Travel", "What is the hotel reimbursement limit?", "Travel Policy"],
  [
    "Benefits",
    "How much annual leave do employees receive?",
    "Employee Handbook",
  ],
  ["IT support", "When must I report a lost laptop?", "IT Standards"],
];
function welcome() {
  let samples = suggestions.filter((s) => docs.some((d) => d.series === s[2]));
  return `<div class="welcome"><img src="/static/art.svg" alt=""><h1>Ask your <em>documents.</em></h1><p>${docs.length ? "Search across " + docs.length + " accessible documents and verify answers at the source." : "Upload a document or explore the fictional Northstar workspace."}</p>${docs.length ? composer() : `<div class="actions">${demo()}${upload()}</div>${!writer() ? "<p>Ask an editor to share documents with you.</p>" : ""}`}${samples.length ? `<div class="suggest">${samples.map(([label, q]) => `<button data-a="suggest" data-q="${q}"><small>${label} ${icon("arrow")}</small>${q}</button>`).join("")}</div>` : ""}</div>`;
}
function source(r, n = "") {
  return `<button class="source" data-a="source" data-id="${r.doc}" data-page="${r.page}" data-quote="${esc(r.quote)}">${n ? "<b>" + n + "</b>" : icon("file")} ${esc(r.name)} <span>${r.unit} ${r.page}</span>${icon("arrow")}</button>`;
}
function answer(t) {
  return `<article>${t.question ? `<div class="question">${esc(t.question)}</div>` : ""}<div class="by"><img alt="" src="/static/mark.svg">Quill <small>${esc(t.mode)} ${t.elapsed ? " · " + (t.elapsed / 1000).toFixed(2) + "s" : ""}</small></div>${t.lines.map((l) => `<p>${esc(l.text)} ${l.ref === null ? "" : `<button data-a="source" class="ref" data-id="${t.sources[l.ref].doc}" data-page="${t.sources[l.ref].page}" data-quote="${esc(t.sources[l.ref].quote)}">${l.ref + 1}</button>`}</p>`).join("")}<div class="sources">${t.sources.map((r, i) => source(r, i + 1)).join("")}</div></article>`;
}
async function conversation(id) {
  let turns = await api("history/" + id);
  if (!turns.length) throw Error("Conversation unavailable. Start a new chat.");
  thread = id;
  tab = "chat";
  nav();
  $("section").innerHTML =
    `<div class="chat"><div class="row"><small>Conversation</small><button class="plain" data-a="forget">${icon("remove")} Delete chat</button></div>${turns.map(answer).join("")}${composer()}</div>`;
  $("main").scrollTop = $("main").scrollHeight;
}
function library() {
  return `<div class="page"><div class="row"><h1>Documents</h1>${demo()}</div><p>Search uses the highest visible revision in each series by default.</p><input type="search" id="filter" placeholder="Find a document…" aria-label="Find a document"><div class="list">${docs.map((d) => `<div class="item" data-name="${esc(d.name.toLowerCase())}"><div class="docicon">${icon("file")}</div><div class="grow"><strong>${esc(d.name)}</strong><small>${esc(d.series)} · v${d.revision} · ${d.latest ? "Latest" : "Earlier"} · ${d.length} ${d.unit.toLowerCase()}${d.length === 1 ? "" : "s"}${d.ocr.length ? " · OCR" : ""}</small></div><div class="actions">${d.mine ? `<button data-a="share" data-id="${d.id}">${d.access}</button>` : `<small>${d.access}</small>`}<button data-a="source" data-id="${d.id}">Read</button><button data-a="summary" data-id="${d.id}">Summarize</button>${d.mine ? `<button data-a="remove" data-id="${d.id}" class="plain" aria-label="Delete document">${icon("remove")}</button>` : ""}</div></div>`).join("") || "<p>No documents yet.</p>"}</div></div>`;
}
async function view(k) {
  tab = k;
  thread = null;
  scope = "";
  $("aside").classList.remove("expanded");
  nav();
  let s = $("section");
  $("main").scrollTop = 0;
  if (k === "chat") s.innerHTML = welcome();
  if (k === "library") s.innerHTML = library();
  if (k === "compare") {
    let old = docs.find((d) => !d.latest),
      current = docs.find((d) => d.latest && d.series === old?.series);
    s.innerHTML = `<div class="page"><h1>Compare documents</h1><p>Review aligned passages for changed figures, obligations and wording.</p>${docs.length < 2 ? "<p>Upload at least two documents to compare them.</p>" : `<form id="diff"><label>Earlier document<select name="left">${options(old?.id || docs[1].id)}</select></label><label>Later document<select name="right">${options(current?.id || docs[0].id)}</select></label><button class="primary">Compare</button></form><div id="pairs"></div>`}</div>`;
  }
  if (k === "users") {
    let list = await api("users");
    s.innerHTML = `<div class="page"><div class="row"><h1>Members</h1><button data-a="member">Add member</button></div><p>Readers can search shared files. Editors can also upload and manage their own files.</p>${list.map((r) => `<div class="item row"><strong>${esc(r.name)}</strong><small>${r.role}</small></div>`).join("")}</div>`;
  }
  if (k === "activity") {
    let rows = await api("usage");
    s.innerHTML = `<div class="page"><h1>My usage</h1><p>All queries for this account, including deleted chats. Model charges are estimates.</p><div class="scroll"><table><thead><tr><th>Mode</th><th>Queries</th><th>Mean time</th><th>Reported tokens</th><th>Est. USD</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.mode)}</td><td>${r.calls}</td><td>${r.ms} ms</td><td>${r.tokens}</td><td>${r.cost == null ? "Unknown" : r.cost.toFixed(6)}</td></tr>`).join("")}</tbody></table></div>${!rows.length ? "<p>Ask a question to see your first entry.</p>" : ""}<p>Local search and OCR use no billable tokens. Only a configured model endpoint receives selected text and questions.</p></div>`;
  }
}
async function handle(b) {
  const { a, id, q, quote, page } = b.dataset;
  if (a === "menu") return $("aside").classList.toggle("expanded");
  $("aside")?.classList.remove("expanded");
  if (a === "close") return modal.close();
  if (a in names) {
    await refresh();
    return view(a);
  }
  if (a === "history") return conversation(id);
  if (a === "logout") {
    await api("logout", {});
    location.reload();
    return;
  }
  if (a === "find") {
    const question = $("textarea").value.trim();
    if (!question) throw Error("Type a search phrase first.");
    scope = $("#scope").value;
    const found = await api("search", {
      question,
      versions: scope === "all",
      doc: Number(scope) || null,
    });
    dialog(
      "Matching passages",
      "<p>Ranked by relevance. These results may not answer the question.</p>" +
        (found
          .map(
            (r, i) =>
              `<div class="paper">${esc(r.quote)}<br>${source(r, i + 1)}</div>`,
          )
          .join("") || "<p>No results in this selection.</p>"),
    );
    return;
  }
  if (a === "suggest") {
    $("textarea").value = q;
    return askQuestion(q);
  }
  if (a === "demo") {
    b.textContent = "Indexing samples…";
    try {
      const r = await api("demo", {});
      await refresh();
      await view(tab);
      message(
        r.ids.length
          ? "Indexed " + r.ids.length + " demo documents."
          : "Demo documents already loaded.",
      );
    } finally {
      b.textContent = "Load demo documents";
    }
  }
  if (a === "upload")
    dialog(
      "Upload a document",
      `<form id="upload"><label>PDF, DOCX, TXT, MD, PNG or JPG · up to 10 MB<input type="file" name="file" accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg" required></label><label>Series name<input name="series" placeholder="Defaults to the file name" maxlength="120"></label><small>Use the same series name for different revisions.</small><label>Revision number<input type="number" name="revision" value="1" min="1" max="999999" required></label><label>Visibility<select name="access"><option value="private">Private · only me</option><option value="workspace">Workspace · all members</option></select></label><button class="primary">Upload and index</button></form>`,
    );
  if (a === "source") {
    const d = await api("documents/" + id);
    dialog(
      d.name,
      d.pages
        .map((text, i) => {
          const pos = quote && i + 1 == page ? text.indexOf(quote) : -1;
          const body =
            pos < 0
              ? esc(text)
              : esc(text.slice(0, pos)) +
                "<mark>" +
                esc(quote) +
                "</mark>" +
                esc(text.slice(pos + quote.length));
          return `<div class="paper" id="p${i + 1}"><small>${d.unit} ${i + 1} ${d.ocr.includes(i + 1) ? " · OCR" : ""}</small><div>${body}</div></div>`;
        })
        .join(""),
    );
    if (page)
      ($("mark") || $("#p" + page))?.scrollIntoView({ block: "center" });
  }
  if (a === "summary")
    dialog("Document summary", answer(await api("summary/" + id)));
  if (a === "member")
    dialog(
      "Add a member",
      `<form id="member">${fields}<label>Role<select name="role"><option value="reader">Reader</option><option value="editor">Editor</option></select></label><button class="primary">Create account</button></form>`,
    );
  if (a === "remove" || a === "share") {
    let doc = docs.find((r) => r.id == id);
    let change = doc.access === "private" ? "workspace" : "private";
    let msg =
      a === "remove"
        ? "Delete this document and its linked conversations?"
        : change === "private"
          ? "Make this private and clear its linked conversations?"
          : "Share this with everyone in the workspace?";
    if (!confirm(doc.name + "\n" + msg)) return;
    await api(
      "documents/" + id,
      a === "remove" ? null : { access: change },
      a === "remove" ? "DELETE" : "PATCH",
    );
    await refresh();
    await view("library");
  }
  if (a === "forget" && confirm("Delete this conversation?")) {
    await api("history/" + thread, null, "DELETE");
    await refresh();
    await view("chat");
  }
}
async function askQuestion(question) {
  if (!question.trim()) throw Error("Please enter a question.");
  scope = $("#scope").value;
  let btn = $(".send");
  btn.textContent = "Searching…";
  try {
    const result = await api("ask", {
      question,
      thread,
      versions: scope === "all",
      doc: Number(scope) || null,
    });
    await refresh();
    await conversation(result.thread);
  } finally {
    btn.innerHTML = icon("up");
  }
}
async function submit(f) {
  let raw = new FormData(f),
    data = Object.fromEntries(raw);
  if (f.id === "auth") {
    await api(statusInfo.setup ? "setup" : "login", data);
    return boot();
  }
  if (f.id === "ask") return askQuestion($("textarea").value);
  if (f.id === "upload") {
    f.querySelector("button").textContent = "Indexing…";
    try {
      await api("documents", raw);
      modal.close();
      await refresh();
      await view("library");
      message("Document indexed.");
    } finally {
      f.querySelector("button").textContent = "Upload and index";
    }
  }
  if (f.id === "member") {
    await api("users", data);
    modal.close();
    return view("users");
  }
  if (f.id === "diff") {
    let r = await api("compare?" + new URLSearchParams(raw));
    $("#pairs").innerHTML =
      `<h2>${r.matched} changed passage${r.matched === 1 ? "" : "s"}</h2><p>Check both sources. Flags suggest differences and may include legitimate policy updates. Showing up to 25 pairs.</p>` +
      r.changes
        .map(
          (p) =>
            `<div class="pair"><strong>${p.label}</strong><div>${[p.left, p.right].map((r) => `<div><p>${esc(r.quote)}</p>${source(r)}</div>`).join("")}</div></div>`,
        )
        .join("") +
      [r.left_only, r.right_only]
        .map((rs, i) =>
          rs.length
            ? `<h2>Unmatched · ${i ? "later" : "earlier"} (up to 10)</h2>` +
              rs.map((r) => `<p>${esc(r.quote)}</p>${source(r)}`).join("")
            : "",
        )
        .join("");
  }
}
async function run(fn) {
  if (busy) return;
  busy = true;
  document.body.classList.add("busy");
  try {
    await fn();
  } catch (e) {
    message(e.message);
    if (modal.open) {
      modal.querySelector(".error")?.remove();
      modal.insertAdjacentHTML(
        "beforeend",
        `<p class="error">${esc(e.message)}</p>`,
      );
    }
  } finally {
    busy = false;
    document.body.classList.remove("busy");
  }
}
document.addEventListener("click", (e) => {
  let b = e.target.closest("[data-a]");
  if (b) run(() => handle(b));
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  run(() => submit(e.target));
});
document.addEventListener("keydown", (e) => {
  if (
    e.target.tagName === "TEXTAREA" &&
    e.key === "Enter" &&
    !e.shiftKey &&
    !e.isComposing
  ) {
    e.preventDefault();
    $("#ask").requestSubmit();
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "filter")
    document
      .querySelectorAll(".item")
      .forEach(
        (r) =>
          (r.hidden = !r.dataset.name.includes(e.target.value.toLowerCase())),
      );
});
run(boot);
