/* Voxel1 Growth Engine: Training and BIM Services workspaces.
   Server-backed records; explicit Outlook queues submit approved email only. */

const SERVICES = [
  { id: "bim", name: "BIM Services", code: "BIM" },
  { id: "vitals", name: "Vitals", code: "VIT" },
  { id: "xim", name: "XIM Platform", code: "XIM" },
  { id: "agents", name: "AI Agents", code: "AGT" },
  { id: "rebar", name: "Rebar Studio", code: "RBR" },
  { id: "training", name: "Academy", code: "ACA" },
];
// Top menu, in the order work flows: find leads, email them, publish content.
const SECTIONS = [["overview", "Overview"], ["playbook", "Playbook"], ["emails", "Outreach"], ["content", "Content"], ["clients", "Existing clients"], ["visibility", "AEO"], ["events", "Events"]];
// Each master page has sub-pages (sir, 27 Nov 2026: a master page to approve everything and see status, then one page per channel or format).
// Playbook holds Plays, Leads and Named accounts (sir, 30 Nov); the old "leads" and "accounts" views open these pages.
const SUBS = { playbook: [["plays", "Plays"], ["leads", "Leads"], ["accounts", "Named accounts"], ["team", "Sales team"]], emails: [["email", "Email"], ["linkedin", "LinkedIn"], ["whatsapp", "WhatsApp"], ["calls", "Calls"]],  // LinkedIn: connect and like only, no messages (sir, 30 Nov)
  content: [["posts", "Social posts"], ["ads", "Ads"], ["performance", "Performance"], ["ideas", "Ideas"]], clients: [["updates", "Weekly updates"], ["list", "Existing"], ["previous", "Previous"], ["rhythm", "Retention"]],
  visibility: [["answers", "AI answers"], ["pages", "Answer pages"], ["sources", "Sources"]],
  events: [["upcoming", "To decide"], ["shortlist", "Shortlist"], ["booked", "Booked"], ["done", "Attended"], ["calendar", "Calendar"], ["map", "Map"]] };
const subOf = () => (SUBS[section()] || []).some(([id]) => id === S.sub) ? S.sub : null;
const STAGES = ["new", "engaged", "meeting", "proposal", "negotiation", "won"];
const STAGE_NAMES = { new: "New", engaged: "Engaged", meeting: "Meeting", proposal: "Proposal", negotiation: "Negotiation", won: "Won", lost: "Lost" };
// Times and task rationale from Voxel1 Growth EngineV2.html; sample results are excluded.
const CONTENT_RULES = ["Simple, professional tone", "No invented case studies", "Only projects you approve", "Messages only to people who opted in", "You approve every post before it goes out"];
const CHANNEL_ICON = { Internal: ["·", "#5B6879"], Email: ["@", "#4A6785"], LinkedIn: ["in", "#0A66C2"], Instagram: ["IG", "#B1306E"], Facebook: ["f", "#1877F2"], YouTube: ["YT", "#C4302B"], WhatsApp: ["WA", "#1F7A5C"], Phone: ["☎", "#2B3A50"], Website: ["W", "#0B2545"], Event: ["EV", "#7A5C2E"] };

const S = {
  growth: null, icp: {}, leads: {}, budget: null,
  page: "service", sel: "bim", view: "overview", lead: null,
  feedNav: true,  // the top menu (Waiting for you; Leads, Emails, Content) shows by default; the V1 button hides it
  lf: "active", q: "", showDoneTasks: false,
  lsvc: "all",  // Leads: one list for every offering, filtered by offering (sir, 21 Nov)
  af: { p: "all", s: "all", t: "all", show: false },
  open: {}, history: {}, busy: false, editor: null, contentStep: "all",
};

const $ = (id) => document.getElementById(id);
// Mirrors ai_draft.base_domain: registrable part of a host without a public-suffix list.
const FREE_MAIL = ["gmail", "googlemail", "yahoo", "hotmail", "outlook", "live", "msn", "icloud", "aol", "proton", "protonmail", "zoho", "yandex", "mail", "gmx", "rediffmail"];
const baseDomain = (host) => {
  const labels = String(host || "").toLowerCase().replace(/^\.+|\.+$/g, "").split(".").filter(Boolean);
  if (labels[0] === "www") labels.shift();
  const n = labels.length;
  const keep = n >= 3 && labels[n - 1].length === 2 && ["co", "com", "org", "net", "ac", "gov", "edu", "gob", "nic"].includes(labels[n - 2]) ? 3 : 2;
  return labels.slice(-keep).join(".");
};
// Social links Apollo sent with the lead: the contact's LinkedIn and the company's pages (only https links are shown).
const leadSocial = (l) => {
  const links = [[l.contact_linkedin, "Contact's LinkedIn"], [l.company_linkedin, "Company LinkedIn"], [l.company_facebook, "Facebook"], [l.company_twitter, "X"]]
    .filter(([url]) => /^https:\/\//.test(url || ""));
  return links.length ? `<p><span class="muted">Social</span><br>${links.map(([url, label]) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`).join(" · ")}</p>` : "";
};
const domainMismatch = (l) => {
  const email = String(l.email || "").trim(), web = String(l.website || "").trim();
  if (!email.includes("@") || !web) return false;
  let host = "";
  try { host = new URL(web.includes("//") ? web : `https://${web}`).hostname; } catch { return false; }
  if (!host) return false;
  const [a, b] = [baseDomain(email.split("@").pop()), baseDomain(host)];
  // Mirrors ai_draft.related_domains: only the same registrable domain counts; similar names prove nothing.
  if (FREE_MAIL.includes(a.split(".")[0])) return true;
  return a !== b;
};
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const safeUrl = (value) => { try { const u = new URL(value); return ["https:", "http:"].includes(u.protocol) ? u.href : null; } catch { return null; } };
const svc = (id) => SERVICES.find((s) => s.id === id);
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const fmtDate = (iso) => { if (!iso) return ""; const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso); return d.toLocaleDateString(undefined, { day: "2-digit", month: "short" }); };
const fmtWhen = (item) => item.due ? `${item.due === today() ? "Today" : fmtDate(item.due)}${item.due_time ? " " + item.due_time : ""}` : (item.due_time || "No date");
const CHECK = '<svg width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.5l2.3 2.3L9.5 3.8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

/* ---------- data ---------- */
async function api(path, options = {}) {
  let response;
  try { response = await fetch(path, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } }); }
  catch { throw new Error("Could not reach the server. Check your connection, refresh, and try again."); }
  if (response.status === 401) { location.href = "/login"; throw new Error("Please sign in again."); }
  let data = {};
  try { data = await response.json(); } catch { /* empty body */ }
  if (!response.ok) { const error = new Error(data.error || `Request failed (${response.status})`); error.status = response.status; error.budget = data.budget; throw error; }
  return data;
}

async function load() {
  // The budget is fetched alongside the rest; it is shown only when a provider search mode is set.
  // One request for everything (sir, 29 Nov: opening took 10-30 s as 15 separate requests).
  // An answer cut short (a new version starting, a dropped connection) is asked for again before anything is shown
  // (sir, 1 Dec: "Cannot read properties of undefined (reading 'campaigns')" after saving a profile).
  let boot = await api("/api/boot");
  for (let tries = 0; !boot?.growth && tries < 2; tries++) {
    await new Promise((r) => setTimeout(r, 1200));
    boot = await api("/api/boot");
  }
  if (!boot?.growth) throw new Error("The server didn't answer in full. Pull down to refresh.");
  const growth = boot.growth;
  if (!growth.campaigns || !growth.jobs || !growth.sales_progress) throw new Error("The server update is not ready yet. Refresh after deployment, or restart python server.py for a local server.");
  S.growth = growth;
  SERVICES.forEach((s) => { S.icp[s.id] = boot.icp[s.id]; S.leads[s.id] = boot.leads[s.id] || []; });
  S.budget = providerMode() ? boot.budget : null;
  S.usage = boot.budget || null;  // Apollo and Brave this month, for the overview (sir, 2 Dec)
  S.pb = boot.playbook || S.pb || null;
  S.leadStates = boot.lead_states || null;
  S.emailDay = boot.email_day || null;  // today: planned, sent, to go, short and why (email_plan.day)
  S.emailPlans = boot.email_plans || {};  // each email as it will be sent (signature included) and when (email_plan.py)  // every lead's status, decided once on the server (lead_status.py)
  if (S.lead && !lead(S.lead)) S.lead = null;
  S.history = S.lead ? { [S.lead]: await api(`/api/services/${S.sel}/leads/${S.lead}/history`).catch(() => []) } : {};
}

const providerMode = () => SERVICES.some((s) => S.icp[s.id]?.search_mode === "Apollo + Brave");
const settings = (id) => S.growth.settings.find((r) => r.service === id) || { paused: 0, goal: 0, strategy: "" };
const paused = (id) => Boolean(settings("global").paused || settings(id).paused);
const items = (id, kind) => S.growth.items.filter((i) => i.service === id && (!kind || i.kind === kind));
const item = (itemId) => S.growth.items.find((i) => i.id === itemId);
const allLeads = (id) => S.leads[id] || [];
const activeLeads = (id) => allLeads(id).filter((l) => (l.review_decision || "active") === "active");
const lead = (leadId) => SERVICES.flatMap((s) => allLeads(s.id)).find((l) => l.id === leadId);
const detail = (leadId) => S.growth.lead_details.find((d) => d.lead_id === leadId) || { stage: "new", owner: "", room_notes: "" };
const wonCount = (id) => S.growth.sales_progress?.[id]?.quarter ? S.growth.sales_progress[id].quarter_won : activeLeads(id).filter((l) => detail(l.id).stage === "won").length;
// A content plan without a caption is still being prepared, so it is not waiting for approval.
const pendingDrafts = (id) => S.growth.items.filter((i) => i.kind !== "task" && i.state === "pending" && (contentRhythmPost(i.id) ? !contentRhythmPost(i.id).idea_approved || contentRhythmPost(i.id).preparation === "ready" : i.body.trim()) && (!id || i.service === id));
const reasonLabel = (id, code) => S.icp[id]?.review_reasons?.[code] || code || "No reason recorded";

/* ---------- UI helpers ---------- */
let noticeTimer;
function notice(text, error = false) {
  const box = $("notice");
  box.textContent = text;
  box.classList.toggle("error", error);
  box.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { box.hidden = true; }, error ? 9000 : 5000);
}

// Actions run one after another: a click made while another action is running waits its turn instead of being ignored
// (sir, 3 Dec: "if I click this, that won't come").
let runQueue = Promise.resolve();
let runsWaiting = 0;
function run(task, success) {
  runsWaiting++;
  document.body.classList.add("busy");
  const turn = runQueue.then(() => runNow(task, success));
  runQueue = turn.catch(() => {}).finally(() => { if (!--runsWaiting) document.body.classList.remove("busy"); });
  return turn;
}

async function runNow(task, success) {
  S.busy = true;
  try {
    const result = await task();
    await load();
    render();
    if (success) notice(typeof success === "function" ? success(result) : success);
    return result;
  } catch (error) {
    if (error.status === 409 && !error.budget) { await load().catch(() => {}); render(); }
    notice(error.message, true);
    throw error;
  } finally {
    S.busy = false;
  }
}

const stHtml = (cls, label) => `<span class="st ${cls}"><i></i>${esc(label)}</span>`;
function itemStatus(i) {
  if (i.kind === "brief") return stHtml(i.state === "pending" ? "you" : "done", i.state === "pending" ? "Needs review" : i.state === "rejected" ? "Rejected" : "Reviewed brief");
  if (i.kind === "room" && i.state === "done") return stHtml("done", "Applied to room");
  if (i.state === "done" && S.growth.outlook?.queue.some((q) => q.item_id === i.id && q.state === "accepted")) return stHtml("done", "Submitted to Outlook");
  if (i.state === "done") return i.kind === "task" ? stHtml("done", "Done") : stHtml("done", "Posted / sent by you");
  if (i.state === "approved") return stHtml("done", "Approved draft");
  if (i.state === "rejected") return stHtml("later", i.kind === "task" ? "Skipped" : "Rejected");
  if (i.kind !== "task") return stHtml("you", "Needs approval");
  if (i.due && i.due < today()) return stHtml("you", "Overdue");
  if (i.due === today()) return stHtml("run", "Today");
  return stHtml("later", i.due ? "Later" : "Open");
}
const chanCell = (name) => { const c = CHANNEL_ICON[name] || ["?", "#5B6879"]; return `<span class="chan"><span class="ci" style="background:${c[1]}">${esc(c[0])}</span>${esc(name)}</span>`; };
const who = (owner) => `<span class="who ${/^you$/i.test(owner || "") ? "you" : ""}">${esc(owner || "Unassigned")}</span>`;
const interestBadge = (l) => (l.review_decision || "active") !== "active"
  ? `<span class="badge cold">${l.review_decision === "rejected" ? "Rejected" : "Archived"}</span>`
  : l.status === "interested" ? '<span class="badge ok">Interested</span>' : l.status === "not_interested" ? '<span class="badge cold">Not interested</span>' : '<span class="badge plain">Needs review</span>';
const sbar = (stage) => `<span class="sbar">${STAGES.map((s, i) => `<i class="${i <= STAGES.indexOf(stage) ? (stage === "won" ? "won" : "on") : ""}"></i>`).join("")}</span>`;

function itemButtons(i) {
  if (i.kind === "content" && contentRhythmPost(i.id)) return `<div class="actions"><button class="btn pri" data-item="open-content" data-id="${i.id}">Review in Content</button></div>`;
  const b = [];
  const id = i.id;
  // An opened email already shows its full text (sir, 30 Nov: "useless button"); only other drafts keep the toggle.
  if (i.kind !== "task" && i.kind !== "outreach" && i.body) b.push(`<button class="btn" data-item="toggle" data-id="${id}">${S.open[id] ? "Hide text" : "View text"}</button>`);
  if (i.state === "pending") {
    if (i.kind === "task") b.push(`<button class="btn pri" data-item="complete" data-id="${id}">Mark done</button>`);
    else if (i.kind === "content" && !i.body.trim()) b.push(`<span class="note">Plan only; add a caption in Content</span>`);
    else if (i.kind === "content" && !contentMeta(id).reviewed) b.push(`<button class="btn pri" data-item="review-content" data-id="${id}">Mark reviewed</button>`);
    else b.push(`<button class="btn pri" data-item="approve" data-id="${id}">${i.kind === "brief" ? "Mark reviewed" : "Approve"}</button>`);
    b.push(`<button class="btn" data-item="edit" data-id="${id}">Edit</button>`);
    b.push(`<button class="btn" data-item="reject" data-id="${id}">${i.kind === "task" ? "Skip" : "Reject"}</button>`);
  } else if (i.state === "approved" && i.kind === "outreach" && i.channel === "Email") {
    // An approved email goes out from the app (sir, 30 Nov: no Copy, Download or "Record as sent", which is how a test
    // email once showed as Sent). Only where it stands, and Reopen to pull it back.
    const queued = S.growth.outlook?.queue.find((q) => q.item_id === id && q.state !== "cancelled");
    const auto = (S.pb?.rules || []).find((r) => r.key === "auto_send")?.on;
    const words = { queued: "In the Outlook queue: waits for its send time", sending: "Sending now", uncertain: "Outlook gave no clear answer: check Sent Items", accepted: "Sent" };
    if (queued) b.push(`<span class="note">${esc(words[queued.state] || "Outlook: " + queued.state)}</span>`);
    else if (auto) b.push(`<span class="note">Goes out on its own at its send time</span>`);
    else b.push(`<button class="btn pri" data-item="outlook-send" data-id="${id}">Send with Outlook</button>`);
    b.push(`<button class="btn" data-item="reopen" data-id="${id}">Reopen</button>`);
  } else if (i.state === "approved") {
    b.push(`<button class="btn" data-item="copy" data-id="${id}">Copy text</button>`);
    b.push(`<button class="btn" data-item="download" data-id="${id}">Download</button>`);
    if (i.kind === "room") b.push(`<button class="btn pri" data-item="apply-room" data-id="${id}">Apply to room</button>`);
    else if (i.kind === "content") b.push(`<button class="btn pri" data-item="record-post" data-id="${id}">Record published post</button>`);
    else if (i.kind !== "brief") b.push(`<button class="btn pri" data-item="complete" data-id="${id}">Record as sent</button>`);
    if (i.kind === "outreach" && i.channel === "Email") {
      const queued = S.growth.outlook?.queue.find((q) => q.item_id === id && q.state !== "cancelled");
      b.push(queued ? `<span class="note">Outlook: ${esc(queued.state)}</span>` : `<button class="btn pri" data-item="outlook-send" data-id="${id}">Send with Outlook</button>`);
    }
    b.push(`<button class="btn" data-item="reopen" data-id="${id}">Reopen</button>`);
  } else if (i.kind === "outreach" && i.state === "done") {
    // The sent record drives follow-ups and history, so it cannot be reopened or edited.
    b.push(`<span class="note">Recorded as sent; locked</span>`);
  } else if (i.kind === "content" && i.state === "done") {
    b.push(`<button class="btn" data-item="content-results" data-id="${id}">Update results</button>`);
  } else {
    b.push(`<button class="btn" data-item="reopen" data-id="${id}">Reopen</button>`);
  }
  if (i.kind === "content" && i.body.trim() && SOCIAL.includes(i.channel)) b.push(`<button class="btn" data-item="graphic-png" data-id="${id}">Download PNG</button><a class="btn" href="/api/growth/graphics/${i.id}.svg?revision=${i.revision}" download="voxel1-${i.id}-graphic-draft.svg">Editable SVG</a>`);
  return `<div class="actions">${b.join("")}</div>`;
}
const SOCIAL = ["LinkedIn", "Instagram", "Facebook"];
const draftText = (i) => S.open[i.id] && i.body ? `<div class="draft">${esc(i.body)}</div>${i.kind === "content" && SOCIAL.includes(i.channel) ? `<figure><img width="270" height="270" loading="lazy" src="/api/growth/graphics/${i.id}.svg?revision=${i.revision}" alt="Editable graphic-card draft preview"><figcaption class="note">Original graphic-card layout draft; review alongside the caption.</figcaption></figure>` : ""}` : "";

/* ---------- top bar and sidebar ---------- */
// Breadcrumbs next to the logo (sir, 30 Nov: "so that I know where I am"): section › page › the open item.
// Every step but the last is a link back to it.
function crumbs(sec) {
  const name = (list, id) => (list.find(([x]) => x === id) || [])[1] || "";
  const trail = [];
  if (S.page === "approvals") trail.push(["Waiting for you"]);
  else if (S.page === "outlook") trail.push(["Outlook"]);
  else if (S.page === "addlead") trail.push(["Add a lead"]);
  else if (S.page === "team") {
    trail.push(["Playbook", 'data-view="playbook"'], ["Sales team", S.teamOpen ? 'data-view="playbook" data-sub="team"' : null]);
    const p = S.teamOpen && (S.pb?.sellers || []).find((x) => x.id === S.teamOpen); if (p) trail.push([p.name]);
  } else {
    const sub = subOf();
    let item = "";
    if (sec === "playbook" && sub === "plays" && S.pbPlay) item = S.pbPlay;
    else if (sec === "playbook" && sub === "leads" && S.leadOpen) { const l = mergedLeads().find((x) => x.id === S.leadOpen); item = l ? l.contact_name || l.company : ""; }
    else if (sec === "playbook" && sub === "accounts" && S.companyOpen) item = S.companyOpen;
    else if (sec === "playbook" && sub === "team" && S.teamOpen) item = (S.pb?.sellers || []).find((x) => x.id === S.teamOpen)?.name || "";
    else if (sec === "events" && S.evOpen) item = (S.pb?.events || []).find((e) => e.id === S.evOpen)?.name || "";
    trail.push([name(SECTIONS, sec), sub || item ? `data-view="${sec}"` : null]);
    if (sub) trail.push([name(SUBS[sec], sub), `data-view="${sec}" data-sub="${sub}"`]);
    if (item) trail.push([item]);
  }
  return `<span class="bc${trail.length > 2 ? " deep" : ""}">${trail.map(([label, attrs], i) => i < trail.length - 1 && attrs
    ? `<button type="button" class="bc-a" ${attrs}>${esc(label)}</button><span class="bc-sep" aria-hidden="true">›</span>`
    : i < trail.length - 1 ? `<span class="bc-a">${esc(label)}</span><span class="bc-sep" aria-hidden="true">›</span>` : `<span class="bc-now">${esc(label)}</span>`).join("")}</span>`;
}
function topbar() {
  const goal = SERVICES.reduce((a, s) => a + settings(s.id).goal, 0);
  const won = SERVICES.reduce((a, s) => a + wonCount(s.id), 0);
  $("tot").textContent = `${won} / ${goal}`;
  const ownWaiting = (S.growth.own_posts || []).filter((p) => p.state === "draft").length;
  const need = pendingDrafts().length + ownWaiting;
  // A bell with the number of things waiting for you (no badge at zero).
  $("approvals").innerHTML = `<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>${need ? `<b>${need > 99 ? "99+" : need}</b>` : ""}`;
  $("approvals").setAttribute("aria-label", `Waiting for you: ${need}`);
  $("approvals").hidden = true;  // the To review count already says what is waiting
  const tick = `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
  $("secnav").innerHTML = SECTIONS.map(([id, label]) => `<button type="button" class="sec${SUBS[id] ? " has-sub" : ""}" data-view="${id}" aria-current="${S.page === "service" && section() === id && !subOf() ? "page" : "false"}">${label}${tick}</button>`
    + (SUBS[id] || []).map(([sid, sl]) => `<button type="button" class="sec sub" data-view="${id}" data-sub="${sid}" aria-current="${S.page === "service" && section() === id && subOf() === sid ? "page" : "false"}">${sl}${tick}</button>`).join("")).join("");
  const sec = section();
  S.feedTarget = "all";  // the menu has no offering picker; every post shows its offering
  $("tb-title").innerHTML = crumbs(sec);
  $("drawer").hidden = $("veil").hidden = !S.menu;
  $("tb-add").hidden = S.page !== "service";
  $("tb-add").setAttribute("aria-label", { content: "Add posts", leads: "Add a company", accounts: "Add a named account", emails: "Write an email", plan: "Add an action" }[sec] || "Add");
  $("hamb").setAttribute("aria-expanded", String(Boolean(S.menu)));
  $("approvals").className = "apbtn" + (need ? " warn" : "") + (S.page === "approvals" ? " on" : "");
  $("approvals").setAttribute("aria-pressed", String(S.page === "approvals"));
  const active = SERVICES.filter((s) => !paused(s.id)).length;
  $("gstate").textContent = active === SERVICES.length ? "All offerings active" : active === 0 ? "All paused" : `${active} of ${SERVICES.length} active`;
  $("gdot").className = "sdot" + (active === 0 ? " off" : active < SERVICES.length ? " warn" : "");
  $("pause-all").textContent = settings("global").paused ? "Resume all" : "Pause all";
  const dark = document.documentElement.dataset.theme === "dark" || (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
  $("theme").textContent = dark ? "Light mode" : "Dark mode";
}

const section = () => SECTIONS.some(([id]) => id === S.view) ? S.view : "content";
function side() {
  // The Content feed picks offerings with its own selector.
  // Leads are one list for all offerings, so the offering tabs show only inside a lead.
  $("side").hidden = true;  // offerings are picked in the menu
  $("side").innerHTML = SERVICES.map((s) => {
    const n = pendingDrafts(s.id).length;
    return `<button class="otab" type="button" data-sel="${s.id}" aria-current="${S.sel === s.id ? "page" : "false"}">
      <span class="av av-${s.id === "training" ? "train" : s.id}">${s.code}</span><b>${esc(s.name)}</b>${paused(s.id) ? '<span class="badge cold">Paused</span>' : n ? `<span class="cnt warn">${n}</span>` : ""}</button>`;
  }).join("");
}

/* ---------- service page ---------- */
function header(s) {
  const st = settings(s.id);
  const n = pendingDrafts(s.id).length;
  const badge = paused(s.id) ? '<span class="badge cold">Paused</span>' : n ? `<span class="badge warn">${n} waiting for you</span>` : '<span class="badge ok">Active</span>';
  const where = SECTIONS.find(([id]) => id === section())[1];
  const about = st.strategy
    ? `<p>${esc(st.strategy)}</p>`
    : `<p class="warn-note">Not described yet. Add what ${esc(s.name)} offers and who buys it under Settings → Strategy, so drafts use real facts instead of general wording.</p>`;
  return `<div class="crumb">${esc(where)} <span>/</span> ${S.lead ? `<button type="button" data-act="back">${esc(s.name)}</button> <span>/</span> Lead room` : esc(s.name)}</div>
  <div class="ph">
    <div class="ph-l"><span class="av lg av-${s.id === "training" ? "train" : s.id}">${s.code}</span><div style="min-width:0"><div class="title-row"><h1>${esc(s.name)}</h1>${badge}</div>${about}</div></div>
    <div class="ph-r"><button class="btn" type="button" data-act="edit-goal">⚙ Settings</button><button class="btn" type="button" data-act="pause">${st.paused ? "Resume" : "Pause"}</button></div>
  </div>`;
}

const byDue = (a, b) => (a.due || "9999").localeCompare(b.due || "9999") || (a.due_time || "99").localeCompare(b.due_time || "99") || a.id - b.id;

function todayRows(id) {
  const t = today();
  return S.growth.items.filter((i) => i.service === id && (
    (i.kind === "task" && (i.state === "pending" ? (!i.due || i.due <= t) : S.showDoneTasks || (i.state === "done" && i.updated_at.slice(0, 10) === new Date().toISOString().slice(0, 10)))) ||
    (i.kind !== "task" && i.state === "pending" && (!i.due || i.due <= t))
  )).sort(byDue);
}

function workerStatus() {
  const w = S.growth.worker || {};
  if (w.runtime?.running && w.runtime.busy) return `<p class="note">Worker is processing a batch started ${esc(new Date(w.runtime.started_at).toLocaleTimeString())}. Results appear as jobs finish. A long batch may need attention if individual jobs stop progressing.</p>`;
  if (!w.last_tick) return '<p class="blocked">Background worker: no tick recorded yet. Scheduled drafts only run while the server is awake.</p>';
  const minutes = Math.round((Date.now() - new Date(w.last_tick).getTime()) / 60000);
  const when = `${new Date(w.last_tick).toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })} (${minutes < 1 ? "just now" : `${minutes} min ago`})`;
  const failing = w.last_error && (!w.last_ok || w.last_error_at >= w.last_ok);
  const stale = minutes > 5 && !w.runtime?.running;
  return `<p class="${stale || failing ? "blocked" : "note"}">Last worker tick: ${esc(when)}${stale ? ". The worker looks stopped or asleep; scheduled jobs will not run." : ""}${failing ? ` Last tick had errors: ${esc(w.last_error)}` : ""}${w.commit ? ` <span class="muted">Build ${esc(String(w.commit).slice(0, 7))}</span>` : ""}</p>`;
}

function knowledgeStatus(id) {
  const k = S.growth.knowledge?.[id];
  if (!k?.version) return `<p class="note">Company knowledge pack: none yet for this service. AI drafts describe Voxel1 only in general terms.</p>`;
  const rows = k.missing.map((m) => `<li><b>${esc(m.priority)}</b>: ${esc(m.question)}</li>`).join("");
  return `<details class="note"><summary>Company knowledge pack ${esc(k.version)}: ${k.usable} facts used in drafts (${k.awaiting_approval} from the website, awaiting owner approval) · ${k.held} held back · ${k.missing.length} missing facts</summary><p class="muted">Source: ${esc(k.source || "")}. Drafts may state only these facts about Voxel1 and remain pending for review. Portfolio projects, testimonials and office cities are held until the owner approves them.</p><ul>${rows}</ul></details>`;
}

function retryDraftButton(j, r) {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  const supported = /^(?:room:\d+:[a-f0-9]{12}|draft:\d+|message:(?:LinkedIn|WhatsApp):\d+)$/.test(j.job);
  if (j.state !== "needs_you" || !supported) return "";
  if (r.retry_safe && r.failure_token && j.day === day && !r.item_id && !r.item_ids?.length) {
    return `<button class="btn" data-act="retry-draft" data-service="${esc(j.service)}" data-day="${esc(j.day)}" data-job="${esc(j.job)}" data-token="${esc(r.failure_token)}" ${paused(j.service) ? "disabled" : ""}>Retry failed draft</button><span class="sub">One explicit attempt, subject to daily and monthly limits.</span>`;
  }
  return '<span class="sub">Retry unavailable: older record, saved output, or unconfirmed failure outcome. Review this job before regenerating.</span>';
}

function setupChecks(campaign, budget, knowledge, storageAllowed) {
  if (!campaign) return ["Set a Sales Goal before scheduling this workspace."];
  const checks = [];
  if (campaign.full_rhythm && !storageAllowed) checks.push("Research blocked: confirm Brave storage rights before enabling research.");
  if (budget && budget.searches_used >= budget.limits.searches) checks.push("New discovery blocked: monthly search allowance is used. Existing-lead drafts can still use the remaining Gemini allowance.");
  if (budget && budget.used.gemini + budget.held.gemini >= budget.limits.gemini) checks.push("New AI drafts blocked: no Gemini allowance remains. Saved drafts can still be reviewed and edited.");
  if (campaign.full_rhythm) {
    if (campaign.partner_enabled !== false && !campaign.partner_accounts?.trim()) checks.push("Partner activity needs actual partner names and matching saved leads in Sales Goal.");
    if (!campaign.existing_clients?.trim()) checks.push("Client activity needs actual client names and matching saved leads, or a recorded Won opportunity.");
    if (!Object.values(campaign.content_targets || {}).some((v) => v > 0)) checks.push("Social drafts disabled: all daily targets are 0. Set targets in Sales Goal when you want these drafts.");
    if (!campaign.proof_consent || !campaign.approved_proof?.trim()) checks.push("Public proof unavailable: add approved facts and permission in Sales Goal. Educational drafts do not require a project example.");
  }
  if (knowledge?.awaiting_approval) checks.push(`${knowledge.awaiting_approval} website-derived company facts still await owner approval. Review the company knowledge section below.`);
  return checks;
}

function workflowSetup(s, campaign) {
  const checks = setupChecks(campaign, S.budget, S.growth.knowledge?.[s.id], S.growth.research_storage_allowed);
  return `<div class="panel-b"><h3>Workflow setup</h3><p class="note">Draft preparation and human review are available within the configured limits. These checks do not verify contact identity, business relationships or delivery permission.</p>${checks.length ? `<ul class="note">${checks.map((v) => `<li>${esc(v)}</li>`).join("")}</ul>` : '<p class="note">No missing setup detected by these checks. Review contact details and draft facts before approval.</p>'}<button class="btn" data-act="campaign">Review Sales Goal setup</button></div>`;
}

function agentPanel(s) {
  const campaign = S.growth.campaigns.find((c) => c.service === s.id);
  const jobs = S.growth.jobs.filter((j) => j.service === s.id);
  const messages = items(s.id, "outreach");
  const meetings = activeLeads(s.id).filter((l) => detail(l.id).stage === "meeting").length;
  return `<section class="panel"><div class="panel-h"><div><h2>Live agent workflow</h2><p class="note">${campaign ? `${esc(campaign.objective)} · Discovery ${esc(campaign.search_time)} / drafts ${esc(campaign.draft_time)} IST, every day. ${paused(s.id) ? "Paused." : "Active during campaign dates."}` : "Set a Sales Goal to start scheduled lead discovery and approval-ready drafts."}</p></div><button class="btn pri" data-act="campaign">${campaign ? "Edit Sales Goal" : "Set Sales Goal"}</button></div>
    <div class="panel-b"><p class="note">${activeLeads(s.id).length} active leads · ${messages.filter((i) => i.state === "pending").length} messages awaiting approval · ${messages.filter((i) => i.state === "done").length} recorded sent · ${meetings} currently at meeting stage · ${wonCount(s.id)} won${campaign?.quarter ? ` in ${esc(campaign.quarter)}` : " (all time)"}. Lead, message and meeting counts are service-wide.</p>${campaign?.content_targets ? `<p class="note">Daily content targets: ${Object.entries(campaign.content_targets).map(([channel, count]) => `${esc(channel)} ${count}`).join(" · ")}. ${campaign.full_rhythm ? "Complete draft rhythm enabled: see per-activity status below. Instagram/Facebook include editable graphic cards." : `${campaign.auto_linkedin ? "AI LinkedIn drafts enabled from 12:00 IST." : "LinkedIn preparation is manual."} ${campaign.auto_rooms ? "AI room drafts enabled from 07:30 IST." : "Room preparation is manual."} Other social content remains manual.`}</p>` : ""}</div>
    <div class="panel-b">${S.growth.automation_missing?.length ? `<p class="blocked">Server setup needed: ${S.growth.automation_missing.map(esc).join(", ")}. Add these server environment settings and restart; never paste API keys into goal fields.</p>` : ""}<p class="note">${campaign?.full_rhythm ? "Runs research, messages, social drafts and reporting within your provider budgets. Signal research requires a Brave plan with storage rights. Missing data and limits appear per activity." : "Uses Apollo, Brave and Gemini within server budgets. Up to one discovery and five email draft attempts per day."} Draft preparation sends or publishes nothing. The hosting server must stay running. <button class="linkish" data-act="refresh-jobs">Refresh results</button></p>${workerStatus()}${knowledgeStatus(s.id)}</div>
    ${workflowSetup(s, campaign)}<div class="tw"><table><thead><tr><th>Day (IST)</th><th>Job</th><th>Status</th><th>Result</th></tr></thead><tbody>${jobs.length ? jobs.map((j) => {
      const r = JSON.parse(j.result || "{}");
      return `<tr><td>${esc(j.day)}</td><td>${esc(j.job)}<span class="sub">Updated ${esc(new Date(j.updated_at).toLocaleString())}</span></td><td>${esc(j.state.replaceAll("_", " "))}</td><td>${esc(j.state === "running" ? "Processing this attempt; previous results will be replaced after it finishes." : r.message || (j.job === "discovery" ? `${r.found ?? 0} found; ${r.added ?? 0} added` : "No detailed result recorded."))}${r.warnings?.length ? `<span class="sub">${esc(r.warnings.join(" "))}</span>` : ""}${r.item_id ? `<button class="linkish" data-act="review-output" data-output="${r.item_id}">Review saved output</button>` : ""}${retryDraftButton(j, r)}</td></tr>`;
    }).join("") : '<tr><td colspan="4" class="empty-cell">No jobs have run yet.</td></tr>'}</tbody></table></div></section>`;
}

function rhythmResult(s, index, scheduled) {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  const campaign = S.growth.campaigns.find((c) => c.service === s.id);
  const job = S.growth.jobs.find((j) => j.service === s.id && j.day === day && j.job === `rhythm:${index}`);
  if (!campaign?.full_rhythm) return '<td><span class="note">Draft rhythm disabled</span></td><td class="note">Enable Complete draft rhythm in Sales Goal.</td>';
  if (!job) {
    if (paused(s.id)) return '<td>Paused</td><td class="note">Resume the workspace to run scheduled activities.</td>';
    if (day < campaign.start || (campaign.end && day > campaign.end)) return '<td>Outside campaign dates</td><td class="note">Review the campaign start and end dates in Sales Goal.</td>';
    if (index === (s.id === "bim" ? 5 : 1) && campaign.partner_enabled === false) return '<td>Disabled</td><td class="note">Partner activity is optional and disabled in Sales Goal.</td>';
    const socialSlot = s.id === "bim" ? 8 : 5;
    if (index === socialSlot && !Object.values(campaign.content_targets || {}).some((v) => v > 0)) return '<td>Disabled (0 targets)</td><td class="note">No social drafts requested. Set daily targets in Sales Goal to enable them.</td>';
    return `<td>Scheduled / waiting</td><td class="note">${esc(scheduled)} IST during campaign dates.</td>`;
  }
  const result = JSON.parse(job.result || "{}");
  const outputs = (result.item_ids || []).map(item).filter(Boolean);
  const reviewed = outputs.length && outputs.every((i) => ["approved", "done"].includes(i.state));
  const state = ["needs_you", "needs_input", "needs_budget"].includes(job.state) ? job.state.replaceAll("_", " ") : reviewed ? "Reviewed" : job.state.replaceAll("_", " ");
  return `<td><b>${esc(state)}</b></td><td><span class="sub">${esc(result.message || "Job is running.")}</span>${(result.issues || []).map((v) => `<span class="sub">${esc(v)}</span>`).join("")}${outputs.map((i) => `<button class="linkish" data-act="review-output" data-output="${i.id}">${esc(i.title)}</button>`).join("<br>")}</td>`;
}

function rhythmTimeline(s) {
  const parts = new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Kolkata", year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hourCycle:"h23"}).formatToParts(new Date());
  const value = (key) => parts.find((p) => p.type === key).value;
  const day = `${value("year")}-${value("month")}-${value("day")}`;
  const now = `${value("hour")}:${value("minute")}`;
  const templates = S.growth.rhythm_templates[s.id];
  const jobs = S.growth.jobs.filter((j) => j.service === s.id && j.day === day);
  const done = templates.filter((_, index) => jobs.find((j) => j.job === `rhythm:${index}`)?.state === "done").length;
  const marker = `<div class="rhythm-now"><time>${now}</time><span class="rhythm-node"></span><span>NOW</span><i></i></div>`;
  let inserted = false;
  let entries = templates.map(([time, label, title, purpose], index) => {
    const job = jobs.find((j) => j.job === `rhythm:${index}`);
    const state = job?.state || (paused(s.id) ? "paused" : "not_started");
    const names = {done:"Done", running:"Running", needs_you:"Needs you", needs_input:"Needs input", needs_budget:"Needs budget", failed:"Failed", paused:"Paused", not_started:"Not started"};
    const status = names[state] || state.replaceAll("_", " ");
    let prefix = "";
    if (!inserted && now < time) { prefix = marker; inserted = true; }
    const details = rhythmResult(s,index,time).replace(/<td(?: class="[^"]*")?>/g, '<div>').replaceAll('</td>', '</div>');
    return prefix + `<details class="rhythm-activity ${state === "done" ? "is-done" : ""}"><summary><time>${esc(time)}</time><span class="rhythm-node"></span><span class="rhythm-copy"><span class="rhythm-title"><span class="ty ${esc(label)}">${esc(label)}</span><strong>${esc(title)}</strong></span><span class="rhythm-purpose">${esc(purpose)}</span></span><span class="rhythm-status ${["needs_you","needs_input","needs_budget","failed"].includes(state) ? "attention" : ""}"><i></i>${esc(status)}</span></summary><div class="rhythm-detail">${details}</div></details>`;
  }).join("");
  if (!inserted) entries += marker;
  return `<section class="panel rhythm-timeline"><div class="panel-h"><div><h2>${esc(s.name)} daily rhythm</h2><p class="note">${done} of ${templates.length} done today. Click an activity to see what happened and read its drafts. Times IST.</p></div><button class="btn" data-act="edit-goal">Edit rhythm</button></div>${S.growth.automation_missing?.length ? `<p class="rhythm-setup"><b>Automation setup required:</b> ${S.growth.automation_missing.map(esc).join(" · ")}. Configure these on the hosting server.</p>` : ""}<div class="rhythm-track">${entries}</div></section>`;
}

function rhythm(s) {
  const schedule = S.growth.rhythm_settings.find((r) => r.service === s.id);
  const full = S.growth.campaigns.find((c) => c.service === s.id)?.full_rhythm;
  const rows = todayRows(s.id);
  const later = items(s.id, "task").filter((i) => i.state === "pending" && i.due && i.due > today()).sort(byDue);
  const row = (i) => {
    const l = i.lead_id ? lead(i.lead_id) : null;
    const typeCell = i.kind === "task" ? (i.label ? `<span class="ty ${esc(i.label)}">${esc(i.label)}</span>` : '<span class="ty plain">Task</span>') : `<span class="ty Content">${i.kind === "brief" ? "Review brief" : i.kind === "room" ? "Lead room" : i.kind === "content" ? "Content" : "Outreach"}</span>`;
    return `<tr><td class="t">${esc(fmtWhen(i))}</td><td>${typeCell}</td>
      <td><b class="strong">${esc(i.title)}</b>${l ? `<span class="sub">Lead: <button class="linkish" type="button" data-lead="${l.id}">${esc(l.company)}</button></span>` : ""}${i.kind !== "task" ? `<span class="sub">${esc(i.channel)} draft${i.label ? " · " + esc(i.label) : ""}</span>` : ""}${draftText(i)}${itemButtons(i)}</td>
      <td>${who(i.owner)}</td><td>${itemStatus(i)}</td></tr>`;
  };
  return `${rhythmTimeline(s)}
  <section class="panel">
    <div class="panel-h"><div><h2>Today’s plan</h2><span class="note">Saved tasks and generated drafts awaiting your review.</span></div>
      <div class="actions"><button class="btn" type="button" data-act="routine">Add rhythm to today’s plan</button><button class="btn pri" type="button" data-act="new-task">New task</button></div></div>
    <div class="tw"><table>
      <thead><tr><th>When</th><th>Type</th><th>Activity</th><th>Owner</th><th>Status</th></tr></thead>
      <tbody>${rows.length ? rows.map(row).join("") : `<tr><td colspan="5" class="empty-cell">Nothing planned for today. Use <b>New task</b>, or <b>Add rhythm to today’s plan</b> to create the reference rhythm tasks for ${esc(s.name)}.</td></tr>`}</tbody>
    </table></div>
    <div class="panel-f"><label class="fshow"><input type="checkbox" id="show-done-tasks" ${S.showDoneTasks ? "checked" : ""}> Show all completed and skipped tasks</label></div>
  </section>
  <section class="panel">
    <div class="panel-h"><h2>Coming up</h2><span class="note">${later.length} scheduled task${later.length === 1 ? "" : "s"}</span></div>
    <div class="tw"><table>
      <thead><tr><th>When</th><th>Type</th><th>Activity</th><th>Owner</th><th>Status</th></tr></thead>
      <tbody>${later.length ? later.map(row).join("") : '<tr><td colspan="5" class="empty-cell">No future tasks.</td></tr>'}</tbody>
    </table></div>
  </section>`;
}

/* ---------- leads ---------- */
function findPanel(s) {
  const icp = S.icp[s.id];
  const provider = icp.search_mode === "Apollo + Brave";
  const b = S.budget;
  let budget = "";
  if (provider && b) {
    const names = { apollo: "Apollo", brave: "Brave", gemini: "Gemini" };
    const cards = Object.entries(names).filter(([k]) => b.estimate[k] || b.used[k] || b.held[k]).map(([k, name]) =>
      `<div class="bcard"><span>${name} requests</span><b>${b.used[k]}<small> / ${b.limits[k] || "no limit set"}</small></b><span>This search: up to ${b.estimate[k]}${b.held[k] ? ` · ${b.held[k]} held` : ""}</span></div>`);
    cards.unshift(`<div class="bcard"><span>Searches this month</span><b>${b.searches_used}<small> / ${b.limits.searches || "no limit set"}</small></b><span>Counted even if a search fails</span></div>`);
    budget = `<div class="budget"><div class="bgrid">${cards.join("")}</div>${b.allowed ? "" : `<p class="blocked">Search blocked: ${b.blocked_reasons.map(esc).join(" ")}</p>`}<p class="note">Counts are provider requests sent by this app (${esc(b.month)}, UTC), not credits or money. Limits are set on the server.</p></div>`;
  }
  const blocked = paused(s.id) || (provider && b && !b.allowed);
  return `<section class="panel">
    <div class="panel-h"><div><h2>Find companies</h2><span class="note">${provider ? `Source: Apollo + Brave${icp.ai_qualification_enabled ? " + Gemini screening" : ""}. Up to 10 companies per search; you confirm the estimated requests first.` : "Source: OpenStreetMap city samples (no paid provider configured)."} ICP countries: ${esc(icp.countries.join(", "))}.</span></div>
      <div class="actions"><button class="btn" type="button" data-act="icp">Edit ICP</button><button class="btn" type="button" data-act="add-company">Add company</button><button class="btn pri" type="button" data-act="search" ${blocked ? "disabled" : ""}>Search companies</button></div></div>
    ${budget ? `<div class="panel-b">${budget}</div>` : ""}
  </section>`;
}

// "Add to email list" decision on a lead: "approved", "rejected" or "" (not decided yet).
const emailDecision = (l) => l.email_list || "";
// The same three steps as Content and Emails: To review, Approved (on the email list), Contacted (an email went out).
// A lead with no email is never shown (sir, 26 Nov: "if it has no contact information, what is the point?"); nor is a
// rejected one, or one Gemini has not checked yet or found no offering for.
const contacted = (l) => S.growth.items.some((i) => i.lead_id === l.id && i.kind === "outreach" && i.state === "done");
const byPerson = (l) => /^(manual|post)\//.test(String(l.source_id || ""));
// Which Leads tab a lead is in comes from the server, decided in one place for every screen (lead_status.py; sir, 30 Nov:
// the dashboard said 0 approved while Leads showed 37, because each screen worked it out its own way).
// Each Leads tab and the statuses it holds; a play's list uses the same statuses (sir, 1 Dec: the two did not match).
const LEAD_TAB_STATE = { active: ["to_review", "checking"], approved: ["approved"], rejected: ["rejected"], nocontact: ["no_contact", "linkedin"] };
const leadState = (l) => S.leadStates?.states?.[l.id] || "checking";
function leadsIn(tab) { return mergedLeads().filter((l) => LEAD_TAB_STATE[tab].includes(leadState(l))); }
function leadFilter(l) { return LEAD_TAB_STATE[S.lf || "active"].includes(leadState(l)); }

// The leads in a section (To review by default), in the list's order, with the filters that are on.
function reviewQueue(section = "active") {
  const SZ = { s: [1, 50], m: [51, 200], l: [201, 1000], xl: [1001, Infinity] }, prev = S.lf;
  S.lf = section;
  const list = mergedLeads().filter((l) => leadFilter(l) && (!S.lcountry || (l.country || "") === S.lcountry)
    && (!S.lsize || (Number(l.company_size) >= SZ[S.lsize][0] && Number(l.company_size) <= SZ[S.lsize][1]))
    && (!S.lphone || Boolean(l.contact_phone || l.phone)));
  S.lf = prev;
  return list.sort((a, b) => (leadDayOf(b) || "").localeCompare(leadDayOf(a) || "") || b.id - a.id);
}
function nextStep(l) {
  return S.growth.items.filter((i) => i.lead_id === l.id && i.state === "pending").sort(byDue)[0];
}

// Every lead from every offering in one list (sir, 21 Nov: "one company can buy several services").
// The same person at the same company, found for two offerings, is one lead with both offerings as tags.
function mergedLeads() {
  const byKey = new Map();
  for (const s of SERVICES) for (const l of allLeads(s.id)) {
    const key = l.person || `${(l.company || "").trim()}|${(l.contact_name || "").trim()}`.toLowerCase();
    const seen = byKey.get(key), active = (x) => (x.review_decision || "active") === "active";
    if (!seen) { byKey.set(key, { ...l, service: l.service || s.id, services: [s.id] }); continue; }
    const services = seen.services.includes(s.id) ? seen.services : [...seen.services, s.id];
    if (l.new) seen.new = true;  // new if found new for any offering
    // Keep an active record as the one the card opens, so an archived copy does not hide a live lead.
    byKey.set(key, !active(seen) && active(l) ? { ...l, service: l.service || s.id, services } : { ...seen, services });
  }
  return [...byKey.values()];
}

// The offerings a lead fits: its Yes answers (Gemini's or yours); before any answer, the offerings it was found for.
const fitsOf = (l) => {
  const fit = l.fit || {};
  return Object.keys(fit).length ? SERVICES.map((s) => s.id).filter((id) => fit[id]?.fit) : (l.services || [l.service]);
};
const unchecked = (l) => !Object.keys(l.fit || {}).length;

// The day a lead reached the list: when Gemini checked it (India time); before that, the day it was found.
const leadDayOf = (l) => l.checked_on || (l.discovered_at ? new Date(l.discovered_at).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }) : "");
const dayName = (d) => {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const yesterday = new Date(Date.now() - 86400000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const at = new Date(`${d}T12:00:00+05:30`), opts = { day: "numeric", month: "short", timeZone: "Asia/Kolkata" };
  if (d.slice(0, 4) !== today.slice(0, 4)) opts.year = "numeric";
  const short = at.toLocaleDateString("en-IN", opts);
  return d === today ? `Today · ${short}` : d === yesterday ? `Yesterday · ${short}` : `${at.toLocaleDateString("en-IN", { weekday: "short", timeZone: "Asia/Kolkata" })}, ${short}`;
};
// ‹ day › like the posts' arrows: ‹ goes to the day before that has leads, › to the day after; the date box jumps to any day.
function leadDayBar(days, n) {
  const at = S.leadDay, i = days.indexOf(at);
  const older = at ? days.find((d) => d < at) : days[0], newer = at ? [...days].reverse().find((d) => d > at) : "";
  const arrow = (to, label, sign) => `<button type="button" class="ld-step" data-lday="${to || ""}" ${to ? "" : "disabled"} aria-label="${label}">${sign}</button>`;
  // One small line like the posts' ‹ 13/18 ›; the calendar icon opens a date picker to jump to any day.
  return `<div class="lead-day">${arrow(older, "Day before", "‹")}<span class="ld-now"><b>${at ? esc(dayName(at)) : "All days"}</b> <small>· ${n} lead${n === 1 ? "" : "s"}</small></span>${arrow(newer, "Day after", "›")}
    <label class="ld-cal" title="Go to a day"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4.5" width="18" height="16.5" rx="2.5"/><path d="M16 3v3M8 3v3M3 10h18"/></svg><input type="date" id="lead-day" value="${esc(at || "")}" aria-label="Go to a day"></label></div>`;
}
// Who sends when a play has no seller (Rules › Signature; sir, 30 Nov: Mirah).
const defaultSender = () => { const v = ((S.pb?.rules || []).find((r) => r.key === "default_sender")?.value || "").trim().toLowerCase();
  return v ? ((S.pb?.sellers || []).find((s) => [s.name.toLowerCase(), s.name.split(" ")[0].toLowerCase(), s.email.toLowerCase()].includes(v))?.name || "") : ""; };
// Named accounts (sir, 29 Nov): one list of the companies you chose. Every email goes from the sales team (sir, 1 Dec).
function namedAccountsPage() {
  const list = S.pb?.named_accounts || [], all = mergedLeads(), owner = (S.pb?.plays || []).find((p) => p.code === S.pb?.owner_play);
  const at = (name) => all.filter((l) => (l.company || "").trim().toLowerCase() === name.trim().toLowerCase());
  if (S.companyOpen) return subPage("playbook", "", companyView(S.companyOpen, at(S.companyOpen)));
  const STATUS = { live: "running", draft: "a draft: start it to search", paused: "paused" };
  const head = owner ? `<button type="button" class="px-row px-flat" data-act="pb-open-play" data-code="${esc(owner.code)}"><span class="px-code sm main">${esc(owner.code)}</span><span class="px-m"><b>Owner play · ${esc(STATUS[owner.status] || owner.status)}</b><small>Finds the owner, MD or CEO of each company; emails go from ${esc((S.pb?.sellers || []).find((x) => x.id === S.pb?.play_sellers?.[owner.code])?.name || defaultSender() || "nobody yet: give it to someone on the Sales team")}</small></span><span class="px-chev">›</span></button>`
    : `<p class="px-hint">Add the companies you want to win. The owner of each is written to first, then their managers through the team plays.</p>`;
  // Suggestions from the news first, waiting for your Approve (sir, 1 Dec); then the companies you chose.
  const sorted = [...list].sort((x, y) => (x.state === "suggested" ? 0 : 1) - (y.state === "suggested" ? 0 : 1));
  const nSug = list.filter((a) => a.state === "suggested").length, ws = S.pb?.watch_state || {};
  const watchLine = ws.skip ? `<p class="px-hint px-warnline">New companies from the news are off: ${esc(ws.skip)}</p>`
    : `<p class="px-hint">${nSug ? `${nSug} ${nSug === 1 ? "company" : "companies"} from the news ${nSug === 1 ? "waits" : "wait"} for your Approve. ` : ""}Every morning the news is checked for new project launches; the developer behind each is suggested here.${ws.last ? ` Last checked ${esc(pxDay(ws.last))}.` : ""}</p>`;
  const rows = sorted.map((a) => { const ppl = at(a.name), th = ppl.map((l) => S.pb?.threads?.[String(l.id)]).filter(Boolean);
    const best = ["won", "negotiation", "proposal", "meeting", "engaged"].find((k) => th.some((t) => t.stage === k));
    return accountRow(a, a.play, { people: ppl.length, open: true, stage: best ? STAGE_NAMES[best] : "" }); }).join("");
  return subPage("playbook", "", `<div class="pbx"><div class="px-card">${head}</div>
    <div class="px-phase">Named accounts · ${list.length}</div>${watchLine}${rows ? `<div class="acc-list">${rows}</div>` : `<p class="px-hint">No named accounts yet. Add a company, or share a screenshot of a launch ad with the agent.</p>`}
    ${S.accAdd === "named" ? `<form class="px-addacc" id="na-form"><input id="na-name" maxlength="120" placeholder="Company name" autocomplete="off" enterkeyhint="done"><input id="na-city" maxlength="60" placeholder="City" autocomplete="off"><button type="submit" class="px-btn pri">Add</button></form>`
      : `<button type="button" class="pb-addline" data-act="acc-add" data-code="named">+ Add a company</button>`}
    <p class="px-hint">A company hears from us at most once a week, across all plays.</p></div>`);
}
function companyView(name, people) {
  people = people.filter((l) => leadState(l) !== "rejected");  // a person you rejected is not listed (sir, 1 Dec)
  const plays = Object.fromEntries((S.pb?.plays || []).map((p) => [p.code, p])), lp = S.pb?.lead_plays || {};
  const isTop = (l) => plays[lp[String(l.id)]]?.kind === "owner";
  const top = people.filter(isTop), team = people.filter((l) => !isTop(l));
  return `<h2 class="na-h">${esc(name)}</h2>
    <div class="pbx"><div class="px-phase">Top · owner, MD or CEO</div>${leadRowsAnywhere(top) || `<p class="px-hint">The owner play finds the owner, MD or CEO on its turn.</p>`}
    <div class="px-phase">Team · from the sellers</div>${leadRowsAnywhere(team) || `<p class="px-hint">The team plays look this company up for their job titles.</p>`}</div>`;
}
function leadList() {
  const all = mergedLeads();
  // Filters by what we know about a lead (sir, 26 Nov: every lead can buy every offering, so no offering filter).
  const SIZES = [["s", "1–50", 1, 50], ["m", "51–200", 51, 200], ["l", "201–1k", 201, 1000], ["xl", "1k+", 1001, Infinity]];
  const size = (l) => Number(l.company_size) || 0, phoneOf = (l) => l.contact_phone || l.phone;
  const inFilters = (l) => (!S.lcountry || (l.country || "") === S.lcountry)
    && (!S.lsize || SIZES.some(([k, , lo, hi]) => k === S.lsize && size(l) >= lo && size(l) <= hi))
    && (!S.lphone || Boolean(phoneOf(l)));
  const shown = all.filter(inFilters);
  const matching = shown.filter(leadFilter);
  const countries = [...new Set(all.map((l) => l.country).filter(Boolean))].sort();
  const on = [S.lcountry, SIZES.find(([k]) => k === S.lsize)?.[1] && `${SIZES.find(([k]) => k === S.lsize)[1]} people`, S.lphone && "With phone"].filter(Boolean);
  const opt = (act, value, label, pressed) => `<button type="button" data-act="${act}" data-v="${esc(value)}" aria-pressed="${pressed}">${esc(label)}</button>`;
  const filters = `<div class="lr-fbar"><span class="lr-fsum">${on.length ? esc(on.join(" · ")) : (matching.length ? `${matching.length} ${matching.length === 1 ? "lead" : "leads"}` : "")}</span>
      ${on.length ? `<button type="button" class="lr-fclear" data-act="lf-clear">Clear</button>` : ""}
      <button type="button" class="lr-fbtn${on.length ? " on" : ""}" data-act="lf-open" aria-expanded="${Boolean(S.lfOpen)}" aria-label="Filter leads"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M7 12h10M10 17h4"/></svg></button></div>
    ${S.lfOpen ? `<div class="lr-fpanel">
      <div><small>Country</small><span>${opt("lf-country", "", "Any", !S.lcountry)}${countries.map((c) => opt("lf-country", c, c, S.lcountry === c)).join("")}</span></div>
      ${all.some((l) => size(l)) ? `<div><small>Team size</small><span>${opt("lf-size", "", "Any", !S.lsize)}${SIZES.map(([k, label]) => opt("lf-size", k, label, S.lsize === k)).join("")}</span></div>` : ""}
      <div><small>Contact</small><span>${opt("lf-phone", "", "Any", !S.lphone)}${opt("lf-phone", "1", "Has a phone number", Boolean(S.lphone))}</span></div>
    </div>` : ""}`;
  // Newest first. In To review, today's leads come first (proof that today's search ran); the earlier ones wait
  // behind "Show earlier" (sir, 26 Nov: 5 a day, building up a list of people to reach out to).
  const list = matching.sort((a, b) => (leadDayOf(b) || "").localeCompare(leadDayOf(a) || "") || b.id - a.id);
  const todayIST = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const count = (rows, f) => { const prev = S.lf; S.lf = f; const n = rows.filter(leadFilter).length; S.lf = prev; return n; };
  // Offering filter as a dropdown; each choice shows how many leads it has under the status picked below.
  const offer = `<select id="lead-svc" class="lead-svc" aria-label="Filter by offering">${[["all", "All offerings"], ...SERVICES.map((s) => [s.id, s.name])]
    .map(([v, label]) => `<option value="${v}" ${S.lsvc === v ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
  // Leads is only the decision (sir, 26 Nov): To review, Approved, Rejected. Who was emailed is in Outreach > Email > Sent.
  if (!["active", "approved", "rejected", "nocontact"].includes(S.lf)) S.lf = "active";
  const status = [["active", "To review"], ["approved", "Approved"], ["rejected", "Rejected"], ["nocontact", "No contact"]]
    .map(([v, label]) => { const n = count(shown, v); return `<button type="button" data-lf="${v}" aria-pressed="${S.lf === v}">${label}${n ? `<span>${n}</span>` : ""}</button>`; }).join("");
  // The team's search tools live on their own page, out of sir's way (sir, 21 Nov: no dashboard, no Find companies).
  if (S.leadTools) return leadTools(all);
  // A tapped line opens that lead's details, like a drawing in the Drawing Register app (sir, 21 Nov).
  const open = S.leadOpen && all.find((l) => l.id === S.leadOpen);
  if (open) return `  <div class="lead-cards">${leadCard(open)}</div>`;
  S.leadOpen = null;
  const today = list.filter((l) => leadDayOf(l) === todayIST), earlier = list.filter((l) => leadDayOf(l) !== todayIST);
  const rows = (ls) => `<div class="lead-rows">${ls.map(leadRow).join("")}</div>`;
  const grouped = S.lf === "nocontact" ? (list.length ? `<p class="pb-hint" style="margin:8px 0 4px">No email or phone found for these yet, so nothing goes to them. Approve one with a LinkedIn profile and it goes to Outreach → LinkedIn; the rest wait until a contact lookup finds an email.</p>${rows(list)}` : "")
    : S.lf !== "active" ? (list.length ? rows(list) : "")
    : `${today.length ? `<h2 class="pub-title lr-group">Today · ${today.length}</h2>${rows(today)}` : ""}
      ${earlier.length ? (S.leadsEarlier || !today.length
        ? `<h2 class="pub-title lr-group">Earlier · ${earlier.length}</h2>${rows(earlier)}`
        : `<button type="button" class="lr-more" data-act="leads-earlier">Show ${earlier.length} earlier ${earlier.length === 1 ? "lead" : "leads"} to review</button>`) : ""}`;
  // Just the list: search box, filters, the lines and page numbers (sir, 21 Nov: no heading, dashboard or counters).
  return `<header class="std-top"><nav class="own-seg" aria-label="Lead status">${status}</nav></header>
  <section class="panel lead-list">
    ${filters}
    ${list.length ? grouped
      : `<p class="pb-empty" style="padding:16px">${!all.length ? "No leads yet. The daily search adds new ones each morning." : { active: "Nothing to review. New leads appear here each morning.", approved: "No approved leads.", rejected: "Nothing rejected.", nocontact: "Every saved lead has an email, a phone or a place on the LinkedIn route." }[S.lf]}</p>`}
  </section>
  <p class="lead-tools-link"><button class="linkish" type="button" data-act="lead-tools">Team tools</button></p>`;
}
// Team tools, on their own page: Gemini's check of new leads, and searching for new companies per offering.
function leadTools(all) {
  const s = svc(S.sel);
  const n = all.filter((l) => (l.review_decision || "active") === "active" && unchecked(l)).length;
  const pick = SERVICES.map((x) => `<button class="fchip" type="button" data-tsvc="${x.id}" aria-pressed="${S.sel === x.id}">${esc(x.name)}</button>`).join("");
  return `<button type="button" class="btn lead-back" data-act="lead-tools-close">‹ Back to the list</button>
  <section class="panel"><div class="panel-b"><h3>Gemini check</h3><p class="note">${n ? `${n} lead${n === 1 ? "" : "s"} not checked by Gemini yet; checked automatically, a few a minute.` : "Every lead has been checked by Gemini."}</p>
    ${n ? '<button class="btn" type="button" data-act="fit-check">Check up to 10 now</button>' : ""}</div></section>
  ${dailyLeadsPanel()}
  <div class="filters"><div class="fgroup"><span class="lbl">Search by hand for</span>${pick}</div></div>
  ${findPanel(s)}`;
}
// The daily lead search (sir, 25 Nov): 5 leads a day against the whole ICP, in 8 countries; Academy is searched by hand.
function dailyLeadsPanel() {
  const d = S.growth.daily_leads;
  if (!d) return "";
  const last = (d.runs || []).map((r) => `<li><b>${esc(r.day)}</b> ${r.state === "done" ? `${r.added} new lead${r.added === 1 ? "" : "s"}${r.found > r.added ? ` (${r.found} found)` : ""}` : r.state === "running" ? "searching…" : esc(r.message || "failed")}</li>`).join("");
  return `<section class="panel"><div class="panel-b"><h3>Daily lead search</h3>
    <p class="note">${d.per_day} new leads a day. The running plays take turns, each searching with its own brief. Gemini then marks which offerings each lead fits. Nothing is emailed until you approve.</p>
    <div class="ag-row"><span><b>${d.enabled ? "On" : "Off"}</b><small>${d.enabled ? `Searches once a day after ${esc(d.time)} (India time)` : "Turn on to search every day"}</small></span>
      <span class="ag-row-btns"><input type="time" id="dl-time" value="${esc(d.time)}" aria-label="Search time (India time)">
      <button class="btn${d.enabled ? "" : " pri"}" type="button" data-act="dl-toggle">${d.enabled ? "Turn off" : "Turn on"}</button>
      <button class="btn" type="button" data-act="dl-run">Search today now</button></span></div>
    ${last ? `<ul class="dl-runs">${last}</ul>` : '<p class="note">No daily search has run yet.</p>'}</div></section>`;
}
const LEAD_PAGE = 20;
// One line per person: photo or initials, name, title and company, the offerings it fits; tapping opens the details.
function leadRow(l) {
  const main = l.lead_type?.main_id;
  const ids = fitsOf(l).sort((a, b) => (b === main) - (a === main));
  const tags = ids.map((id) => svc(id)).filter(Boolean).map((s) => `<span class="lc-svc lr-tag lc-svc-${s.id}${s.id === main ? " lr-main-tag" : ""}" title="${esc(s.id === main ? `Main offering: ${l.lead_type.main}` : s.name)}">${s.code}</span>`).join("");
  const sub = [l.contact_title, l.contact_name ? l.company : ""].filter(Boolean).join(" · ") || [l.city, l.country].filter(Boolean).join(", ");
  // How this person can be reached, at a glance: the ones we have in colour, the ones we don't faded.
  const phone = l.contact_phone || l.phone;
  const ways = [["email", "Email", Boolean(l.email), '<rect x="2.5" y="4.5" width="19" height="15" rx="2.5"/><path d="m3 7 9 6 9-6"/>'],
    ["phone", "Phone", Boolean(phone), '<path d="M6.6 3.5h2.7l1.4 4-2 1.3a11 11 0 0 0 6.5 6.5l1.3-2 4 1.4v2.7a2 2 0 0 1-2.2 2A17 17 0 0 1 4.6 5.7a2 2 0 0 1 2-2.2z"/>'],
    ["linkedin", "LinkedIn", Boolean(l.contact_linkedin), '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 10.5v6M8 7.6v.1M11.5 16.5v-3.4a2.4 2.4 0 0 1 4.8 0v3.4M11.5 10.5v6"/>']];
  const reach = `<span class="lr-reach">${ways.map(([k, label, has, d]) => `<span class="lr-way ${k}${has ? " has" : ""}" title="${label}${has ? "" : ": not found"}" aria-label="${label}${has ? "" : " not found"}"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg></span>`).join("")}${S.pb?.lead_plays?.[String(l.id)] ? "" : `<span class="lr-offers">${ids.map((id) => svc(id)?.code).filter(Boolean).map(esc).join('<i aria-hidden="true">·</i>')}</span>`}</span>`;
  const quick = "";  // decisions are made inside the profile (sir, 26 Nov), not from the list
  // A new lead nobody has opened yet: bold name and a green dot, like an unread chat.
  return `<div class="lr-wrap${quick ? " has-quick" : ""}"><button type="button" class="lead-row${l.new ? " is-new" : ""}" data-lopen="${l.id}" aria-label="Open ${esc(l.contact_name || l.company)}${l.new ? ", new" : ""}">${leadAvatar(l)}
    <span class="lr-main"><b>${esc(l.contact_name || l.company)}${l.new ? '<i class="lr-dot" title="New: not opened yet"></i>' : ""}</b><small>${esc(sub)}</small>${reach}</span><span class="lr-tags">${leadState(l) === "checking" ? `<span class="lr-tag lr-wait" title="The AI has not checked which offering fits yet">Checking fit</span>` : leadState(l) === "linkedin" ? `<span class="lr-tag lr-wait">LinkedIn</span>` : ""}${S.pb?.lead_plays?.[String(l.id)] ? `<span class="pb-pill">${esc(S.pb.lead_plays[String(l.id)])}${(S.pb.lead_play_list?.[String(l.id)] || []).length > 1 ? ` +${S.pb.lead_play_list[String(l.id)].length - 1}` : ""}</span>` : ""}</span><span class="lr-go" aria-hidden="true">›</span></button>${quick}</div>`;
}
// The same lead row anywhere else in the app (sir, 30 Nov: one standard format for a lead, on every screen).
// Tapping it opens the lead in Leads. Takes the full lead when the list has it, else what the caller knows.
function leadRowAnywhere(x) {
  const l = mergedLeads().find((m) => m.id === x.id) || { ...x, contact_name: x.contact_name || x.contact, contact_title: x.contact_title || x.title };
  return leadRow(l).replace(`data-lopen="${l.id}"`, `data-act="px-lead" data-id="${l.id}" data-svc="${esc(l.service || x.service || "")}"`);
}
const leadRowsAnywhere = (list) => list.length ? `<div class="lead-rows">${list.map(leadRowAnywhere).join("")}</div>` : "";
// A target account (sir, 30 Nov): logo, name, the project an ad announced in full (it is what the email opens on),
// where and how it was added, then its status and actions on their own line, so nothing is squeezed or cut off.
const ACC_SRC = { you: "Added by you", agent: "Suggested by the agent", lead: "From a lead", start: "Starting list", ad: "From an ad", news: "From the news" };
function accountRow(a, code, { people = null, open = false, stage = "" } = {}) {
  const logo = mergedLeads().find((l) => (l.company || "").trim().toLowerCase() === a.name.trim().toLowerCase() && /^https:\/\//.test(l.company_logo || ""))?.company_logo;
  const play = (S.pb?.plays || []).find((x) => x.code === code);
  const waiting = a.state === "suggested" ? ["Suggested", "run"] : a.stage === "In Leads" ? ["In Leads", "ok"]
    : play && play.status !== "live" ? [`Not searched · ${play.code} is ${play.status === "draft" ? "a draft" : play.status}`, "warn"] : ["Not found yet", ""];
  const meta = [a.city, ACC_SRC[a.source] || "", people != null ? (people ? `${people} ${people === 1 ? "person" : "people"}` : "") : "", stage].filter(Boolean).join(" · ");
  const top = `${leadAvatar({ company: a.name, company_logo: logo })}<span class="acc-main"><b>${esc(a.name)}</b>${a.note ? `<span class="acc-note">${esc(a.note)}</span>` : ""}${meta ? `<small>${esc(meta)}</small>` : ""}</span>`;
  const btn = (op, label) => `<button type="button" class="pb-link${op === "remove" ? " acc-del" : ""}" data-act="px-acc" data-code="${esc(code)}" data-op="${op}" data-name="${esc(a.name)}" data-busy="…">${label}</button>`;
  return `<div class="acc-row">${open ? `<button type="button" class="acc-top" data-act="na-open" data-name="${esc(a.name)}">${top}<span class="lr-go" aria-hidden="true">›</span></button>` : `<div class="acc-top">${top}</div>`}
    <div class="acc-foot"><span class="px-pill ${waiting[1]}">${esc(waiting[0])}</span><span class="acc-acts">${a.state === "suggested" ? btn("approve", "Approve") : ""}${btn("remove", "Remove")}</span></div></div>`;
}
// Page numbers: first, last, and the pages around the current one.
function leadPager(pages) {
  if (pages < 2) return "";
  const at = S.leadPage, nums = [...new Set([1, at - 1, at, at + 1, pages])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const btn = (n, label = n, extra = "") => `<button type="button" data-lpage="${n}" ${extra}>${label}</button>`;
  const parts = nums.map((n, i) => (i && n - nums[i - 1] > 1 ? '<span class="lp-gap">…</span>' : "") + btn(n, n, n === at ? 'aria-current="page"' : ""));
  return `<nav class="lead-pager" aria-label="Pages">${btn(at - 1, "‹", at === 1 ? "disabled" : 'aria-label="Previous page"')}${parts.join("")}${btn(at + 1, "›", at === pages ? "disabled" : 'aria-label="Next page"')}</nav>`;
}
const ICONS = {
  email: '<path d="M4 6h16v12H4z"/><path d="m4 7 8 6 8-6"/>',
  phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A16 16 0 0 1 4 5a1 1 0 0 1 1-1"/>',
  web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  linkedin: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 10v7M8 7v.01M12 17v-4a2 2 0 0 1 4 0v4M12 10v7"/>',
  instagram: '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5v.01"/>',
  facebook: '<path d="M14 8h3V4h-3a4 4 0 0 0-4 4v3H7v4h3v6h4v-6h3l1-4h-4V8z"/>',
  x: '<path d="M4 4l16 16M20 4 4 20"/>',
};
const icon = (name) => `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
// Photo (else company logo, else initials); a picture that fails to load falls back to the initials.
function leadAvatar(l) {
  const name = l.contact_name && !l.contact_name.includes("*") ? l.contact_name : l.company;
  const initials = esc(name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase());
  const pic = [l.contact_photo, l.company_logo].find((u) => /^https:\/\//.test(u || ""));
  return `<span class="lc-avatar">${pic ? `<img src="${esc(pic)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}<b>${initials}</b></span>`;
}
// A lead's details, kept to the basics (sir, 21 Nov): name, website, LinkedIn / Facebook / X, email and phone, the
// Yes / No per offering, and one action: "Add to email list" with Approve or Reject.
// One conversation per person (sir, 29 Nov): what we sent, what they replied, calls, in time order; where it stands.
const THREAD_STAGES = [["new", "New"], ["engaged", "Engaged"], ["meeting", "Meeting"], ["proposal", "Proposal"], ["negotiation", "Negotiation"], ["won", "Won"], ["lost", "Lost"]];
function leadThread(l) {
  const th = S.pb?.threads?.[String(l.id)];
  const when = (at) => { const d = new Date(String(at || "").replace(" ", "T")); return isNaN(d) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) + ", " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }); };
  const msg = (x) => x.kind === "out"
    ? `<li class="th-msg out"><div class="th-meta"><b>${esc(x.who)}</b><span>${esc(x.label || "Email")} · ${esc(when(x.at))}</span><span class="th-pill ${x.state === "Sent" ? "ok" : x.state === "Rejected" ? "" : "run"}">${esc(x.state)}</span></div><p class="th-subj">${esc(x.title)}</p><p class="th-text">${esc(x.text)}</p></li>`
    : x.kind === "in" || x.kind === "bounce"
      ? `<li class="th-msg in${x.kind === "bounce" ? " bounce" : ""}"><div class="th-meta"><b>${esc(x.kind === "bounce" ? "Mail server" : l.contact_name || l.company)}</b><span>${x.kind === "bounce" ? "Not delivered" : "Replied"} · ${esc(when(x.at))}</span><span class="th-pill ${x.sort === "positive" ? "ok" : ["not_interested", "unsubscribe", "bounce"].includes(x.sort) ? "bad" : "warn"}">${esc(x.label)}</span></div><p class="th-text">${esc(x.text)}</p>${x.to ? `<p class="th-to">To ${esc(x.to)}${x.answered_at ? ` · answered ${esc(when(x.answered_at))}` : x.sort === "positive" ? " · not answered yet" : ""}</p>` : ""}</li>`
      : `<li class="th-msg note"><div class="th-meta"><b>${esc(x.channel)}</b><span>${esc(x.label)} · ${esc(when(x.at))}</span></div></li>`;
  const stage = th?.stage || "new";
  return `<section class="th"><div class="th-head"><span class="th-k">Conversation</span><b class="th-status">${esc(th?.status || "Not contacted")}</b><small>${esc(th?.next || "Approve the lead to start.")}</small></div>
    ${th?.items?.length ? `<ol class="th-list">${th.items.map(msg).join("")}</ol>` : ""}
    <div class="th-stage"><span class="th-k">Stage</span><div class="th-chips">${THREAD_STAGES.map(([id, label]) => `<button type="button" class="th-chip${stage === id ? " on" : ""}" data-act="lead-stage" data-id="${l.id}" data-svc="${esc(l.service)}" data-stage="${id}" aria-pressed="${stage === id}">${label}</button>`).join("")}</div>
    <small>A positive reply sets Engaged and a "no" sets Lost on their own; set the rest when it happens.</small></div></section>`;
}
function leadCard(l) {
  const web = /^https?:\/\//.test(l.website || "") ? l.website : "";
  const https = (u) => /^https:\/\//.test(u || "") ? u : "";
  const short = (u) => u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
  const link = (href, text) => `<a href="${esc(href)}" ${href.startsWith("http") ? 'target="_blank" rel="noopener noreferrer"' : ""}>${esc(text)}${href.startsWith("http") ? " ↗" : ""}</a>`;
  const row = (name, label, value) => value ? `<div class="lc-row"><span><i class="lc-ri ${name}">${icon(name)}</i>${label}</span><div class="lc-val">${value}</div></div>` : "";
  const phone = l.contact_phone || l.phone;
  // Offering tags: the offerings this lead fits (one list for all offerings, sir 21 Nov).
  const offers = fitsOf(l).map((id) => svc(id)).filter(Boolean)
    .map((s) => `<span class="lc-svc lc-svc-${s.id}">${esc(s.name)}</span>`).join("") || '<span class="lc-svc lc-svc-none">No offering fits</span>';
  const decision = emailDecision(l), leadPlay = S.pb?.lead_plays?.[String(l.id)], fd = S.pb?.first_drafts?.[String(l.id)];
  const decide = l.person ? `<div class="lc-decide2">
    <div class="pb-btns"><button type="button" class="pb-btn${decision === "rejected" ? " on-reject" : ""}" data-email="rejected" data-person="${esc(l.person)}" aria-pressed="${decision === "rejected"}">Reject</button>
    <button type="button" class="pb-btn pri" data-email="approved" data-person="${esc(l.person)}" aria-pressed="${decision === "approved"}">${decision === "approved" ? "Approved" : "Approve"}</button></div>
    <small>${decision === "approved" ? (l.email || l.contact_phone || l.phone || l.contact_linkedin ? (l.email && fd?.state === "drafted" ? `Approved. The first email with ${esc(leadPlay || "its play")}'s offer is drafted and waiting in To approve.` : l.email && leadPlay && S.pb?.agent_ready ? `Approved. The agent is drafting the first email with ${esc(leadPlay)}'s offer.` : `Approved: they go to Outreach → ${l.email ? "Email" : (l.contact_phone || l.phone) ? "Phone" : "LinkedIn"}.`) : "Approved. No email, phone or LinkedIn profile yet, so it waits until a contact is found.") : decision === "rejected" ? "Rejected. Tap Approve to change it." : (leadPlay && l.email ? `Approving drafts the first email with ${esc(leadPlay)}'s offer today.` : "Approve to start reaching out to them.")}</small></div>` : "";
  const play = S.pb?.lead_plays?.[String(l.id)];
  return `<article class="lead-card">
    <header class="lc-person">${leadAvatar(l)}<div>
      <b>${esc(l.contact_name || "Contact not found")}</b>${l.contact_title ? `<small>${esc(l.contact_title)}</small>` : ""}
      <span class="lc-company">${esc(l.company)}</span>
      <small>${esc([l.city, l.country].filter(Boolean).join(", ") || "Location unknown")}${play ? ` · Play ${esc(play)}` : (S.pb?.choosing || []).includes(l.id) ? " · Playbook choosing" : ""}</small></div></header>
    ${decide}
    ${String(l.source_id || "").startsWith("post/") ? `<p class="lc-why">${esc(l.match_reason || "")}${/^https:\/\//.test(l.source_url || "") ? ` <a href="${esc(l.source_url)}" target="_blank" rel="noopener noreferrer">See it ↗</a>` : ""}</p>` : ""}
    ${pxLeadPlays(l)}
    ${leadThread(l)}
    <div class="lc-body">
      ${row("email", "Email", l.email && link(`mailto:${encodeURIComponent(l.email)}`, l.email))}
      ${row("phone", "Phone", phone && `${link(`tel:${encodeURIComponent(phone)}`, phone)}${l.contact_phone ? "" : "<small>Company line</small>"}`)}
      ${row("web", "Website", web && link(web, short(web)))}
      ${row("linkedin", "LinkedIn", [https(l.contact_linkedin) && link(l.contact_linkedin, l.contact_name ? `${l.contact_name.split(" ")[0]}'s profile` : "Profile"), https(l.company_linkedin) && link(l.company_linkedin, "Company page")].filter(Boolean).join(" · "))}
      ${row("facebook", "Facebook", https(l.company_facebook) && link(l.company_facebook, short(l.company_facebook)))}
      ${row("x", "X", https(l.company_twitter) && link(l.company_twitter, short(l.company_twitter)))}
    </div>
  </article>`;
}

/* ---------- content ---------- */
const CONTENT_STEPS = [
  ["plan", "Plan", "Choose a topic, channel and brief."],
  ["generate", "Generate", "Prepare the caption and graphic card."],
  ["review", "Review / edit", "Check the caption and graphic together."],
  ["approve", "Approve", "Approve the reviewed draft."],
  ["schedule", "Schedule", "Set a publishing reminder."],
  ["publish", "Publish", "Publish manually on your company account."],
  ["track", "Track result", "Save the post link and observed results."],
];
const contentMeta = (id) => S.growth.content_workflow?.find((m) => m.item_id === id) || {};
const contentGraphic = (i) => { try { return i && contentMeta(i.id).graphic ? JSON.parse(contentMeta(i.id).graphic) : {}; } catch { return {}; } };
function contentStage(i) {
  const m = contentMeta(i.id);
  if (i.state === "done") return "track";
  if (i.state === "rejected") return "rejected";
  if (i.state === "approved") return m.scheduled_at && new Date(m.scheduled_at) <= new Date() ? "publish" : "schedule";
  if (!i.body.trim()) return "plan"; // Plan and Generate are two steps on the same caption-less posts.
  return m.reviewed ? "approve" : "review";
}
const contentTime = (value) => value ? new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }) + " IST" : "Not scheduled";
function contentCard(i) {
  const m = contentMeta(i.id), stage = contentStage(i), social = SOCIAL.includes(i.channel);
  const btn = (action, text, primary = false) => `<button class="btn${primary ? " pri" : ""}" type="button" data-item="${action}" data-id="${i.id}">${text}</button>`;
  let actions = "";
  if (i.state === "pending") {
    if (social) actions += btn("generate-content", i.body ? "Regenerate with AI" : "Generate caption + card", !i.body);
    actions += btn("edit", i.body ? "Edit caption / plan" : "Write caption manually");
    if (i.body) actions += m.reviewed ? btn("approve", "Approve draft", true) : btn("review-content", "Mark reviewed", true);
    actions += btn("reject", "Reject");
  } else if (i.state === "approved") {
    if (i.channel === "Facebook" && S.growth.facebook?.configured) actions += btn("facebook-publish", m.publish_state === "failed" ? "Try publishing to Facebook again" : "Publish to Facebook Page", true);
    actions += btn("schedule-content", m.scheduled_at ? "Change reminder" : "Set publishing reminder", !(i.channel === "Facebook" && S.growth.facebook?.configured));
    if (m.scheduled_at) actions += btn("unschedule-content", "Remove reminder");
    actions += btn("record-post", "Record published post") + btn("edit", "Edit / return to review");
  } else if (i.state === "done") actions += btn("content-results", "Update results", true);
  else actions += btn("reopen", "Reopen for review");
  if (i.body) actions += btn("copy", "Copy caption") + btn("download", "Download text");
  if (social && i.body) actions += btn("graphic-png", "Download graphic PNG") + `<a class="btn" href="/api/growth/graphics/${i.id}.svg?revision=${i.revision}" download="voxel1-${i.id}.svg">Editable SVG</a>`;
  const url = safeUrl(m.posted_url);
  return `<article class="content-card"><div class="content-card-head"><div>${chanCell(i.channel)}<h3>${esc(i.title)}</h3><span class="note">${esc(i.label || "Purpose not set")}${i.owner ? " · " + esc(i.owner) : ""}</span></div>${stHtml(stage === "track" ? "done" : "you", i.state === "done" ? "Published · recorded manually" : i.state === "rejected" ? "Rejected" : CONTENT_STEPS.find(([k]) => k === stage)?.[1] || stage)}</div>
    ${m.brief ? `<p class="content-brief"><b>Plan:</b> ${esc(m.brief)}</p>` : ""}
    <div class="content-preview"><div><span class="lbl">Caption</span><div class="draft">${esc(i.body || "No caption yet. Generate a draft or write one manually.")}</div></div>${social && i.body ? `<figure><img loading="lazy" width="320" height="320" src="/api/growth/graphics/${i.id}.svg?revision=${i.revision}" alt="Graphic card for ${esc(i.title)}"><figcaption class="note">${contentMeta(i.id).graphic ? "Card uses its saved headline and points." : "Card uses the title and the caption's first sentences."} Website colours; official logo not yet supplied.</figcaption></figure>` : ""}</div>
    ${i.state === "approved" ? `<p class="note">${m.scheduled_at ? "Publishing reminder: " + esc(contentTime(m.scheduled_at)) + "." : "Approved and ready to schedule."} ${i.channel === "Facebook" ? (S.growth.facebook?.configured ? "Publishing to the Facebook Page happens only when you press Publish." : "Facebook Page not connected: publish manually, or add the Facebook settings to the server.") : "Publish manually; only the Facebook Page is connectable so far."}</p>` : ""}
    ${m.publish_state === "failed" || m.publish_state === "uncertain" || m.publish_state === "sending" ? `<p class="note warn-note">${m.publish_state === "failed" ? "Last Facebook attempt failed: " + esc(m.publish_error) : m.publish_state === "uncertain" ? esc(m.publish_error || "The last Facebook attempt had no clear answer.") + " Check the Page before trying again." : "A Facebook attempt is in progress or was interrupted. Check the Page before trying again."}</p>` : ""}
    ${i.state === "done" ? `<div class="content-result">${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open published post ↗</a>` : '<span class="note">No published post link recorded.</span>'}${m.published_at ? `<p class="note">Recorded ${esc(contentTime(m.published_at))}</p>` : ""}${m.result_notes ? `<p class="draft">${esc(m.result_notes)}</p>` : '<p class="note">Add observed results. Platform analytics are not connected.</p>'}</div>` : ""}
    <div class="actions">${actions}</div></article>`;
}
/* ---------- demo content ideas (browser only; Gemini replaces this later) ---------- */
const DEMO_PLATFORMS = ["Facebook", "Instagram", "All"];
// A fifth entry (slide headline + point after the cover) makes the idea a carousel; without it the idea is a single image.
const DEMO_IDEAS = {
  bim: [
    ["Clash detection before site work", "Every clash we catch in the model is one less change on site. Here is how coordinated BIM saves days of rework on a typical project.", "Facebook", "16:00"],
    ["LOD 300 vs LOD 400 in plain words", "LOD 300 shows what goes where. LOD 400 shows how it gets built. A quick guide to choosing the right level for your project stage.", "Instagram", "12:30",
      [["LOD 300", "What goes where: size, shape and location."], ["LOD 400", "How it gets built: fabrication and assembly detail."], ["Which one?", "Design stage needs 300. Fabrication needs 400."]]],
    ["Scan-to-BIM for renovation projects", "Working on an existing building? A point cloud turned into a Revit model gives your team accurate as-built dimensions before design starts.", "All", "11:00",
      [["1 · Scan", "Laser scan the existing building."], ["2 · Point cloud", "Millions of points, exact to the millimetre."], ["3 · Revit model", "Walls, floors and services rebuilt in BIM."]]],
    ["What a BIM coordinator does each week", "Model checks, clash reports, coordination meetings and updated sheets. A look at the weekly routine that keeps design teams aligned.", "Facebook", "17:30",
      [["Model checks", "Every discipline's model, reviewed."], ["Clash reports", "Conflicts found and assigned."], ["Coordination meeting", "Teams agree the fixes."]]],
    ["MEP coordination in tight ceilings", "Ducts, pipes and cable trays all want the same ceiling space. Coordinated MEP models settle it before anything is installed.", "Instagram", "18:00"],
    ["Quantity take-off from the model", "When the model is right, quantities come straight from it. Faster estimates and fewer surprises at tender stage.", "All", "10:30",
      [["Model", "One accurate, coordinated model."], ["Quantities", "Counts and areas taken straight from it."], ["Estimate", "Faster pricing, fewer surprises."]]],
    ["Shop drawings from coordinated models", "Fabrication-ready drawings produced from the same coordinated model, so what is made matches what was approved.", "Facebook", "15:00"],
  ],
  training: [
    ["Revit basics in 5 days", "New to Revit? Our short course takes you from first wall to printed sheet in five practical sessions.", "Instagram", "19:00",
      [["Days 1–2", "Walls, floors, doors and windows."], ["Days 3–4", "Views, sections and annotation."], ["Day 5", "Sheets ready to print and share."]]],
    ["Why BIM skills get you hired", "Firms everywhere are asking for BIM experience. A short look at the roles that ask for Revit and Navisworks today.", "All", "18:30"],
    ["Navisworks clash check walkthrough", "See how a clash test is set up, run and reported, step by step, in this week's training tip.", "Facebook", "17:00",
      [["1 · Append", "Bring in every discipline's model."], ["2 · Run test", "Set rules and run Clash Detective."], ["3 · Report", "Share the clashes with the team."]]],
    ["From student to BIM modeller", "What our trainees learn in their first month and the projects they practise on.", "Instagram", "20:00"],
    ["Weekend batch now open", "Working during the week? Our weekend BIM batch fits around your job. Ask us for the schedule.", "All", "11:30"],
  ],
};
// Slides after the cover; an idea switched to carousel without its own slides gets them from its text.
function demoSlides(i) {
  if (i.format !== "carousel") return [];
  if (i.slides?.length) return i.slides;
  const parts = (i.caption || i.text).split(/(?<=[.!?])\s+/).filter(Boolean);
  return [["Why it matters", parts[0] || i.title], ["How we help", parts[1] || "Coordinated BIM from our team."], ["Talk to us", "Message VOXEL1 to get started."]];
}
const demoFormatLabel = (i) => i.format === "carousel" ? `Carousel · ${demoSlides(i).length + 1} slides` : "Single image";
const DEMO_KEY = "voxel1-demo-ideas";
// One post per day: each offering holds at most today's single idea; a new day starts empty.
function demoIdeas(service) {
  if (!S.demo) { try { S.demo = JSON.parse(localStorage.getItem(DEMO_KEY)) || {}; } catch { S.demo = {}; } }
  const day = istDay();
  return (S.demo[service] = (S.demo[service] || []).filter((i) => i.day === day).slice(0, 1));
}
function saveDemo() { try { localStorage.setItem(DEMO_KEY, JSON.stringify(S.demo)); } catch { /* demo still works for this visit */ } }
function refreshDemoIdeas(service) {
  const current = demoIdeas(service)[0];
  if (current?.approved) return;
  const bank = (DEMO_IDEAS[service] || DEMO_IDEAS.bim).filter(([t]) => t !== current?.title);
  const [title, text, platform, time, slides] = bank[Math.floor(Math.random() * bank.length)];
  S.demo[service] = [{ id: Date.now(), day: istDay(), title, text, platform, time, format: slides ? "carousel" : "single", slides: slides || [], approved: false, manual: false }];
  saveDemo();
}
// Approved cards collapse to their title; "View / edit" opens them again.
const demoOpenKey = (stage, i) => `${stage}:${i.id}`;
function demoCompact(stage, i, badge, undo) {
  const btn = (act, label) => `<button class="btn" type="button" data-act="${act}" data-demo="${i.id}" data-stage-key="${stage}">${label}</button>`;
  return `<article class="content-card demo-idea demo-compact"><div class="demo-compact-row"><div class="demo-compact-t"><h3>${esc(i.title)}</h3><span class="note">${esc(i.time)} IST · ${esc(demoPlatforms(i).join(" + "))} · ${demoFormatLabel(i)}</span></div><span class="badge ok">${badge}</span></div>
    <div class="actions">${btn("demo-expand", "View / edit")}${undo}</div></article>`;
}
const demoHideBtn = (stage, i) => `<button class="btn" type="button" data-act="demo-expand" data-demo="${i.id}" data-stage-key="${stage}">Hide details</button>`;
function demoIdeasPanel(s) {
  const list = demoIdeas(s.id);
  const btn = (act, label, id, pri = false) => `<button class="btn${pri ? " pri" : ""}" type="button" data-act="${act}"${id ? ` data-demo="${id}"` : ""}>${label}</button>`;
  const card = (i) => i.approved && !S.demoOpen?.[demoOpenKey("ideas", i)] ? demoCompact("ideas", i, "Approved", btn("demo-unapprove", "Undo approval", i.id)) : `<article class="content-card demo-idea"><div class="content-card-head"><div><span class="lbl">${esc(i.time)} IST · ${i.manual ? "Written by you" : "Suggested (demo)"}</span><h3>${esc(i.title)}</h3><span class="demo-platforms">${(i.platform === "All" ? ["Facebook", "Instagram"] : [i.platform]).map((p) => chanCell(p)).join("")}</span></div><span class="badge ${i.approved ? "ok" : "warn"}">${i.approved ? "Approved" : "Needs approval"}</span></div>
    ${demoFormatChip(i)}<p class="content-brief">${esc(i.text)}</p>
    ${i.format === "carousel" ? `<ol class="demo-slide-list"><li><b>Cover:</b> ${esc(i.title)}</li>${demoSlides(i).map(([h, b]) => `<li><b>${esc(h)}:</b> ${esc(b)}</li>`).join("")}</ol>` : ""}
    <div class="actions">${i.approved ? btn("demo-unapprove", "Undo approval", i.id) : btn("demo-approve", "Approve", i.id, true)}${btn("demo-edit", "Edit", i.id)}${btn("demo-remove", "Remove", i.id)}${i.approved ? demoHideBtn("ideas", i) : ""}</div></article>`;
  const chosen = list.some((i) => i.approved);
  return `<div class="demo-ideas"><p class="note demo-banner"><b>Demo mode · one post per day.</b> Today's idea is a sample stored only in this browser. Later Gemini will write it automatically. Nothing is published.</p>
    ${chosen ? '<p class="note">Today\'s post is chosen. Undo approval to pick a different idea.</p>' : `<div class="actions">${btn("demo-refresh", list.length ? "↻ Another idea" : "↻ Get today's idea", null, true)}${btn("demo-add", list.length ? "Write my own instead" : "+ Write my own idea")}</div>`}
    <div class="content-list">${list.length ? list.map(card).join("") : '<div class="content-empty"><h3>No idea for today yet</h3><p>Get today\'s idea, or write your own.</p></div>'}</div></div>`;
}
// Demo graphic drawn in the browser from the caption and the user's instructions; Gemini replaces this later.
const DEMO_PALETTES = { blue: ["#0B2545", "#13315C", "#8DA9C4"], green: ["#1B4332", "#2D6A4F", "#95D5B2"], orange: ["#7F3B08", "#B35806", "#FDB863"], red: ["#641220", "#85182A", "#E5989B"], purple: ["#3C096C", "#5A189A", "#C77DFF"], dark: ["#111418", "#262B33", "#9AA5B1"], light: ["#F4F1EA", "#E3DCCB", "#0B2545"] };
function demoGraphic(idea, slide = 0) {
  const hint = (idea.imgPrompt || "").toLowerCase();
  const names = Object.keys(DEMO_PALETTES);
  const seed = (idea.imgSeed || 0) + slide * 5;
  const slides = demoSlides(idea), total = slides.length + 1;
  // Every slide of one carousel shares the cover's palette.
  const [bg, mid, accent] = DEMO_PALETTES[names.find((n) => hint.includes(n)) || names[(idea.imgSeed || 0) % names.length]];
  const ink = bg === DEMO_PALETTES.light[0] ? "#0B2545" : "#FFFFFF";
  const minimal = hint.includes("minimal") || hint.includes("simple");
  const layout = hint.includes("circle") ? 2 : hint.includes("grid") || hint.includes("blueprint") ? 0 : hint.includes("building") || hint.includes("tower") ? 1 : seed % 3;
  const x = (v) => String(v).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const wrap = (text, width) => text.split(/\s+/).reduce((lines, w) => { const last = lines[lines.length - 1]; if (last && (last + " " + w).length <= width) lines[lines.length - 1] = last + " " + w; else lines.push(w); return lines; }, []);
  // The seed varies density and an accent block even when the instructions fix colour and layout.
  let art = `<rect x="${600 + (seed * 83) % 300}" y="${120 + (seed * 131) % 300}" width="${120 + (seed * 47) % 140}" height="${120 + (seed * 47) % 140}" fill="${accent}" fill-opacity=".3" transform="rotate(${(seed * 15) % 45} 800 300)"/>`;
  const n = (minimal ? 3 : 7) + seed % 4;
  if (layout === 0) for (let i = 1; i <= n * 2; i++) art += `<line x1="${i * 1080 / (n * 2 + 1)}" y1="0" x2="${i * 1080 / (n * 2 + 1)}" y2="1080" stroke="${accent}" stroke-opacity=".18"/><line x1="0" y1="${i * 1080 / (n * 2 + 1)}" x2="1080" y2="${i * 1080 / (n * 2 + 1)}" stroke="${accent}" stroke-opacity=".18"/>`;
  if (layout === 1) for (let i = 0; i < n; i++) { const w = 70 + ((seed + i * 37) % 60), h = 160 + ((seed * 7 + i * 53) % 260); art += `<rect x="${560 + i * 56}" y="${1000 - h}" width="${w}" height="${h}" fill="${i % 2 ? mid : accent}" fill-opacity="${i % 2 ? 1 : .55}"/>`; }
  if (layout === 2) for (let i = 0; i < n; i++) art += `<circle cx="${780 + ((seed + i * 61) % 240)}" cy="${640 + ((seed * 3 + i * 47) % 360)}" r="${40 + ((i * 29 + seed) % 120)}" fill="${i % 2 ? accent : mid}" fill-opacity=".45"/>`;
  const [headText, subText] = slide ? slides[slide - 1] : [idea.title, (idea.caption || idea.text).split(/(?<=[.!?])\s/)[0]];
  const head = wrap(headText, 18).slice(0, 4);
  const sub = wrap(subText, 38).slice(0, 3);
  const pager = total > 1 ? `<text x="1000" y="1000" text-anchor="end" font-family="Segoe UI,Arial,sans-serif" font-size="30" fill="${ink}" fill-opacity=".7">${slide + 1}/${total}${slide === 0 ? "  →" : ""}</text>` : "";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1080" viewBox="0 0 1080 1080"><rect width="1080" height="1080" fill="${bg}"/>${art}<rect x="80" y="90" width="90" height="10" fill="${accent}"/>
    <text font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="76" fill="${ink}">${head.map((l, i) => `<tspan x="80" y="${210 + i * 92}">${x(l)}</tspan>`).join("")}</text>
    <text font-family="Segoe UI,Arial,sans-serif" font-size="34" fill="${ink}" fill-opacity=".8">${sub.map((l, i) => `<tspan x="80" y="${260 + head.length * 92 + i * 46}">${x(l)}</tspan>`).join("")}</text>
    <text x="80" y="1000" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="34" letter-spacing="6" fill="${ink}">VOXEL1</text>${pager}</svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}
// Swipeable row of the post's images: one for a single image, cover + slides for a carousel.
const demoSlideStrip = (i) => `<div class="demo-slides${i.format === "carousel" ? " is-carousel" : ""}">${Array.from({ length: demoSlides(i).length + 1 }, (_, n) => `<img src="${demoGraphic(i, n)}" alt="${esc(i.title)}, slide ${n + 1}">`).join("")}</div>`;
const demoFormatChip = (i) => `<span class="demo-format">${i.format === "carousel" ? "▤" : "▢"} ${demoFormatLabel(i)}</span>`;
function demoCreativePanel(s) {
  const list = demoIdeas(s.id).filter((i) => i.approved);
  const btn = (act, label, id, pri = false) => `<button class="btn${pri ? " pri" : ""}" type="button" data-act="${act}" data-demo="${id}">${label}</button>`;
  const card = (i) => i.finalApproved && !S.demoOpen?.[demoOpenKey("graphics", i)] ? demoCompact("graphics", i, "Final approved", btn("demo-unfinal", "Undo final approval", i.id)) : `<article class="content-card demo-idea"><div class="content-card-head"><div><span class="lbl">${esc(i.time)} IST</span><h3>${esc(i.title)}</h3><span class="demo-platforms">${(i.platform === "All" ? ["Facebook", "Instagram"] : [i.platform]).map((p) => chanCell(p)).join("")}</span></div><span class="badge ${i.finalApproved ? "ok" : "warn"}">${i.finalApproved ? "Final approved" : "Needs final approval"}</span></div>
    <div class="content-preview demo-creative"><div><span class="lbl">Caption</span><div class="draft">${esc(i.caption || i.text)}</div></div>
      <figure>${demoFormatChip(i)}${demoSlideStrip(i)}</figure></div>
    <div class="actions">${i.finalApproved ? btn("demo-unfinal", "Undo approval", i.id) : btn("demo-final", "Approve", i.id, true)}${btn("demo-prompt", "Change prompt", i.id)}${btn("demo-image", "↻ Refresh", i.id)}${i.finalApproved ? demoHideBtn("graphics", i) : ""}</div></article>`;
  return `<div class="demo-ideas"><p class="note demo-banner"><b>Demo mode.</b> Today's approved idea appears here. The image is a sample drawn in this browser; later Gemini will write the caption and draw the image from your instructions.</p>
    <div class="content-list">${list.length ? list.map(card).join("") : '<div class="content-empty"><h3>No approved ideas yet</h3><p>Approve an idea in Content ideas and it will show up here with its caption and image.</p></div>'}</div></div>`;
}
const istNow = () => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
const istDay = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
const toMin = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
const addMin = (t, m) => { const v = Math.min(toMin(t) + m, 23 * 60 + 59); return `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`; };
// A late first approval moves today's whole rhythm by the delay; tomorrow starts from the saved rhythm again.
function demoShift(service) {
  demoIdeas(service);
  const sh = S.demo.__shift?.[service];
  return sh && sh.day === istDay() ? sh : null;
}
function recordDemoShift(service) {
  if (demoShift(service)) return demoShift(service).minutes;
  const minutes = Math.max(0, toMin(istNow()) - toMin(contentRhythmConfig(service).ideas));
  (S.demo.__shift ||= {})[service] = { day: istDay(), minutes, at: istNow() };
  return minutes;
}
const demoPlatforms = (i) => i.platform === "All" ? ["Facebook", "Instagram"] : [i.platform];
function demoPublishPanel(s) {
  const list = demoIdeas(s.id).filter((i) => i.finalApproved);
  const now = istNow();
  const btn = (act, label, id, pri = false) => `<button class="btn${pri ? " pri" : ""}" type="button" data-act="${act}" data-demo="${id}">${label}</button>`;
  const card = (i) => {
    const state = i.publishedAt ? `Published ${esc(i.publishedAt)} IST (demo)` : i.time <= now ? "Due now" : `Scheduled ${esc(i.time)} IST`;
    return `<article class="content-card demo-idea"><div class="content-card-head"><div><span class="lbl">${esc(i.time)} IST</span><h3>${esc(i.title)}</h3><span class="demo-platforms">${demoPlatforms(i).map((p) => chanCell(p)).join("")}</span></div><span class="badge ${i.publishedAt ? "ok" : "warn"}">${state}</span></div>
      <div class="demo-post-row">${demoPlatforms(i).map((p) => `<div class="demo-post"><div class="demo-post-h">${chanCell(p)}<span class="note">${i.publishedAt ? "Posted " + esc(i.publishedAt) : "Will post at " + esc(i.time)}</span></div>${demoSlideStrip(i)}<p>${esc(i.caption || i.text)}</p></div>`).join("")}</div>
      <div class="actions">${i.publishedAt ? btn("demo-unpublish", "Undo publish", i.id) : btn("demo-publish", "Publish now", i.id, true) + btn("demo-schedule", "Change time or platform", i.id)}</div></article>`;
  };
  return `<div class="demo-ideas"><p class="note demo-banner"><b>Demo mode.</b> Posts with final approval appear here with their platform and time. Publish now only marks the post as published in this browser; nothing goes to Facebook or Instagram.</p>
    <div class="content-list">${list.length ? list.map(card).join("") : '<div class="content-empty"><h3>Nothing to publish yet</h3><p>Approve a caption and image in Caption and graphic and the post will be scheduled here.</p></div>'}</div></div>`;
}
function demoScheduleEditor(idea) {
  openEditor({
    title: "Change time or platform",
    help: "Demo only: saved in this browser.",
    fields: [
      { name: "platform", label: "Platform", type: "select", options: DEMO_PLATFORMS.map((p) => [p, p === "All" ? "All (Facebook + Instagram)" : p]), value: idea.platform, required: true },
      { name: "time", label: "Publish time (IST)", type: "time", value: idea.time, required: true },
    ],
    submitLabel: "Save schedule",
    submit: async (v) => { Object.assign(idea, v); saveDemo(); },
  });
}
// One prompt dialog for both the caption and the image.
function demoPromptEditor(idea) {
  openEditor({
    title: "Change prompt",
    help: "Edit the caption and tell the AI how the image should look. Demo: colour words (blue, green, orange, red, purple, dark, light) and shapes (grid, blueprint, building, circle, minimal) change the sample image.",
    fields: [
      { name: "caption", label: "Caption", type: "textarea", rows: 5, max: 2200, value: idea.caption || idea.text, required: true },
      ...(idea.format === "carousel" ? [{ name: "slides", label: "Slides after the cover (one per line: Headline: point)", type: "textarea", rows: 4, max: 1500, value: demoSlides(idea).map(([h, b]) => `${h}: ${b}`).join("\n"), required: true }] : []),
      { name: "imgPrompt", label: "Image prompt", type: "textarea", rows: 3, max: 1000, value: idea.imgPrompt || "", optional: true },
    ],
    submitLabel: "Save and update",
    submit: async (v) => {
      if (v.imgPrompt !== (idea.imgPrompt || "")) idea.imgSeed = (idea.imgSeed || 0) + 1;
      if ("slides" in v) {
        // A carousel keeps 2–3 slides after the cover, so 3–4 images in all.
        const slides = v.slides.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const at = l.indexOf(":"); return at > 0 ? [l.slice(0, at).trim(), l.slice(at + 1).trim()] : [l, ""]; });
        if (slides.length < 2 || slides.length > 3) throw new Error("A carousel needs 2 or 3 slides after the cover (3–4 images in all).");
        v.slides = slides;
      }
      Object.assign(idea, v, { finalApproved: false });
      saveDemo();
    },
  });
}
function demoIdeaEditor(s, existing = null) {
  openEditor({
    title: existing ? "Edit idea" : "Write today's idea",
    help: "Demo only: saved in this browser, not on the server.",
    fields: [
      { name: "title", label: "Idea title", value: existing?.title || "", required: true, max: 100, full: true },
      { name: "text", label: "What the post says", type: "textarea", rows: 4, max: 2000, value: existing?.text || "", required: true },
      { name: "format", label: "Post type", type: "select", options: [["single", "Single image"], ["carousel", "Carousel (3–4 slides)"]], value: existing?.format || "single", required: true },
      { name: "platform", label: "Platform", type: "select", options: DEMO_PLATFORMS.map((p) => [p, p === "All" ? "All (Facebook + Instagram)" : p]), value: existing?.platform || "Facebook", required: true },
      { name: "time", label: "Publish time (IST)", type: "time", value: existing?.time || contentRhythmConfig(s.id).publish, required: true },
    ],
    submitLabel: existing ? "Save idea" : "Use this idea",
    submit: async (v) => {
      if (existing) Object.assign(existing, v, { approved: false });
      else S.demo[s.id] = [{ id: Date.now(), day: istDay(), ...v, approved: false, manual: true }];
      saveDemo();
    },
  });
}

const contentRhythmPost = (id) => S.growth.content_rhythm?.posts?.find((p) => p.item_id === id);
const contentRhythmConfig = (service) => S.growth.content_rhythm?.config?.find((c) => c.service === service) || {ideas:"09:00", graphics:"10:00", publish:"16:00", results:"17:00", revision:0};
function contentDecisionCard(i) {
  const r = contentRhythmPost(i.id), m = contentMeta(i.id);
  if (!r) return contentCard(i);
  const btn = (a,t,pri=false) => `<button class="btn${pri ? " pri" : ""}" data-item="${a}" data-id="${i.id}" ${paused(i.service) ? "disabled" : ""}>${t}</button>`;
  const ready = r.idea_approved && r.preparation === "ready" && i.body.trim();
  const status = i.state === "done" ? "Published" : i.state === "approved" ? (i.channel === "Facebook" && S.growth.content_rhythm?.delivery_enabled ? "Scheduled for Facebook" : "Approved · awaiting delivery") : i.state === "rejected" ? "Rejected" : !r.idea_approved ? "Approve idea" : ready ? "Approve final graphic" : r.preparation === "failed" ? "Needs attention" : "Preparing caption and graphic";
  let actions = "";
  if (i.state === "pending") {
    if (!r.idea_approved) actions += btn("approve-idea","Approve idea",true);
    else if (ready) actions += btn("approve-final","Approve caption + graphic",true);
    actions += btn("edit","Request changes") + btn("reject","Reject");
  } else if (i.state === "approved") {
    if (["failed","uncertain","sending"].includes(m.publish_state)) actions += btn("retry-publishing","Retry Facebook publishing",true);
    actions += btn("edit","Request changes");
  }
  else if (i.state === "rejected") actions += btn("reopen","Reopen idea");
  else actions += btn("content-results","Update results");
  return `<article class="content-card"><div class="content-card-head"><div><span class="lbl">${esc(fmtWhen(i))} IST</span><h3>${esc(i.title)}</h3>${chanCell(i.channel)}</div><span class="badge ${i.state === "pending" ? "warn" : "cold"}">${status}</span></div><p class="content-brief">${esc(m.brief)}</p>
    <div class="content-approval-pair"><span class="${r.idea_approved ? "approved" : ""}">1 · Idea approval</span><span class="${["approved","done"].includes(i.state) ? "approved" : ""}">2 · Final caption + graphic approval</span></div>
    ${ready || ["approved","done"].includes(i.state) ? `<div class="content-preview"><div><span class="lbl">Caption</span><div class="draft">${esc(i.body)}</div></div><figure><img width="320" height="320" loading="lazy" src="/api/growth/graphics/${i.id}.${r.custom_graphic ? "png" : "svg"}?revision=${i.revision}" alt="Graphic for ${esc(i.title)}"><figcaption class="note">${r.custom_graphic ? "Custom AI-generated graphic. Request changes to revise the caption or creative brief and generate a new image." : "Template graphic. Enable custom image generation to prepare original artwork."}</figcaption></figure></div>` : r.idea_approved ? '<p class="note">The assistant prepares the approved idea while the server is running. This page refreshes automatically.</p>' : ""}
    ${r.error ? `<p class="note warn-note" role="alert">${esc(r.error)}</p>` : ""}
    ${m.publish_error || ["sending","uncertain"].includes(m.publish_state) ? `<p class="note warn-note" role="alert">${esc(m.publish_error || "A publishing attempt is in progress or was interrupted. Check the Page before retrying.")}</p>` : ""}
    ${i.state === "approved" ? `<p class="note">Planned for ${esc(contentTime(m.scheduled_at))}. ${S.growth.content_rhythm?.delivery_enabled && i.channel === "Facebook" ? "The approved graphic will publish automatically to Facebook at this time (or on the next worker pass if overdue)." : i.channel !== "Facebook" ? "Publishing for this channel is deferred; the post remains queued." : "Enable the content worker and connect Facebook to publish automatically."}</p>` : ""}
    ${i.state === "done" && safeUrl(m.posted_url) ? `<a href="${esc(safeUrl(m.posted_url))}" target="_blank" rel="noopener noreferrer">Open published post</a>` : ""}<div class="actions">${actions}</div></article>`;
}
// The coming week (IST), today first: the span approved in one sitting.
const weekDays = () => Array.from({ length: 7 }, (_, n) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date(Date.now() + n * 86400000)));
const dayLabel = (iso) => new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short" });
// Where a post stands, in the words the list shows; you = waiting for the person.
function postStatus(i) {
  const r = contentRhythmPost(i.id), m = contentMeta(i.id);
  if (i.state === "done") return { cls: "done", label: "Published", step: 3 };
  if (i.state === "rejected") return { cls: "later", label: "Rejected", step: 0 };
  if (i.state === "approved") {
    if (["failed", "uncertain"].includes(m.publish_state)) return { cls: "you", label: "Publishing needs attention", step: 3 };
    return { cls: "done", label: `Scheduled · ${contentTime(m.scheduled_at).replace(/^.*, /, "")}`, step: 3 };
  }
  if (!r.idea_approved) return { cls: "you", label: "Approve idea", step: 1, you: true };
  if (r.preparation === "failed") return { cls: "you", label: "Needs attention", step: 2 };
  if (r.preparation === "ready" && i.body.trim()) return { cls: "you", label: "Approve post", step: 2, you: true };
  return { cls: "run", label: "Preparing post…", step: 2 };
}
const isCarousel = (i) => contentRhythmPost(i.id)?.format === "carousel";
function slideCount(i) {
  if (!isCarousel(i)) return 1;
  let points = (contentGraphic(i).points || []).map((v) => v.trim()).filter(Boolean).slice(0, 3);
  if (points.length < 2) points = (i.body.split("\n\n")[0] || "").split(/(?<=[.!?])\s+/).map((v) => v.trim()).filter(Boolean).slice(0, 3);
  return 1 + points.length;
}
// AI images are served as PNG: the cover once made, and carousel slides 2 onwards once made from it.
const slideSrc = (i, n) => n === 1 ? `/api/growth/graphics/${i.id}.${contentRhythmPost(i.id)?.custom_graphic ? "png" : "svg"}?revision=${i.revision}` : `/api/growth/graphics/${i.id}.${contentRhythmPost(i.id)?.custom_slides ? "png" : "svg"}?revision=${i.revision}&slide=${n}`;
const formatLabel = (i) => isCarousel(i) ? `Carousel${i.body.trim() ? ` · ${slideCount(i)} slides` : " · 4 slides"}` : "Single image";
const waitingPosts = (service) => items(service, "content").filter((i) => contentRhythmPost(i.id) && weekDays().includes(i.due) && postStatus(i).you).sort(byDue);
const firstLine = (text) => (text || "").split(/\n|(?<=[.!?])\s/).find((v) => v.trim()) || "";
function postReview(i) {
  const r = contentRhythmPost(i.id), m = contentMeta(i.id), st = postStatus(i);
  const off = paused(i.service) ? "disabled" : "";
  const when = `${dayLabel(i.due)}${i.state === "approved" || i.state === "done" || st.step >= 2 ? ` · ${(i.due_time || "").replace(/^0/, "")}` : ""}`;
  // The post as people will see it: account, caption, then image or swipeable slides.
  const media = !i.body.trim() ? `<div class="pv-pending">${st.step === 1 ? `The ${isCarousel(i) ? "slides" : "graphic"} and caption are made after you approve this idea.` : "Making the caption and graphic…"}</div>`
    : isCarousel(i) ? `<div class="pv-slides">${Array.from({ length: slideCount(i) }, (_, n) => `<img loading="lazy" src="${slideSrc(i, n + 1)}" alt="Slide ${n + 1} of ${slideCount(i)}">`).join("")}</div><p class="pv-hint">${slideCount(i)} slides · swipe</p>`
    : `<img class="pv-image" loading="lazy" src="${slideSrc(i, 1)}" alt="Post graphic">`;
  const text = i.body.trim() ? `<div class="pv-text">${esc(i.body)}</div>` : `<div class="pv-text pv-idea"><b>${esc(i.title)}</b>\n${esc(m.brief || "")}</div>`;
  const preview = `<article class="pv-post" aria-label="Preview of the ${esc(i.channel)} post"><header><span class="pv-avatar">V</span><span><b>Voxel1</b><small>${esc(i.channel)} · ${esc(when)}</small></span></header>${text}${media}</article>`;
  // Below it: the recommendation text, with regenerate and approve beside it.
  const approve = st.step === 1 ? "approve-idea" : st.label === "Approve post" ? "approve-final" : null;
  const rec = i.state === "done" || i.state === "rejected" ? "" : `<div class="pv-rec"><textarea id="pv-note-${i.id}" rows="2" maxlength="2000" aria-label="Recommendation" placeholder="Recommendation, e.g. shorter, mention Riyadh" ${off}></textarea>
    <div class="pv-side"><button class="btn" type="button" data-item="send-note" data-id="${i.id}" ${off}>Regen</button>${approve ? `<button class="btn pri" type="button" data-item="${approve}" data-id="${i.id}" ${off}>Approve</button><button class="linkish pv-reject" type="button" data-item="reject" data-id="${i.id}" ${off}>Reject</button>` : ""}</div></div>`;
  return `<div class="pv">${preview}${rec}${r.error ? `<p class="note warn-note">${esc(r.error)}</p>` : ""}</div>`;
}
// Emails, the same way as Content and Leads: To review (one email per screen, Reject · Edit · Approve at the bottom),
// Approved (waiting to go out) and Sent; every offering together.
const EM_TABS = [["review", "To review"], ["approved", "Approved"], ["sent", "Sent"]];
const emInitials = (name) => (name || "?").replace(/\*+/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
// The email exactly as it goes out (plain text, the sender's signature under "Kind regards,") and its real send time,
// from the server (sir, 30 Nov: "I did not see the signature"; "it shows Sunday 10 a.m., I approved it Monday 9 p.m.").
const emPlan = (i) => S.emailPlans?.[i.id] || null;
const emBody = (i) => (emPlan(i)?.body || i.body || "").trim();
const emSendWhen = (i) => emPlan(i)?.when || emWhen(i);
// The email as it reads in the inbox: paragraphs as written, **...** in bold (the name and company in the signature).
// The one line written for this person when the email follows its play's approved format (sir, 1 Dec), highlighted.
const emNewLine = (i) => S.pb?.format_use?.[String(i.id)]?.opening || "";
const emMark = (i, html) => { const line = emNewLine(i); return line && html.includes(esc(line)) ? html.replace(esc(line), `<mark class="em-new">${esc(line)}</mark>`) : html; };
const emBodyHtml = (i) => emMark(i, esc(emBody(i))).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
  .replace(/(^|[^\w/@.])(www\.[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})(?![\w.])/gi, '$1<a class="em-link" href="https://$2" target="_blank" rel="noopener">$2</a>')  // the website, a link as sent (sir, 1 Dec)
  .replace(/If this isn&#39;t relevant, just reply STOP and we won&#39;t email you again\./, '<small class="em-optout">$&</small>');  // a footnote, as sent
// When it goes out, as a date (sir, 30 Nov: "put it in a way that it is considered as a date"): a calendar tile, the time
// in their city and in India, and whether it is scheduled or waits for your approval.
function emDetail(i) {
  const p = emPlan(i), t = p?.tile, l = i.lead_id ? lead(i.lead_id) : null, cl = !l ? pbClientOf(i.id) : null;
  const to = l?.contact_name || l?.company || cl?.contact || cl?.name || "No recipient";
  const role = (cl ? [cl.name, cl.project] : [l?.contact_title, l?.contact_name ? l?.company : ""]).filter(Boolean).join(", ");
  const addr = cl?.email || l?.email || "";
  const cls = { Scheduled: "on", Sent: "done", "Sends once you approve": "wait" }[p?.status] || "wait";
  const when = t ? `${esc(t.time)}${t.city ? ` ${esc(t.city)} time` : " IST"}${t.ist ? ` · ${esc(t.ist)} in India` : ""}` : esc(p?.when || emWhen(i));
  const tile = t ? `<div class="em-tile" aria-hidden="true"><small>${esc(t.weekday)}</small><b>${esc(t.day)}</b><small>${esc(t.month)}</small></div>` : "";
  return `<div class="em-detail"><div class="em-head">${tile}<div class="em-head-t">
      <span class="em-headline"><span class="em-status ${cls}">${esc(p?.status || "Not scheduled")}</span><b>${when}</b></span>
      <small>${p?.from ? `From <b>${esc(p.from)}</b> to ` : "To "}<b>${esc(to)}</b>${role ? `, ${esc(role)}` : ""}</small>
      ${addr ? `<small class="em-addr">${esc(addr)}</small>` : ""}</div></div>
    ${emTheirs(i)}${emNewLine(i) ? `<p class="em-fmt">Follows the approved ${esc(S.pb.format_use[String(i.id)].code)} format · only the highlighted line is new</p>` : ""}<div class="em-paper"><div class="em-text">${emBodyHtml(i)}</div></div></div>`;
}
// Our answer to someone's reply shows what they wrote first (sir, 1 Dec), so it can be checked against it.
function emTheirs(i) {
  if (i.label !== "Reply" || !i.lead_id) return "";
  const r = (S.pb?.replies || []).filter((x) => x.lead_id === i.lead_id && !x.bounce).sort((a, b) => String(b.received_at).localeCompare(String(a.received_at)))[0];
  if (!r) return "";
  const when = new Date(r.received_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
  return `<div class="em-theirs"><small>Their reply · ${esc(when)}</small><p>${esc(r.preview || r.subject || "")}</p></div>`;
}
const emShortWhen = (i) => { const p = emPlan(i), t = p?.tile; if (!t && p?.when) return [p.when.replace(/^(Waits|Not sent|Sending is stopped): /, (m, k) => k === "Waits" ? "Waiting: " : m)];
  if (!t) return [i.state === "pending" ? "Sends once you approve" : "Not scheduled yet"];
  return [`${t.weekday} ${t.day} ${t.month}`, `${t.time}${t.city ? " " + t.city : " IST"}`]; };
const emWhen = (i) => { if (!i.due) return "No time set"; const d = new Date(`${i.due}T${i.due_time || "10:00"}:00+05:30`);
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  return `${i.due === today ? "Today" : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata" })} · ${d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" })}`; };
// Playbook: the owner's home (sir, 27 Nov 2026). One page: what is waiting for you, the plays, and what happened.
// The agent is docked at the bottom of every screen; nothing goes out without an approval here or in Outreach/Content.
const PB_PATHS = {
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  post: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-4-4L5 21"/>',
  lead: '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0"/><path d="M16 4a4 4 0 0 1 0 8M22 21a7 7 0 0 0-4-6.3"/>',
  heard: '<path d="M6 8.5a6.5 6.5 0 1 1 13 0c0 6-6 6-6 10a3.5 3.5 0 1 1-7 0"/><path d="M15 8.5a2.5 2.5 0 0 0-5 0v1a2 2 0 1 1 0 4"/>',
  said: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01"/>',
  back: '<path d="M15 18l-6-6 6-6"/>',
  news: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
  tender: '<rect x="5" y="4" width="14" height="18" rx="2"/><path d="M9 2h6v4H9zM9 12h6M9 16h4"/>',
  job: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2M2 13h20"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  pin: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  tag: '<path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9z"/><circle cx="7.5" cy="7.5" r="1.2"/>',
  cash: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
};
const pbSvg = (n) => `<svg class="pb-svg pb-svg-${n}" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PB_PATHS[n] || ""}</svg>`;
const PB_ICON = Object.fromEntries(Object.keys(PB_PATHS).map((k) => [k, pbSvg(k)]));
function pbWaiting() {
  const emails = SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => i.state === "pending" && (i.body || "").trim()).sort(byDue).map((i) => ({ key: `e${i.id}`, i }));
  const posts = (S.growth.own_posts || []).filter((p) => p.state === "draft").map((p) => ({ key: `p${p.id}`, p }));
  const contacts = (S.pb?.clients || []).filter((c) => !c.channel).map((c) => ({ key: `c${c.id}`, c }));
  return [...emails, ...posts, ...contacts];
}
// Each email row says which play it belongs to and who sends it (sir, 1 Dec): the play's code and name, then the sender.
function emTags(i) {
  const code = i.lead_id ? S.pb?.lead_plays?.[String(i.lead_id)] : null, p = code ? (S.pb?.plays || []).find((x) => x.code === code) : null;
  const from = emPlan(i)?.from || "";
  const play = p ? `<span class="em-play"><i>${esc(p.code)}</i><span>${esc(String(p.name || "").split(" · ")[0])}</span></span>` : "";
  const who = from ? `<span class="em-from">From ${esc(from)}</span>` : `<span class="em-from none">No sender yet</span>`;
  return `<span class="em-tags">${who}${play}</span>`;
}
function pbWaitRow(w, next) {
  const open = S.pbOpen === w.key, nx = `data-next="${esc(next || "")}"`;
  let ic, title, sub, body = "";
  if (w.c) {
    const c = w.c;
    return `<div class="pb-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="pb-open" data-key="${w.key}" aria-expanded="${open}"><span class="pb-ic">${pbSvg("user")}</span><span class="pb-rm"><b>Find a contact at ${esc(c.name)}</b><small>Client${c.project ? " · " + esc(c.project) : ""} · no email, phone or LinkedIn, so no weekly update yet</small></span><span class="pb-chev">›</span></button>${open ? `<div class="pb-body">${pbContactForm(c)}</div>` : ""}</div>`;
  }
  if (w.i) {
    const i = w.i, l = i.lead_id ? lead(i.lead_id) : null, cl = pbClientOf(i.id), name = l?.contact_name || l?.company || (cl ? `${cl.contact || cl.name}${cl.contact ? ", " + cl.name : ""}` : "No lead linked");
    ic = PB_ICON.mail; title = i.title; sub = `${cl ? `Client update${i.channel !== "Email" ? " by " + i.channel : ""}` : i.label === "Reply" ? "Reply" : i.channel} · to ${name}${l?.contact_name && l?.company ? `, ${l.company}` : ""} · ${emShortWhen(i).join(", ")}`;  // when it goes out, not the play code
    if (open) body = `<div class="pb-body">${emDetail(i)}
      <div class="pb-btns"><button type="button" class="pb-btn" data-item="reject" data-id="${i.id}" ${nx} data-busy="Rejecting…">Reject</button><button type="button" class="pb-btn pri" data-item="approve" data-id="${i.id}" ${nx} data-busy="Approving…">Approve</button></div>
      <button type="button" class="pb-link" style="margin-top:10px" data-item="edit" data-id="${i.id}">Edit the wording</button></div>`;
  } else {
    const p = w.p, at = p.scheduled_at ? new Date(p.scheduled_at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "time not set";
    const pic = ownPic(p);
    ic = pic ? `<img src="${pic}" alt="" loading="lazy">` : PB_ICON.post; title = p.title; sub = `Post · ${at} · ${svc(p.service)?.code || ""}`;
    if (open) body = `<div class="pb-body rf">${ownCard(p, true)}
      <div class="pb-btns"><button type="button" class="pb-btn" data-act="pb-post-reject" data-id="${esc(p.id)}" ${nx} data-busy="Rejecting…">Reject</button><button type="button" class="pb-btn pri" data-act="pb-post-approve" data-id="${esc(p.id)}" ${nx} data-busy="Approving…">Approve</button></div></div>`;
  }
  return `<div class="pb-blk${w.i ? " em-blk" : ""}${open ? " open" : ""}"><button type="button" class="pb-it" data-act="pb-open" data-key="${w.key}" aria-expanded="${open}"><span class="pb-ic${w.p && ownPic(w.p) ? " pb-thumb" : ""}">${ic}</span><span class="pb-rm"><b>${esc(title)}</b><small>${esc(sub)}</small>${w.i ? emTags(w.i) : ""}</span><span class="pb-chev">›</span></button>${body}</div>`;
}
const pbStats = (code) => S.pb?.play_stats?.[code] || { leads: 0, waiting: 0, drafts: 0, sent: 0, meetings: 0, linkedin: 0, finds: 0, sources: {}, weeks: [] };
// Plays run the lead search (sir, 28 Nov 2026). These screens follow the approved mock exactly (class .pbx).
const pxBrief = (code) => S.pb?.briefs?.[code] || null;
const pxRuns = (code) => S.pb?.search_runs?.[code] || [];
const pxDay = (iso) => { const d = String(iso || "").slice(0, 10); if (!d) return ""; if (d === today()) return "Today"; return new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };
const pxDm = (iso) => new Date(String(iso || "").slice(0, 10) + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const pxWeekday = (iso) => { const d = String(iso || "").slice(0, 10); return d === today() ? "today" : new Date(d + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short" }); };
const pxDayLong = (iso) => { const d = String(iso || "").slice(0, 10); return d === today() ? "Today" : new Date(d + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }); };
const pxList = (a) => a.length <= 1 ? (a[0] || "") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`;
const pxPosts = (code) => (S.growth.own_posts || []).filter((p) => S.pb?.post_plays?.[p.id] === code && p.state !== "rejected");
const pxSrc = { search: "Search", news: "From the news", account: "Named account", post: "From a post", you: "Added by you", match: "Fits this play" };
function pxNextOf(code) {
  const r = S.pb?.rotation || {};
  if ((r.today || []).includes(code)) return (r.done_today || []).includes(code) ? { day: today(), done: true } : { day: today() };
  const n = (r.next || []).find((x) => x.code === code);
  return n ? { day: n.day } : null;
}
function pxSeg(p, tab) {
  const st = pbStats(p.code), n = { leads: st.leads + (st.waiting || 0), posts: pxPosts(p.code).length };
  // Four tabs (sir, 29 Nov: the six felt awkward): how it is doing, how it is set up, its people, its posts.
  return `<nav class="px-tabs" aria-label="${esc(p.code)}">${[["results", "Results"], ["setup", "Setup"], ["people", "Prospects"], ["posts", "Posts"]]
    .map(([id, label]) => `<button type="button" data-act="pb-ptab" data-tab="${id}" class="${tab === id ? "on" : ""}" aria-pressed="${tab === id}">${label}${(id === "people" ? n.leads : n[id]) ? `<i>${id === "people" ? n.leads : n[id]}</i>` : ""}</button>`).join("")}</nav>`;
}
// Plays grouped by status (sir, 28 Nov: clean and planned): running, drafts waiting for you, paused; retired folded away.
const PX_STATUS = { live: ["Running", ""], draft: ["Draft", "run"], paused: ["Paused", "warn"], retired: ["Retired", ""] };
function pxPlayList(plays) {
  const group = (st) => plays.filter((p) => p.status === st);
  const sec = (st, title, hint) => group(st).length ? `<div class="px-phase">${title} · ${group(st).length}</div>${hint ? `<p class="px-hint">${hint}</p>` : ""}<div class="pl-group">${group(st).map(pbPlay).join("")}</div>` : "";
  const retired = group("retired");
  if (S.pxNew) return `<div class="pbx px-list">${pxCardForm({ name: "", offering: "", who: "", trigger: "", offer: "", proof: "", channels: "Email" }, true)}</div>`;
  const paused = group("paused");
  const fold = (list, key, title, sub) => list.length ? `<button type="button" class="px-row px-fold" data-act="px-fold" data-k="${key}" aria-expanded="${!!S[key]}"><span class="px-m"><b>${title} · ${list.length}</b><small>${sub}</small></span><span class="px-chev">${S[key] ? "⌃" : "›"}</span></button>${S[key] ? `<div class="pl-group">${list.map(pbPlay).join("")}</div>` : ""}` : "";
  return `<div class="pbx px-list"><div class="pl-head"><b>${plays.filter((p) => p.status !== "retired").length} plays</b><button type="button" class="px-btn px-newbtn" data-act="px-new">+ New play</button></div>
    ${plays.length ? "" : `<p class="px-hint">No plays yet. Tap + New play, or tell the agent the market you want to go after.</p>`}
    ${sec("live", "Running")}${sec("draft", "Drafts", "Not searching or emailing yet. Open one, check its card, then start it.")}
    ${fold(paused, "pxPaused", "Paused", "Not searching or sending; their emails wait")}${fold(retired, "pxRetired", "Retired", "Their leads moved to the play that replaced them")}
    </div>`;  // Sales team is its own card; how often each play searches is set in the play (sir, 30 Nov)
}
function pbPlay(p) {
  const st = pbStats(p.code), r = S.pb?.learn?.plays?.[p.code], next = p.status === "live" ? pxNextOf(p.code) : null;
  const seller = (S.pb?.sellers || []).find((x) => x.id === S.pb?.play_sellers?.[p.code])?.name || defaultSender() || "nobody yet";
  const rate = st.sent ? ` (${Math.round(100 * (st.replies || 0) / st.sent)}%)` : "";
  const when = p.status === "retired" ? (p.replaced_by ? `Leads moved to ${p.replaced_by}` : "") : next ? (next.done ? "Searched today" : next.day === today() ? "Searches today" : `Next search ${pxDay(next.day)}`) : "";
  const pill = p.status !== "live" ? `<span class="px-pill ${PX_STATUS[p.status]?.[1] || ""}">${PX_STATUS[p.status]?.[0] || esc(p.status)}</span>` : r && st.sent ? lnPill(r) : "";
  return `<button type="button" class="px-row pl-row" data-act="pb-play" data-code="${esc(p.code)}"><span class="px-code">${esc(p.code)}</span><span class="px-m">
    <b>${esc(p.name)}</b><span class="pl-tags"><span class="pl-tag off">${esc(p.offering)}</span><span class="pl-tag">${esc(seller)}</span></span>
    <span class="pl-nums">${[[st.leads, "Found"], [st.sent, "Emailed"], [`${st.replies || 0}${rate}`, "Replies"], [st.meetings, "Meetings"]].map(([n, l]) => `<span><b>${n}</b><small>${l}</small></span>`).join("")}</span>
    ${pill || when ? `<span class="pl-foot">${pill}${when ? `<small>${esc(when)}</small>` : ""}</span>` : ""}${pxGoalLine(p.code)}</span><span class="px-chev">›</span></button>`;
}
// The daily goal check (sir, 5 Dec): yesterday against the play's goals, why it fell short and what is being done.
function pxGoalLine(code) {
  const g = S.pb?.goals, r = g?.plays?.[code];
  if (!r) return "";
  const day = pxDay(g.day), i = r.issues[0];
  return i ? `<span class="pl-check warn"><small><b>${esc(day)}: ${esc(i.what)}</b> · ${esc(i.fix || i.ask || i.why)}${r.issues.length > 1 ? ` · +${r.issues.length - 1} more` : ""}</small></span>`
    : `<span class="pl-check ok"><small>${esc(day)}: on track · found ${r.found} of ${r.found_goal}</small></span>`;
}
function pxChart(st) {
  const weeks = st.weeks || [], tot = weeks.map((w) => w.search + w.post + w.account + w.other), max = Math.max(4, ...tot);
  const bar = (w, k, cls) => w[k] ? `<i class="${cls}" style="height:${(100 * w[k] / max).toFixed(1)}%"></i>` : "";
  const s = st.sources || {}, search = (s.search || 0) + (s.news || 0), other = (s.match || 0) + (s.you || 0);
  return `<div class="px-chart" role="img" aria-label="Leads per week by source">${weeks.map((w, i) => `<div class="px-col">${bar(w, "search", "s")}${bar(w, "post", "p")}${bar(w, "account", "a")}${bar(w, "other", "o")}<em>${tot[i] || ""}</em></div>`).join("")}</div>
    <div class="px-axis">${weeks.map((w) => `<span>${esc(pxDay(w.from))}</span>`).join("")}</div>
    <div class="px-keys"><span><i class="s"></i>Search · ${search}</span><span><i class="p"></i>Posts · ${s.post || 0}</span><span><i class="a"></i>Named accounts · ${s.account || 0}</span>${other ? `<span><i class="o"></i>Other · ${other}</span>` : ""}</div>`;
}
// Setup: the value proposition and the sender.
function pxBriefTab(p) {
  const channels = /post/i.test(p.channels) ? p.channels : `Posts · ${p.channels}`;
  return `${S.pxCardEdit === p.code ? pxCardForm(p) : `<div class="px-card" id="px-sec-play"><div class="px-phase" style="margin:0">Value proposition <button type="button" class="px-em" data-act="px-card-edit">Edit</button></div>
      ${[["Target segment", p.who], ["Buying trigger", p.trigger], ["Offer", p.offer], ["Proof points", p.proof], ["Channels", channels]].map(([k, v]) => `<div class="px-kv"><small>${k}</small><p${v ? "" : ' class="px-miss"'}>${v ? esc(v) : "Not written yet"}</p></div>`).join("")}</div>`}
    ${p.kind !== "owner" && (S.pb?.sellers || []).length ? `<div class="px-card" id="px-sec-sends"><div class="px-phase" style="margin:0">Sender</div><p class="px-hint">The play's emails go from this person's mailbox.</p><div class="px-chips">${S.pb.sellers.map((s) => `<button type="button" class="px-chip px-pick${S.pb.play_sellers?.[p.code] === s.id ? " on" : ""}" data-act="px-seller" data-code="${esc(p.code)}" data-id="${s.id}" aria-pressed="${S.pb.play_sellers?.[p.code] === s.id}" data-busy="…">${esc(s.name)}</button>`).join("")}</div></div>` : ""}`;
}
function pxCardForm(p, isNew = false) {
  const f = (k, label, v, rows = 2, ph = "") => `<label class="px-field"><small>${label}</small><textarea id="px-c-${k}" rows="${rows}" maxlength="${k === "name" ? 200 : 400}" placeholder="${esc(ph)}">${esc(v || "")}</textarea></label>`;
  return `<form class="px-card" id="${isNew ? "px-newform" : "px-cardform"}"><div class="px-phase" style="margin:0">${isNew ? "New play" : "Value proposition"}</div>${isNew ? `<p class="px-hint">It is saved as a draft: nothing is searched or sent until you start it. You can change everything later, or ask the agent to.</p>` : ""}
    ${f("name", "Name", p.name, 1)}
    <div class="px-kv"><small>Offering</small><div class="px-chips">${Object.keys(PX_OFFERINGS).map((o) => `<button type="button" class="px-chip px-pick${(S.pxCardOff || p.offering) === o ? " on" : ""}" data-act="px-card-off" data-v="${esc(o)}" aria-pressed="${(S.pxCardOff || p.offering) === o}">${esc(o)}</button>`).join("")}</div></div>
    ${f("who", "Target segment", p.who, 2, "e.g. Planning heads at NHAI HAM and EPC contractors")}
    ${f("trigger", "Buying trigger", p.trigger, 2, "e.g. A new package awarded; casting yard being set up")}
    ${f("offer", "Offer", p.offer, 2, "e.g. Free BBS and drawings for one pier in 5 days")}
    ${f("proof", "Proof points", p.proof, 2, "Only what you can back up")}
    ${f("channels", "Channels", p.channels, 1)}
    <p class="px-hint px-err" id="px-card-err" hidden></p>
    <div class="px-btns"><button type="button" class="px-btn" data-act="${isNew ? "px-new-cancel" : "px-card-cancel"}">Cancel</button><button type="submit" class="px-btn pri">${isNew ? "Save as draft" : "Save"}</button></div></form>`;
}
const PX_OFFERINGS = { "Rebar Studio": 1, "VITALS": 1, "XIM": 1, "Building Services": 1, "AI Agents": 1, "Academy": 1 };
function pxStatusBox(p) {
  const others = (S.pb?.plays || []).filter((x) => x.code !== p.code && x.status !== "retired");
  if (p.status === "retired") return `<div class="px-card fill"><p class="px-hint">Retired${p.replaced_by ? `: its leads moved to ${esc(p.replaced_by)}` : ""}. Nothing runs for it.</p><button type="button" class="px-btn" data-act="px-status" data-code="${esc(p.code)}" data-status="draft" data-busy="…">Bring it back as a draft</button></div>`;
  const ask = S.pxRetire === p.code ? `<div class="px-card fill"><div class="px-kv"><small>Retire ${esc(p.code)}: which play takes its leads?</small><div class="px-chips">${others.map((x) => `<button type="button" class="px-chip px-pick" data-act="px-retire-into" data-code="${esc(p.code)}" data-into="${esc(x.code)}" data-busy="…">${esc(x.code)}</button>`).join("")}<button type="button" class="px-chip px-pick" data-act="px-retire-into" data-code="${esc(p.code)}" data-into="" data-busy="…">None</button></div></div><button type="button" class="px-btn" data-act="px-retire" data-code="">Cancel</button></div>` : "";
  const main = p.status === "draft" ? `<button type="button" class="px-btn pri" data-act="px-status" data-code="${esc(p.code)}" data-status="live" data-busy="Starting…">Start this play</button>`
    : p.status === "paused" ? `<button type="button" class="px-btn pri" data-act="px-status" data-code="${esc(p.code)}" data-status="live" data-busy="…">Resume play</button>`
    : `<button type="button" class="px-btn" data-act="px-status" data-code="${esc(p.code)}" data-status="paused" data-busy="…">Pause play</button>`;
  return `<div class="px-btns">${main}<button type="button" class="px-btn" data-act="px-retire" data-code="${esc(p.code)}">Retire</button></div>${ask}`;
}
const PX_FIELDS = [["countries", "Geography"], ["words", "Industry keywords"], ["more_words", "Fallback keywords (used when the search runs dry)"], ["leave_out", "Exclusions"], ["roles", "Target job titles"]];
function pxBriefEdit(p) {
  const d = S.briefDraft;
  const field = ([k, label]) => `<div class="px-kv"><small>${label}</small><div class="px-chips">${(d[k] || []).map((v, i) => `<span class="px-chip${k === "leave_out" ? " x" : ""} ed">${esc(v)}<button type="button" data-act="px-chip-del" data-k="${k}" data-i="${i}" aria-label="Remove ${esc(v)}">×</button></span>`).join("")}
    <input class="px-chipin" id="px-in-${k}" data-k="${k}" maxlength="60" placeholder="Add" enterkeyhint="done" autocomplete="off"></div></div>`;
  return `<form class="px-card" id="px-briefform"><div class="px-phase" style="margin:0">Ideal customer profile (ICP)</div>${PX_FIELDS.map(field).join("")}
    <div class="px-kv"><small>Company size (staff)</small><div class="px-size"><input id="px-smin" inputmode="numeric" maxlength="7" value="${d.size_min || ""}" placeholder="Any" aria-label="Smallest"><span>to</span><input id="px-smax" inputmode="numeric" maxlength="7" value="${d.size_max || ""}" placeholder="Any" aria-label="Largest"></div></div>
    <p class="px-hint px-err" id="px-brief-err" hidden></p>
    <div class="px-btns"><button type="button" class="px-btn" data-act="px-brief-cancel">Cancel</button><button type="submit" class="px-btn pri">Save</button></div></form>`;
}
function pxSearchTab(p, part = "all") {
  const b = pxBrief(p.code), runs = pxRuns(p.code), next = pxNextOf(p.code), r = S.pb?.rotation || {};
  if (!b) return `<p class="px-hint">The brief is being written.</p>`;
  const chips = (list, x) => list.length ? `<div class="px-chips">${list.map((v) => `<span class="px-chip${x ? " x" : ""}">${esc(v)}</span>`).join("")}</div>` : `<p>None</p>`;
  const size = b.size_min && b.size_max ? `${b.size_min.toLocaleString("en-US")} to ${b.size_max.toLocaleString("en-US")} staff` : b.size_min ? `${b.size_min.toLocaleString("en-US")} staff or more` : b.size_max ? `Up to ${b.size_max.toLocaleString("en-US")} staff` : "Any size";
  const by = b.by === "you" ? `Edited by you on ${pxDm(b.updated_at)}.` : b.by === "agent" ? `Written by the agent from the play's offer on ${pxDm(b.updated_at)}.` : "A first version from the play's name; the agent rewrites it shortly.";
  const card = S.pbBriefEdit === p.code ? pxBriefEdit(p) : `<div class="px-card" id="px-sec-who"><div class="px-phase" style="margin:0">Ideal customer profile (ICP) <button type="button" class="px-em" data-act="px-brief-edit">Edit</button></div>
    <div class="px-kv"><small>Geography</small>${chips(b.countries)}</div>
    <div class="px-kv"><small>Industry keywords</small>${chips(b.words)}</div>
    ${b.more_words.length ? `<div class="px-kv"><small>Fallback keywords (used when the search runs dry)</small>${chips(b.more_words)}</div>` : ""}
    <div class="px-kv"><small>Exclusions</small>${chips(b.leave_out, true)}</div>
    <div class="px-kv"><small>Target job titles</small>${chips(b.roles)}</div>
    <div class="px-kv"><small>Company size (headcount)</small><p>${size}</p></div>
    <p class="px-hint">${by} Named accounts are looked up first.</p></div>`;
  const list = runs.length ? runs.map((x) => {
    const brief = x.steps.findIndex((st) => st.label === "Search with the brief");
    const lead = brief >= 0 ? (x.steps.length - 1 > brief ? `The first try found ${x.steps[brief].found}. It widened:` : "The company database matched the brief's words.") : "";
    const sub = x.note ? x.note : x.steps.length === 1 ? (brief === 0 ? lead : x.steps[0].label) : [x.steps.slice(0, Math.max(0, brief)).map((st) => `${st.label}: ${st.found ? "+" + st.found : "not found"}.`).join(" "), lead].filter(Boolean).join(" ");
    return `<div class="px-run"><span class="px-d">${esc(pxDm(x.at))}${pxDay(x.at) === "Today" ? "<small>Today</small>" : ""}</span><span class="px-m"><b>${x.found} found · ${x.with_email} with email</b><small>${esc(sub)}</small>
      ${!x.note && brief >= 0 && x.steps.length - 1 > brief ? `<span class="px-widen">${x.steps.slice(brief + 1).map((st, k) => `<span>${k + 1}. ${esc(st.label)}: +${st.found}</span>`).join("")}</span>` : ""}</span></div>`;
  }).join("") : `<p class="px-hint" style="padding:8px 0">No search yet.${next ? ` ${p.code}'s first turn is ${next.day === today() ? "today" : "on " + pxDayLong(next.day)}.` : ""}</p>`;
  const nextLine = next ? (next.done ? "Searched today" : next.day === today() ? "Searches today" : `Next search: ${pxDayLong(next.day)}`) : p.status === "paused" ? "Paused: no searches" : "Next search: after the others' turn";
  const busy = S.pxSearching === p.code;
  const sc = (S.pb?.rotation?.schedule || {})[p.code] || { per_week: p.per_week || 0, per_search: p.per_search || r.each || 5, auto: !p.per_week };
  const chip = (k, v, label, on) => `<button type="button" class="px-chip px-pick${on ? " on" : ""}" data-act="px-sched" data-code="${esc(p.code)}" data-k="${k}" data-v="${v}" aria-pressed="${on}" data-busy="…">${label}</button>`;
  const perWeek = p.per_week || 0, perSearch = p.per_search || 0;
  const weekly = perWeek ? perWeek * (perSearch || sc.per_search) : sc.per_search;
  const sched = `<div class="px-card" id="px-sec-schedule"><div class="px-phase" style="margin:0">Prospecting cadence</div>
    <div class="px-kv"><small>Search frequency</small><div class="px-chips">${chip("per_week", 0, "Takes turns", !perWeek)}${[1, 2, 3, 5, 7].map((n) => chip("per_week", n, n === 7 ? "Every day" : `${n}× a week`, perWeek === n)).join("")}</div></div>
    <div class="px-kv"><small>Leads per search</small><div class="px-chips">${chip("per_search", 0, `Usual (${r.each || 5})`, !perSearch)}${[3, 5, 10, 15, 20].map((n) => chip("per_search", n, String(n), perSearch === n)).join("")}</div></div>
    <p class="px-hint">${p.status !== "live" ? "Starts when the play runs. " : ""}About ${weekly} new ${weekly === 1 ? "person" : "people"} a week${perWeek ? "" : ", when its turn comes (every running play searches at least once a week)"}.</p></div>`;
  if (part === "icp") return card;
  if (part === "cadence") return sched;
  return `${part === "runs" ? "" : sched + card}<div class="px-card" id="px-sec-runs"><div class="px-phase" style="margin:0">Search history</div><div>${list}</div>
    <div class="px-row px-flat px-searchnow"><span class="px-m"><b>${nextLine}</b><small>${S.pb.search_ready ? `Up to ${r.each || 1} ${r.each === 1 ? "lead" : "leads"}` : "Lead search is not connected"}</small></span>
    <button type="button" class="px-btn pri px-go" data-act="px-search" data-code="${esc(p.code)}" ${S.pb.search_ready && !busy ? "" : "disabled"}>${busy ? "Searching…" : "Search now"}</button></div></div>`;
}
function pxKeepSize() {
  if (!S.briefDraft) return;
  const n = (id) => { const v = String($(id)?.value ?? "").replace(/\D/g, ""); return v ? Number(v) : 0; };
  if ($("px-smin")) { S.briefDraft.size_min = n("px-smin"); S.briefDraft.size_max = n("px-smax"); }
}
function pxTakeChips() {
  document.querySelectorAll(".px-chipin").forEach((el) => { const v = el.value.trim(); if (v && !S.briefDraft[el.dataset.k].some((x) => x.toLowerCase() === v.toLowerCase())) S.briefDraft[el.dataset.k].push(v.slice(0, 60)); el.value = ""; });
}
document.addEventListener("keydown", (e) => {
  if (!e.target.classList?.contains("px-chipin") || (e.key !== "Enter" && e.key !== ",")) return;
  e.preventDefault();
  const k = e.target.dataset.k; pxKeepSize(); pxTakeChips(); render(); $(`px-in-${k}`)?.focus();
});
function pxLeadsTab(p, st) {
  const leads = S.pb?.play_leads?.[p.code] || [], total = st.leads + (st.waiting || 0);
  const acc = p.accounts.map((a) => accountRow(a, p.code)).join("");
  const addForm = S.accAdd === p.code ? `<form class="px-addacc" id="px-accform" data-code="${esc(p.code)}"><input id="px-acc-name" maxlength="120" placeholder="Company name" autocomplete="off" enterkeyhint="done"><input id="px-acc-city" maxlength="60" placeholder="City" autocomplete="off"><button type="submit" class="px-btn pri">Add</button></form>`
    : `<button type="button" class="pb-addline" data-act="acc-add" data-code="${esc(p.code)}">+ Add a company</button>`;
  const rows = leadRowsAnywhere(leads);
  const named = p.kind === "owner" || p.accounts.length
    ? `<div class="px-card" id="px-sec-acc"><div class="px-phase" style="margin:0">Target accounts · ${p.accounts.length}</div><div class="acc-list">${acc}</div>${p.kind === "owner" ? addForm : ""}</div>`
    : `<div class="px-card" id="px-sec-acc"><div class="px-phase" style="margin:0">Target accounts</div><p class="px-hint">None chosen for this play. It also looks up your named accounts (Playbook › Named accounts) for its job titles.</p></div>`;
  const jump = `<nav class="px-jump" aria-label="Sections">${[["acc", "Accounts"], ["leads", "Leads"], ["runs", "Searches"]].map(([id, label]) => `<button type="button" data-act="px-jump" data-to="px-sec-${id}">${label}</button>`).join("")}</nav>`;
  return `${jump}${named}
    <div class="px-card" id="px-sec-leads"><div class="px-phase" style="margin:0">Leads · ${total}</div>${rows || `<p class="px-hint">No leads on ${esc(p.code)} yet. Its search brings them on its turn.</p>`}
    ${total > leads.length ? `<p class="px-hint">Showing ${leads.length} of ${total}. All of them are in Playbook › Leads.</p>` : ""}</div>`;
}
function pxPostState(x) {
  return x.state === "done" ? `<span class="px-pill ok">Published ${esc(pxDm(x.updated_at))}</span>` : x.state === "approved" ? `<span class="px-pill run">Scheduled${x.scheduled_at ? " " + esc(pxDm(x.scheduled_at)) : ""}</span>` : `<span class="px-pill warn">To approve</span>`;
}
function pxPostsTab(p) {
  const b = pxBrief(p.code), posts = pxPosts(p.code), leads = (S.pb?.play_leads?.[p.code] || []).filter((l) => l.source === "post");
  const engaged = (id) => leads.filter((l) => l.detail === id);
  const fmt = (x) => x.plan?.format === "carousel" || Object.keys(x.images || {}).length > 1 ? "Carousel" : "Single image";
  const pub = posts.filter((x) => x.state === "done"), rest = posts.filter((x) => x.state !== "done").sort((a, b) => String(a.scheduled_at || "9").localeCompare(String(b.scheduled_at || "9")));
  const card = (x) => { const n = ownPostNums(x), e = engaged(x.id), ch = Object.keys(x.results || {}).filter((k) => PUB_NAME[k]).map((k) => PUB_NAME[k])[0] || "LinkedIn";
    const pic = ownPic(x);
    return `<div class="px-post"><div class="px-img${pic ? " has" : ""}"${pic ? ` style="background-image:linear-gradient(180deg, rgba(0,0,0,0) 35%, rgba(0,0,0,.72)), url('${pic}')"` : ""}><small>${fmt(x)} · ${esc(ch)}</small><b>${esc(x.title)}</b></div><div class="px-pm">
      <span class="px-mini">${pxPostState(x)}${n ? `<span><b>${fmtN(n.reach)}</b> views</span><span><b>${fmtN(n.acts)}</b> reactions</span>` : ""}</span>
      ${e.length ? `<span class="px-mini"><span><b>${e.length}</b> ${e.length === 1 ? "person" : "people"} who engaged became ${esc(p.code)} ${e.length === 1 ? "a lead" : "leads"}</span></span>` : ""}</div></div>`; };
  return `<div class="px-card fill"><div class="px-kv"><small>This play's topics</small><p>${b?.topics?.length ? esc(b.topics.join(" · ")) : "The agent writes this play's topics with its brief."}</p></div><p class="px-hint">They use the same offer and wording as ${esc(p.code)}'s emails. Each live play gets a post in the week's content mix.</p></div>
    ${pub.map(card).join("")}
    ${rest.map((x) => `<div class="px-row"><span class="px-m"><b>${esc(x.title)}</b><small>${esc([x.scheduled_at ? pxDayLong(x.scheduled_at) : "", fmt(x).toLowerCase()].filter(Boolean).join(" · "))}</small></span>${pxPostState(x)}</div>`).join("")}
    ${!posts.length ? `<p class="px-hint">No posts on ${esc(p.code)} yet. Posts about its topics are placed here.</p>` : ""}
    <div class="px-phase">People who engaged</div>
    ${leadRowsAnywhere(leads)}
    ${!leads.length ? `<p class="px-hint">People who comment on this play's posts on Facebook and Instagram are added to Leads › To review on their own, with what they wrote. Likes are never listed by any platform, only counted.</p>` : ""}
    <button type="button" class="pb-addline" data-act="px-engaged" data-code="${esc(p.code)}">Add someone by hand (e.g. from your own LinkedIn)</button>`;
}
function pxStepsTab(p) {
  const pill = (w) => `<span class="px-pill${/you/i.test(w) ? " run" : /team/i.test(w) ? " warn" : ""}">${esc(w.charAt(0).toUpperCase() + w.slice(1))}</span>`;
  return `<p class="px-hint">What happens for every lead in ${esc(p.code)}, and who does it.</p>`
    + (S.pb?.steps || []).map(({ phase, steps }) => `<div class="px-phase">${esc(phase)}</div><div>${steps.map((x) => `<div class="px-step"><span class="px-day">${esc(x.day)}</span><span class="px-m"><b>${esc(x.title)}</b><small>${esc(x.what)}</small><span class="px-who">${x.who.split(" · ").map(pill).join("")}</span></span></div>`).join("")}</div>`).join("");
}
function pxFormatCard(p) {
  // Sir, 1 Dec: no template. The play's subject (the one you approved) and what the writer learned from your edits.
  const f = S.pb?.formats?.[p.code], taught = S.pb?.email_lessons || [];
  return `<div class="px-card" id="px-sec-format"><div class="px-phase" style="margin:0">Email</div>
    ${f?.subject ? `<div class="fm-subj"><small>Subject</small><b>${esc(f.subject.replace(/\{company\}/g, "Company"))}</b></div>` : ""}
    ${taught.length ? `<ul class="fm-lessons">${taught.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
    ${f?.subject || taught.length ? "" : `<p class="px-hint">Nothing approved yet.</p>`}</div>`;
}
function pbPlayScreen(p) {
  const OLD = { brief: "setup", search: "setup", steps: "setup", leads: "people" }, want = OLD[S.pbPtab] || S.pbPtab;
  const tab = ["results", "setup", "people", "posts"].includes(want) ? want : p.status === "draft" ? "setup" : "results", st = pbStats(p.code);
  const body = tab === "results" ? pxResults(p, st)
    : tab === "setup" ? `<nav class="px-jump" aria-label="Sections">${[["who", "ICP"], ["play", "Value proposition"], ["format", "Email"], ...(p.kind !== "owner" && (S.pb?.sellers || []).length ? [["sends", "Sender"]] : []), ["schedule", "Cadence"], ["steps", "Sequence"]]
        .map(([id, label]) => `<button type="button" data-act="px-jump" data-to="px-sec-${id}">${label}</button>`).join("")}</nav>`
      + pxSearchTab(p, "icp") + pxBriefTab(p) + pxFormatCard(p) + pxSearchTab(p, "cadence") + `<div class="px-card" id="px-sec-steps"><div class="px-phase" style="margin:0">Outreach sequence</div>${pxStepsTab(p)}</div>`
    : tab === "people" ? pxLeadsTab(p, st) + pxSearchTab(p, "runs") : pxPostsTab(p);
  const seller = (S.pb?.sellers || []).find((x) => x.id === S.pb?.play_sellers?.[p.code])?.name || defaultSender();
  return `<div class="pbx px-scr"><h2 class="px-ptitle">${esc(p.code)} · ${esc(p.name)}</h2>
    <p class="pl-sub"><span class="px-pill ${PX_STATUS[p.status]?.[1] || ""}">${PX_STATUS[p.status]?.[0] || esc(p.status)}</span><span class="pl-tag off">${esc(p.offering)}</span><span class="pl-tag">${esc(seller || "No seller yet")}</span></p>
    ${pxStatusBox(p)}${pxSeg(p, tab)}${body}</div>`;
}
// The lead page: every play the lead is on; one leads the conversation (sir, 28 Nov).
// The one play a person is on (sir, 29 Nov: one person, one play, one offering at a time); the play sets the offering.
function pxLeadPlays(l) {
  const x = (S.pb?.lead_play_list?.[String(l.id)] || [])[0], plays = (S.pb?.plays || []).filter((p) => p.status !== "retired");
  const p = x && plays.find((q) => q.code === x.code), open = S.moveOpen === l.id;
  const posts = Object.fromEntries((S.growth.own_posts || []).map((q) => [q.id, q.title]));
  const why = !x ? "" : x.source === "post" ? (posts[x.detail] ? `engaged with “${posts[x.detail]}”` : "came from a post") : x.source === "search" ? `found by its search on ${pxDm(x.at)}` : x.source === "account" ? "named account" : x.source === "news" ? "found in the news" : x.source === "you" ? "placed by you" : "matches this play";
  const off = p && p.offering;
  return `<div class="pbx"><div class="px-card"><div class="px-phase" style="margin:0">Play</div>
    ${x ? `<button type="button" class="px-row px-flat" data-act="pb-open-play" data-code="${esc(x.code)}"><span class="px-code sm main">${esc(x.code)}</span><span class="px-m"><b>${esc(p?.name || x.code)}</b><small>${esc([off && `Sells ${off}`, why].filter(Boolean).join(" · "))}</small></span><span class="px-chev">›</span></button>` : `<p class="px-hint">Not in a play yet.</p>`}
    <button type="button" class="pb-addline" data-act="lead-move-open" data-id="${l.id}" aria-expanded="${open}">${x ? "Move to another play" : "Put in a play"}</button>
    ${open ? `<div class="pb-chips">${plays.filter((q) => q.code !== x?.code).map((q) => `<button type="button" class="pb-chipb" data-act="lead-move" data-id="${l.id}" data-code="${esc(q.code)}" data-busy="…">${esc(q.code)} · ${esc(q.name)}</button>`).join("")}</div>` : ""}
  </div></div>`;
}
const PB_TABS = [["plays", "Plays"]];  // To approve is its own screen, opened from the count on the top bar (sir, 30 Nov)
// Review all: one item at a time, full view, Reject or Approve, the next opens; done in a few minutes (sir, 27 Nov 2026).
function pbReview() {
  const skip = S.revSkip || [], list = pbWaiting().filter((w) => !w.c && !skip.includes(w.key));
  const total = Math.max(S.revTotal || 0, list.length), done = total - list.length;
  if (!list.length) return `<div class="pb pb-review"><div class="pb-done"><b>All done</b><p>${done - skip.length ? `${done - skip.length} reviewed${skip.length ? `, ${skip.length} skipped for later` : ""}. ` : ""}Approved emails go out in each person's working hours; the agents carry on from here.</p>
    <button type="button" class="pb-btn pri" data-act="pb-review-end">Back to Playbook</button></div></div>`;
  const w = list[0];
  let kind, body, approve, reject;
  if (w.i) {
    const i = w.i, cl = pbClientOf(i.id), l = i.lead_id ? lead(i.lead_id) : null;
    const first = i.label === "First contact" && S.pb?.first_drafts?.[String(i.lead_id)]?.item_id === i.id;
    kind = cl ? `Client update · ${i.channel}` : `${esc(i.channel)}${first ? " · first email after you approved the lead" : ""}`;
    body = `<h2 class="pb-revsubj">${esc(i.title)}</h2>${emDetail(i)}<button type="button" class="pb-link" style="margin-top:10px" data-item="edit" data-id="${i.id}">Edit the wording</button>`;
    approve = `data-item="approve" data-id="${i.id}"`; reject = `data-item="reject" data-id="${i.id}"`;
  } else {
    const p = w.p;
    kind = `Post · ${esc(svc(p.service)?.name || "")}`;
    body = `<div class="rf">${ownCard(p, true)}</div>`;
    approve = `data-act="pb-post-approve" data-id="${esc(p.id)}"`; reject = `data-act="pb-post-reject" data-id="${esc(p.id)}"`;
  }
  return `<div class="pb pb-review"><div class="pb-revh"><button type="button" class="pb-link" data-act="pb-review-end">Close</button><span>${done + 1} of ${total}</span><button type="button" class="pb-link" data-act="pb-review-skip" data-key="${w.key}">Skip</button></div>
    <div class="pb-revbar"><i style="width:${Math.round(100 * done / total)}%"></i></div><p class="pb-revkind">${kind}</p>${body}
    <div class="pb-revdock"><button type="button" class="pb-btn" ${reject} data-busy="Rejecting…">Reject</button><button type="button" class="pb-btn pri" ${approve} data-busy="Approving…">Approve</button></div></div>`;
}
// Playbook opens like Outreach (sir, 30 Nov): Plays, Leads, Named accounts and Sales team as cards, each opening its page,
// then the leads waiting for your decision, in the Leads row.
function playbookMaster() {
  const sub = subOf();
  if (sub === "plays") return playbookPage();
  if (sub === "leads") return leadList();
  if (sub === "accounts") return namedAccountsPage();
  if (sub === "team") return teamPage();
  const review = leadsIn("active").sort((a, b) => (leadDayOf(b) || "").localeCompare(leadDayOf(a) || "") || b.id - a.id);
  return masterPage(playbookCards(), `Waiting for your approval${review.length ? ` · ${review.length}` : ""}`,
    review.length ? leadRowsAnywhere(review) : `<p class="pb-empty">No leads to review. New ones come with each day's search.</p>`);
}
function playbookCards() {
  const plays = S.pb?.plays || [], by = (st) => plays.filter((p) => p.status === st).length, accts = S.pb?.named_accounts || [];
  const all = mergedLeads(), review = leadsIn("active");
  const found = accts.filter((a) => all.some((l) => (l.company || "").trim().toLowerCase() === a.name.trim().toLowerCase())).length;
  return statCard("playbook", "plays", "Plays", by("live"), "running", `${by("draft")} drafts · ${by("paused")} paused`)
    + statCard("playbook", "leads", "Leads", review.length, "to review", `${leadsIn("approved").length} approved`)
    + statCard("playbook", "accounts", "Named accounts", accts.length, "companies", `${found} with people found`)
    + (() => { const team = S.pb?.sellers || [], owned = S.pb?.play_sellers || {}, nobody = plays.filter((p) => p.status === "live" && p.kind !== "owner" && !owned[p.code]).length;
      return statCard("playbook", "team", "Sales team", team.length, team.length === 1 ? "person" : "people", nobody ? `${nobody} live ${nobody === 1 ? "play has" : "plays have"} nobody` : ""); })();
}
function playbookPage() {
  if (S.review) return pbReview();
  const pb = S.pb || { plays: [], feed: [] }, waiting = pbWaiting();
  const tab = S.pbTab === "wait" ? "wait" : "plays";
  const n = { wait: waiting.length, plays: pb.plays.length };
  const chips = (tab === "wait" ? [["wait", "To approve"]] : PB_TABS).map(([id, label]) => `<button type="button" data-act="pb-tab" data-tab="${id}" aria-pressed="${tab === id}">${label}${n[id] ? `<span>${n[id]}</span>` : ""}</button>`).join("");
  let body = "";
  const reviewable = waiting.filter((w) => !w.c).length;
  const revBtn = tab === "wait" && reviewable ? `<button type="button" class="pb-revstart" data-act="pb-review"><span><b>Review all ${reviewable}</b><small>About ${Math.max(1, Math.ceil(reviewable / 3))} ${reviewable > 3 ? "minutes" : "minute"} · one at a time</small></span><span class="pb-revgo">Start</span></button>` : "";
  if (tab === "wait") body = (waiting.length ? waiting.map((w, i) => pbWaitRow(w, (waiting[i + 1] || waiting[i - 1] || {}).key)).join("") : `<p class="pb-empty">Nothing waiting for you.</p>`);
  else if (tab === "plays") { const open = S.pbPlay && pb.plays.find((x) => x.code === S.pbPlay); body = open ? pbPlayScreen(open) : pb.plays.length ? pxPlayList(pb.plays) : `<p class="pb-empty">No plays yet. Tell the agent what to go after.</p>`; }
  const rules = S.pbRules ? pbRulesView(pb) : "";
  const add = !S.pbAdd ? "" : S.pbAdd === "heard" ? `<section class="pb-rules"><div class="pb-rules-h"><b>${pbSvg("heard")} Something you heard</b><button type="button" class="pb-link" data-act="pb-add">Close</button></div>
      <form id="pb-addf"><textarea id="pb-addin" rows="3" maxlength="1000" placeholder="e.g. Al Fanar's detailer is slow and they're looking around"></textarea><div class="pb-btns"><button type="button" class="pb-btn" data-act="pb-add">Cancel</button><button type="submit" class="pb-btn pri">Add</button></div></form></section>`
    : `<section class="pb-rules"><div class="pb-rules-h"><b>Add</b><button type="button" class="pb-link" data-act="pb-add">Close</button></div>
      ${[["company", "building", "A lead", "A company, and the person if you know them"], ["play", "target", "A play", "Something new to go after; the agent drafts it with you"], ["heard", "heard", "Something you heard", "Saved as a tip; the agent uses it"], ["content", "post", "Content", "Photos or a zip; becomes posts for your approval"], ["event", "calendar", "An event", "A show, visit or webinar"], ["client", "user", "A client project", "Starts its weekly update"], ["question", "help", "A question buyers ask", "Checked in Gemini every Monday"]]
        .map(([k, ic, label, sub]) => `<button type="button" class="pb-addrow" data-act="pb-add-pick" data-kind="${k}"><span class="pb-ic">${pbSvg(ic)}</span><span class="pb-rm"><b>${label}</b><small>${sub}</small></span><span class="pb-chev">›</span></button>`).join("")}</section>`;
  // No tab bar for the plays: one tab is no choice (sir, 30 Nov). The top bar already says Playbook.
  return `<div class="rf em pb-page">${tab === "wait" ? `<header class="rf-top"><nav class="own-seg" aria-label="Playbook">${chips}</nav></header>` : ""}
    <div class="pb">${revBtn}
    ${add}${rules}${body}
  </div></div>`;
}
// Rules: grouped by area. Every rule is used by something (a writer's instructions or a check); edit it or switch it off.
function pbRulesView(pb) {
  const all = pb.rules || [], areas = pb.rule_areas || [...new Set(all.map((r) => r.area))];
  const rowOf = (r) => {
    const editing = S.pbRuleEdit === r.key, fixed = r.kind === "fixed", toggle = r.kind === "toggle";
    const sw = fixed ? `<span class="pb-sc">Standing rule</span>` : r.kind !== "toggle" ? `<button type="button" class="pb-link" data-act="pb-rule-edit" data-key="${esc(r.key)}">Edit</button>` : `<button type="button" class="pb-switch${r.on ? " on" : ""}" role="switch" aria-checked="${r.on}" aria-label="${esc(r.label)}" data-act="pb-rule-on" data-key="${esc(r.key)}" data-on="${r.on ? "0" : "1"}" data-busy="…"><i></i></button>`;
    const multi = ["workweek", "pauses", "hours"].includes(r.kind) || (r.kind === "text" && r.value.length > 60);
    const input = r.kind === "number" ? `<input id="pb-rulein" inputmode="numeric" maxlength="4" value="${esc(r.value)}" autocomplete="off">`
      : multi ? `<textarea id="pb-rulein" rows="${["pauses", "workweek", "hours"].includes(r.kind) ? 3 : 2}" maxlength="600" placeholder="${r.kind === "pauses" ? "2027-02-08 to 2027-03-09: Saudi Arabia, UAE, Qatar" : ""}">${esc(r.value)}</textarea>`
      : `<input id="pb-rulein" maxlength="600" value="${esc(r.value)}" autocomplete="off">`;
    return `<div class="pb-rrow${editing ? " open" : ""}${r.on ? "" : " off"}"><div class="pb-rhead"><button type="button" class="pb-rmain" data-act="${fixed || toggle ? "pb-rule-why" : "pb-rule-edit"}" data-key="${esc(r.key)}"><b>${esc(r.label)}</b><small class="pb-rval">${esc(r.value || "None")}</small><small class="pb-ruse">Used by ${esc(r.used_by)}</small></button>${sw}</div>
      ${editing ? `<form class="pb-redit" id="pb-rulef" data-key="${esc(r.key)}">${input}<div class="pb-btns"><button type="button" class="pb-btn" data-act="pb-rule-cancel">Cancel</button><button type="submit" class="pb-btn pri">Save</button></div></form>` : ""}
      ${editing || S.pbRuleOpen === r.key ? `<div class="pb-rbody"><p>${esc(r.why)}</p>${r.url ? `<p class="pb-rsrc"><a href="${esc(safeUrl(r.url) || "#")}" target="_blank" rel="noopener noreferrer">Source ↗</a></p>` : ""}</div>` : ""}</div>`;
  };
  return `<section class="pb-rules"><div class="pb-rules-h"><b>Rules</b><button type="button" class="pb-link" data-act="pb-rules">Close</button></div>
    <p class="pb-hint" style="margin:0 0 6px">The agents follow these when they write and send. Tap a setting to change it. Only optional behaviours have an on/off switch.</p>
    ${areas.map((area) => { const list = all.filter((r) => r.area === area), open = S.pbRuleArea === area;
      return `<div class="pb-rarea${open ? " open" : ""}"><button type="button" class="pb-rarea-h" data-act="pb-rule-area" data-area="${esc(area)}"><b>${esc(area)}</b><small>${list.length} ${list.length === 1 ? "rule" : "rules"}${list.some((r) => !r.on) ? ` · ${list.filter((r) => !r.on).length} off` : ""}</small><span class="pb-chev">›</span></button>${open ? list.map(rowOf).join("") : ""}</div>`; }).join("")}</section>`;
}
// LinkedIn route (27 Nov 2026): leads with no email or phone but real potential. LinkedIn has no messaging API,
// so each note is one tap: it opens their profile and copies the text; the step is recorded here.
const LI_STEP = { to_connect: "To connect", request_sent: "Request sent", connected: "Connected", talking: "Talking", moved: "Moved to email", dropped: "Dropped" };
// Outreach › LinkedIn (sir, 30 Nov: "shit design", "super slow"): each person in the standard lead row (photo, name,
// title · company, how to reach them); a tap shows that person's one or two actions under the row; an action updates
// the list in place instead of reloading the whole app.
const LI_EMPTY = { to_connect: "Nobody to connect with today. Approved leads with a LinkedIn profile, and leads with no email or phone but a profile, appear here each day.",
  request_sent: "No requests waiting for an answer. When you send one from To connect, it waits here until they accept.",
  talking: "Nobody connected yet. When a request is accepted, they come here so you can like their posts." };
function pbLinkedinList(only, tab = "to_connect") {
  const li = S.pb?.linkedin || { items: [], waiting: 0, cap: 0 }, list = only || li.items.filter((x) => !["moved", "dropped"].includes(x.stage));
  if (li.error) return `<p class="pb-empty">The LinkedIn list couldn't be loaded. ${esc(li.error)}</p>`;
  const act = (attrs, label, pri) => `<button type="button" class="${pri ? "pb-btn pri" : "pb-btn"} li-btn" ${attrs} data-busy="…">${label}</button>`;
  const row = (x) => {
    const open = S.liOpen === x.lead_id, step = x.stage, id = x.lead_id;
    const base = mergedLeads().find((l) => l.id === id) || { id, service: x.service, company: x.company, contact_name: x.contact_name, contact_title: x.contact_title, contact_linkedin: x.contact_linkedin, country: x.country };
    const line = leadRow(base).replace(`data-lopen="${id}"`, `data-act="li-row" data-id="${id}" aria-expanded="${open}"`);
    const why = (x.why || "").split(", ").filter((w) => w && w !== x.contact_title)[0] || "";
    const actions = !open ? "" : step === "to_connect"
      ? `<div class="li-acts">${act(`data-act="li-step" data-id="${id}" data-step="skipped"`, "Skip")}${act(`data-act="li-open" data-id="${id}"`, "Connect", true)}</div><p class="li-tip">Opens their profile. Tap Connect there and send it without a note.${why ? ` Why them: ${esc(why)}.` : ""}</p>`
      : step === "request_sent"
        ? `<div class="li-acts">${act(`data-act="li-step" data-id="${id}" data-step="dropped"`, "No answer")}${act(`data-act="li-step" data-id="${id}" data-step="connected"`, "They accepted", true)}</div>`
        : `<div class="li-acts">${act(`data-act="li-step" data-id="${id}" data-step="dropped"`, "Remove")}${act(`data-act="li-like" data-id="${id}"`, "Like their posts", true)}</div><p class="li-tip">Opens their recent posts. Like one or two; no messages from here.</p>`;
    return `<div class="li-item${open ? " open" : ""}">${line}${actions}</div>`;
  };
  const head = tab === "to_connect" ? `<p class="li-head">${li.cap ? `${list.length} today · up to ${li.cap} a day${li.waiting ? ` · ${li.waiting} more on the next days` : ""}` : ""}</p>` : "";
  return head + (list.length ? `<div class="lead-rows li-rows">${list.map(row).join("")}</div>` : `<p class="pb-empty">${esc(LI_EMPTY[tab] || LI_EMPTY.to_connect)}</p>`);
}
// ---------- Clients, Visibility, Events (27 Nov 2026) ----------
const pbClientOf = (itemId) => { const cid = S.pb?.client_updates?.[String(itemId)]; return cid ? (S.pb.clients || []).find((c) => c.id === cid) : null; };
const pbSeg = (act, list, cur) => list.map(([id, label, n]) => `<button type="button" data-act="${act}" data-tab="${id}" aria-pressed="${cur === id}">${label}${n ? `<span>${n}</span>` : ""}</button>`).join("");
const pbShell = (label, chips, body) => `<div class="rf em pb-page"><header class="rf-top"><nav class="own-seg" aria-label="${label}">${chips}</nav></header><div class="pb">${body}</div></div>`;
function pbForm(id, title, fields, submit = "Add") {
  if (S.pbForm !== id) return "";
  return `<section class="pb-rules"><div class="pb-rules-h"><b>${title}</b><button type="button" class="pb-link" data-act="pb-form-close">Close</button></div>
    <form class="pb-form" data-pbform="${esc(id)}">${fields.map((f) => `<label class="${f.half ? "half" : ""}"><span>${f.label}</span>${f.options
      ? `<select name="${f.name}">${f.options.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("")}</select>`
      : f.area ? `<textarea name="${f.name}" rows="2" maxlength="${f.max || 600}" placeholder="${esc(f.ph || "")}"></textarea>`
      : `<input name="${f.name}" ${f.type ? `type="${f.type}"` : ""} ${f.req ? "required" : ""} maxlength="${f.max || 200}" placeholder="${esc(f.ph || "")}" autocomplete="off">`}</label>`).join("")}
    <div class="pb-btns"><button type="button" class="pb-btn" data-act="pb-form-close">Cancel</button><button type="submit" class="pb-btn pri">${submit}</button></div></form></section>`;
}
const pbRow = (attrs, ic, title, sub, pill, on) => `<div class="pb-blk"><button type="button" class="pb-it" ${attrs}><span class="pb-ic">${pbSvg(ic)}</span><span class="pb-rm"><b>${esc(title)}</b><small>${esc(sub)}</small></span>${pill ? `<span class="pb-pill${on ? " on" : ""}">${esc(pill)}</span>` : `<span class="pb-chev">›</span>`}</button></div>`;
const pbStepCards = (groups) => groups.map(([phase, list]) => `<p class="pb-phase">${phase}</p><div class="pb-steps">${list.map(([day, title, what, who, live]) => `<div class="pb-step${live ? "" : " off"}"><span class="pb-sday">${day}</span><span class="pb-smain"><b>${title}</b><small>${what}</small><span class="pb-schips"><span class="pb-sc${/you/i.test(who) ? " you" : ""}">${who}</span><span class="pb-sc ${live ? "live" : "plan"}">${live ? "Runs today" : "Not built yet"}</span></span></span></div>`).join("")}</div>`).join("");

// How far ahead an event is (sir, 2 Dec: "not tell me there is an event tomorrow, but next week or 2 weeks later or 2 months later").
function evAhead(e) {
  if (!e.starts_on) return "";
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const days = Math.round((Date.parse(e.starts_on + "T00:00:00Z") - Date.parse(today + "T00:00:00Z")) / 86400000);
  if (days < 0) return (e.ends_on || e.starts_on) >= today ? "On now" : "";
  if (days < 7) return "This week";
  if (days < 14) return "Next week";
  if (days < 56) return `In ${Math.floor(days / 7)} weeks`;
  const m = Math.round(days / 30);
  return m <= 1 ? "Next month" : `In ${m} months`;
}
const EV_STATE = { suggested: "Upcoming", planned: "Upcoming", shortlist: "Shortlisted", budget: "Budget waiting", booked: "Booked", skipped: "Rejected", done: "Attended" };
// Events in the next six months only (sir, 2 Dec: "More than that its not useful"); undated ones stay until dated.
const evToday = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const evIn6 = (e) => { const t = evToday(), end = new Date(Date.now() + 183 * 864e5).toISOString().slice(0, 10); return !e.starts_on || ((e.ends_on || e.starts_on) >= t && e.starts_on <= end); };
// An event the agent found shows once a web page names it, with that page as its link (sir, 3 Dec: "visible somewhere with a link").
const evHost = (e) => /^https?:\/\//.test(e.url || "") ? new URL(e.url).hostname.replace(/^www\./, "") : "";
const evOpen = (e) => !["done", "skipped"].includes(e.status) && evIn6(e) && (e.origin === "you" || !["planned", "suggested", "budget"].includes(e.status) || Boolean(evHost(e)));
const evSort = (a, b) => (a.starts_on || "9").localeCompare(b.starts_on || "9");
const evPinned = (e) => e.lat && e.lat !== "-" && !isNaN(Number(e.lat));
function eventsCards() {
  const evs = S.pb?.events || [], up = evUniq(evs.filter(evOpen).sort(evSort)), n = (st) => evs.filter((e) => e.status === st && (st === "done" || evIn6(e))).length;
  const dec = up.filter(evUndecided);
  return statCard("events", "upcoming", "To decide", dec.length, "next 6 months", dec[0] ? `Next: ${dec[0].name}${evWhen(dec[0]) ? ` · ${evWhen(dec[0])}` : ""}` : "")
    + statCard("events", "shortlist", "Shortlist", n("shortlist"), "shortlisted", "")
    + statCard("events", "booked", "Booked", n("booked"), "booked", "")
    + statCard("events", "done", "Attended", n("done"), "attended", "")
    + statCard("events", "calendar", "Calendar", up.filter((e) => e.starts_on).length, "dated", "")
    + statCard("events", "map", "Map", up.filter(evPinned).length, "on the map", `${up.filter((e) => /^(online|virtual)$/i.test(e.where_text || "")).length} online`);
}
// City, country only (no venue, no "Not specified", no repeats) for lists (sir, 3 Dec: "text everywhere").
function evCity(e) {
  if (/^(online|virtual)$/i.test(e.where_text || "")) return "Online";
  const parts = [...new Map(String(e.where_text || "").split(/\s*,\s*/).filter((p) => p && !/not specified|tbc|tba/i.test(p)).map((p) => [p.toLowerCase(), p])).values()];
  return parts.slice(-2).join(", ");
}
// A calendar tile: month over day (sir, 3 Dec: "put a date as a date format").
function evTile(e) {
  if (!e.starts_on) return `<span class="ev-tile none"><i>Date</i><b>—</b></span>`;
  const d = new Date(e.starts_on + "T12:00:00Z");
  return `<span class="ev-tile"><i>${d.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" })}</i><b>${d.getUTCDate()}</b></span>`;
}
// Booked and shortlisted events from 14 days before they start until they end (sir, 3 Dec: "inform me 2 weeks prior ... so that we start preparing").
const evUndecided = (e) => ["planned", "suggested", "budget"].includes(e.status);
function evSoon() {
  const t = evToday(), lim = new Date(Date.parse(t + "T00:00:00Z") + 21 * 864e5).toISOString().slice(0, 10);
  return evUniq((S.pb?.events || []).filter((e) => !["skipped", "done"].includes(e.status) && e.starts_on && e.starts_on <= lim && (e.ends_on || e.starts_on) >= t).sort(evSort));
}
function evStatus(e) {
  const cur = ["planned", "suggested"].includes(e.status) ? "planned" : e.status, opts = [["planned", "Not decided"], ["shortlist", "Shortlisted"], ["booked", "Booked"], ["done", "Attended"], ["skipped", "Rejected"]];
  const tick = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
  return `<div class="ev-stat-w"><button type="button" class="ev-stat ${cur}" data-act="ev-stat-menu" aria-expanded="${S.evStatMenu === e.id}">${esc((opts.find(([k]) => k === cur) || [, "Not decided"])[1])}<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
    ${S.evStatMenu === e.id ? `<div class="ev-menu" role="menu">${opts.map(([k, l]) => `<button type="button" role="menuitemradio" aria-checked="${k === cur}" data-act="ev-status" data-status="${k}" data-busy="…">${l}${k === cur ? tick : ""}</button>`).join("")}</div>` : ""}</div>`;
}
function evDays(e) {
  const d = Math.round((Date.parse(e.starts_on + "T00:00:00Z") - Date.parse(evToday() + "T00:00:00Z")) / 864e5);
  return d < 0 ? "On now" : d === 0 ? "Today" : d === 1 ? "Tomorrow" : `In ${d} days`;
}
function evRemind() {
  const soon = evSoon();
  if (!soon.length) return "";
  return `<div class="ev-remind"><p class="ev-remind-h">Next 3 weeks · ${soon.length}</p>${soon.map((e) => { const p = e.prep || [], done = p.filter((x) => x[2] === "Done").length;
    const [what, warn] = evUndecided(e) ? ["Not decided", true] : e.status === "shortlist" ? ["Shortlisted · not booked", true] : [p.length ? `Booked · prep ${done}/${p.length}` : "Booked · no prep yet", p.length === 0 || done < p.length];
    return `<button type="button" class="ev-row" data-act="ev-go" data-id="${e.id}">${evTile(e)}<span class="ev-rm"><b>${esc(e.name)}</b><small class="${warn ? "ev-warn" : ""}">${esc(what)}</small></span><span class="ev-days">${esc(evDays(e))}</span></button>`; }).join("")}</div>`;
}
// The same event found twice (same dates, same city) shows once.
const evUniq = (list) => { const seen = new Set(); return list.filter((e) => { const k = e.starts_on ? `${e.starts_on}|${e.ends_on}|${evCity(e).toLowerCase()}` : `n${e.id}`; return seen.has(k) ? false : seen.add(k); }); };
// An event's dates as words ("12–14 May 2027"); its own text when it has no dates.
function evWhen(e) {
  if (!e.starts_on) return e.when_text || "";
  const d = (x, o) => new Date(x + "T12:00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", ...o });
  const a = e.starts_on, b = e.ends_on || a;
  if (a === b) return d(a, { day: "numeric", month: "short", year: "numeric" });
  return a.slice(0, 7) === b.slice(0, 7) ? `${d(a, { day: "numeric" })}–${d(b, { day: "numeric", month: "short", year: "numeric" })}` : `${d(a, { day: "numeric", month: "short" })} – ${d(b, { day: "numeric", month: "short", year: "numeric" })}`;
}
// Events › Map (sir, 2 Dec): every upcoming event with a place, on OpenStreetMap; tap a pin to open it.
function evMapDraw() {
  const box = $("ev-map");
  if (!window.L) {
    if (!document.getElementById("leaflet-css")) {
      document.head.insertAdjacentHTML("beforeend", `<link id="leaflet-css" rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">`);
      const s = document.createElement("script"); s.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"; s.onload = () => $("ev-map") && evMapDraw(); document.head.appendChild(s);
    }
    return;
  }
  const pins = (S.pb?.events || []).filter((e) => evOpen(e) && evPinned(e));
  const map = L.map(box, { zoomControl: true, attributionControl: true, worldCopyJump: true }).setView([20, 30], 1);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "© OpenStreetMap" }).addTo(map);
  const marks = pins.map((e) => L.circleMarker([Number(e.lat), Number(e.lon)], { radius: 8, weight: 2, color: "#fff", fillColor: e.status === "booked" ? "#16a34a" : e.status === "shortlist" ? "#f59e0b" : "#2563eb", fillOpacity: 1 })
    .addTo(map).bindTooltip(`${esc(e.name)}<br>${esc(evWhen(e))}`).on("click", () => { S.evOpen = e.id; S.evTab = "overview"; window.scrollTo({ top: 0 }); render(); }));
  if (marks.length) map.fitBounds(L.featureGroup(marks).getBounds().pad(0.3), { maxZoom: 5 });
}
// Events › Calendar (sir, 30 Nov): the month, a dot on each day with an event, then that month's events.
function evCalendar(evs, row) {
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }), ym = /^\d{4}-\d{2}$/.test(S.evMonth || "") ? S.evMonth : today.slice(0, 7);
  const [y, m] = ym.split("-").map(Number), first = new Date(Date.UTC(y, m - 1, 1)), days = new Date(Date.UTC(y, m, 0)).getUTCDate(), lead = (first.getUTCDay() + 6) % 7;
  const key = (n) => `${ym}-${String(n).padStart(2, "0")}`, on = (day) => evs.filter((e) => e.status !== "skipped" && e.starts_on && e.starts_on <= day && (e.ends_on || e.starts_on) >= day);
  const shift = (k) => { const t = new Date(Date.UTC(y, m - 1 + k, 1)); return t.toISOString().slice(0, 7); };
  const cells = Array.from({ length: lead }, () => `<span class="ev-cell off"></span>`).concat(Array.from({ length: days }, (_, i) => {
    const day = key(i + 1), here = on(day);
    return `<span class="ev-cell${day === today ? " today" : ""}${here.length ? " has" : ""}" title="${esc(here.map((e) => e.name).join(", "))}"><b>${i + 1}</b>${here.length ? "<i></i>" : ""}</span>`; })).join("");
  // Below the month: every event of the next six months, by month (sir, 2 Dec: "Calendar is empty").
  const all = evUniq(evs.filter((e) => e.starts_on && evOpen(e)).sort(evSort)), months = [...new Set(all.map((e) => e.starts_on.slice(0, 7)))];
  const undated = evs.filter((e) => !e.starts_on && evOpen(e)).length;
  return `<div class="ev-cal"><div class="ev-cal-h"><button type="button" class="ld-step" data-act="ev-month" data-v="${shift(-1)}" aria-label="Previous month">‹</button>
      <b>${esc(first.toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }))}</b><button type="button" class="ld-step" data-act="ev-month" data-v="${shift(1)}" aria-label="Next month">›</button></div>
    <div class="ev-grid">${["M", "T", "W", "T", "F", "S", "S"].map((d) => `<span class="ev-dow">${d}</span>`).join("")}${cells}</div></div>
    ${months.length ? months.map((k) => `<div class="pb-sh"><h2>${esc(new Date(k + "-01T12:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }))}</h2></div>${all.filter((e) => e.starts_on.slice(0, 7) === k).map(row).join("")}`).join("") : `<p class="pb-empty">No dated events.</p>`}
    ${undated ? `<p class="pb-hint">${undated} undated</p>` : ""}`;
}
function eventsPage() {
  const evs = S.pb?.events || [], open = evs.find((e) => e.id === S.evOpen);
  if (open) {
    const tab = ["overview", "meet", "meetings", "prep"].includes(S.evTab) ? S.evTab : "overview";
    let body = "";
    const [why, src] = String(open.note || "").split(/\s*Dates from\s+/);
    const site = /^https?:\/\//.test(open.url || "") ? open.url : "", reg = /^https?:\/\//.test(open.register_url || "") ? open.register_url : "";
    const links = site || reg ? `<div class="ev-links">${site ? `<a class="pb-btn" href="${esc(site)}" target="_blank" rel="noopener">Website</a>` : ""}<a class="pb-btn pri" href="${esc(reg || site)}" target="_blank" rel="noopener">Register</a></div>` : "";
    const place = [...new Map(String(open.where_text || "").split(/\s*,\s*/).filter((p) => p && !/not specified|tbc|tba/i.test(p)).map((p) => [p.toLowerCase(), p])).values()].join(", ");
    const src2 = !site && /^https?:\/\//.test(src || "") ? `<a href="${esc(src)}" target="_blank" rel="noopener">${esc(new URL(src).hostname.replace(/^www\./, ""))}</a>` : "";
    if (tab === "overview") body = [["calendar", [evWhen(open), open.time_text].filter(Boolean).join(" · "), evAhead(open)], ["pin", place], ["tag", open.kind], ["user", open.who], ["cash", open.cost]]
        .filter(([, v]) => v).map(([ic, v, sub]) => `<div class="ev-fact">${pbSvg(ic)}<span>${esc(v)}${sub ? `<small>${esc(sub)}</small>` : ""}</span></div>`).join("")
      + links
      + (why ? `<p class="ev-why">${esc(why)}</p>` : "") + (open.result ? `<p class="ev-why"><b>Result</b> ${esc(open.result)}</p>` : "") + (src2 ? `<p class="ev-why">Source ${src2}</p>` : "");
    else if (tab === "meet") body = (open.to_meet || []).length ? open.to_meet.map((m) => `<div class="pb-blk"><div class="pb-it static"><span class="pb-ic">${pbSvg("user")}</span><span class="pb-rm"><b>${esc(m.company)}</b><small>${esc([m.person, m.title, m.play].filter(Boolean).join(" · "))}</small></span><button type="button" class="pb-pill" data-act="ev-meet-add" data-company="${esc(m.company)}" data-person="${esc(m.person)}" data-play="${esc(m.play)}" data-busy="…">Add</button></div></div>`).join("")
        : `<p class="pb-empty">No leads or named accounts here yet.</p>`;
    else if (tab === "meetings") body = pbForm(`meeting:${open.id}`, "Add a meeting", [{ name: "account", label: "Company", req: true }, { name: "person", label: "Person" }, { name: "when", label: "When", half: true, ph: "Day 1 · 11:00" }, { name: "play", label: "Play", half: true, ph: "R1", max: 8 }])
      + (open.meetings.length ? open.meetings.map(([when, acc, person, play, stt, , due], i) => `<div class="pb-blk"><div class="pb-it static mrow"><span class="pb-mt">${esc(when || "—")}</span><span class="pb-rm"><b>${esc(acc)}</b><small>${esc([person, play].filter(Boolean).join(" · "))}</small>${stt === "Held" && due ? `<small class="${due === "overdue" ? "pb-late" : "pb-due"}">${due === "overdue" ? "Follow-up overdue" : `Follow up by ${esc(new Date(due).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }))}`}</small>` : ""}</span><button type="button" class="pb-pill${["Confirmed", "Held", "Followed up"].includes(stt) ? " on" : ""}" data-act="ev-meet" data-i="${i}" title="Tap to change">${esc(stt)}</button></div></div>`).join("") : `<p class="pb-empty">No meetings yet.</p>`)
      + (S.pbForm === `meeting:${open.id}` ? "" : `<button type="button" class="pb-addline" data-act="pb-form" data-form="meeting:${open.id}">+ Add a meeting</button>`);
    else body = pbForm(`prep:${open.id}`, "Add a prep item", [{ name: "what", label: "What", req: true, ph: "Visas, booth, slides…" }, { name: "detail", label: "Detail" }])
      + (open.prep.length ? open.prep.map(([what, detail, stt], i) => `<div class="pb-blk"><button type="button" class="pb-it" data-act="ev-prep" data-i="${i}"><span class="pb-ic">${pbSvg(stt === "Done" ? "check" : "clock")}</span><span class="pb-rm"><b>${esc(what)}</b><small>${esc(detail || "")}</small></span><span class="pb-pill${stt === "Done" ? " on" : ""}">${esc(stt)}</span></button></div>`).join("") : `<p class="pb-empty">Nothing to prepare yet.</p>`)
      + (S.pbForm === `prep:${open.id}` ? "" : `<button type="button" class="pb-addline" data-act="pb-form" data-form="prep:${open.id}">+ Add a prep item</button>`);
    return pbShell("Event", pbSeg("ev-tab", [["overview", "Overview"], ["meet", "Who to meet", (open.to_meet || []).length], ["meetings", "Meetings", open.meetings.length], ["prep", "Prep", open.prep.length]], tab),
      `<div class="ev-head">${evTile(open)}<div class="ev-hm"><h2 class="pb-ptitle">${esc(open.name)}</h2>${evStatus(open)}</div></div>${body}`);
  }
  // Events opens like the other sections (sir, 30 Nov): Upcoming, Booked and Done as cards, then what needs your OK.
  const sub = subOf();
  const decide = (e) => `<div class="ev-drow">${row(e)}<div class="ev-dact"><button type="button" class="ev-dbtn" data-act="ev-status" data-id="${e.id}" data-status="skipped">Reject</button><button type="button" class="ev-dbtn pri" data-act="ev-status" data-id="${e.id}" data-status="shortlist">Shortlist</button></div></div>`;
  const row = (e) => { const st = ["planned", "suggested"].includes(e.status) ? "" : EV_STATE[e.status];
    return `<button type="button" class="ev-row" data-act="ev-open" data-id="${e.id}">${evTile(e)}<span class="ev-rm"><b>${esc(e.name)}</b><small>${esc([evCity(e), evAhead(e), evHost(e)].filter(Boolean).join(" · "))}</small></span>${st ? `<span class="ev-st ${e.status}">${esc(st)}</span>` : ""}</button>`; };
  if (!sub) {
    const budget = evUniq(evs.filter((e) => evOpen(e) && evUndecided(e)).sort(evSort));
    const es = S.pb?.event_search || {}, busy = es.result === "Searching" || !es.last;
    const line = `<div class="em-day ev-search"><p class="em-day-n">${busy ? "<b>Searching now</b>" : `<b>Last search</b> ${es.last ? esc(new Date(es.last).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })) : ""}${es.result ? ` · ${esc(es.result)}` : ""}`}</p>
      <button type="button" class="pb-btn" data-act="ev-search" data-busy="…" ${busy ? "disabled" : ""}>${busy ? "Searching…" : "Search now"}</button></div>`;
    return masterPage(eventsCards(), `To decide${budget.length ? ` · ${budget.length}` : ""}`, line + (budget.length ? budget.map(decide).join("") : `<p class="pb-empty">Nothing to decide.</p>`), "", evRemind());
  }
  if (sub === "calendar") return subPage("events", "", evCalendar(evs, row));
  if (sub === "map") { const up = evs.filter(evOpen).sort(evSort), online = up.filter((e) => /^(online|virtual)$/i.test(e.where_text || "")), placing = up.filter((e) => !e.lat && !online.includes(e)).length;
    return subPage("events", "", `<div id="ev-map" class="ev-map"></div>${placing ? `<p class="pb-hint">${placing} being placed</p>` : ""}${online.length ? `<div class="pb-sh"><h2>Online · ${online.length}</h2></div>${online.map(row).join("")}` : ""}`); }
  const list = evUniq(evs.filter((e) => sub === "done" ? e.status === "done" : sub === "booked" ? e.status === "booked" && evIn6(e) : sub === "shortlist" ? e.status === "shortlist" && evIn6(e) : evOpen(e) && evUndecided(e)).sort(evSort));
  return subPage("events", "",
    pbForm("event", "Add an event", [{ name: "name", label: "Name", req: true, ph: "Big 5 Construct Qatar" }, { name: "starts", label: "Starts", half: true, type: "date" }, { name: "ends", label: "Ends", half: true, type: "date" }, { name: "where", label: "Where", ph: "Doha" },
      { name: "kind", label: "Kind", half: true, options: [["Trade show", "Trade show"], ["Visit", "Plant or site visit"], ["Webinar", "Webinar"], ["Virtual", "Virtual event"], ["Meeting", "Meeting"], ["Event", "Other"]] }, { name: "plays", label: "For plays", half: true, ph: "R1 · B1", max: 60 },
      { name: "cost", label: "Cost", ph: "Booth ₹6.8L + travel" }, { name: "note", label: "Why go", area: true }])
    + (list.length ? list.map(sub === "upcoming" ? decide : row).join("")
      : `<p class="pb-empty">${{ done: "None attended", booked: "None booked", shortlist: "None shortlisted", upcoming: "Nothing to decide" }[sub] || "None"}</p>`));
}

const CL_RHYTHM = [["Every week", [["Monday", "Update email", "One short email per client project: three numbers and a line on the value we added. You give the numbers; Gemini drafts; you approve.", "You + agent", true],
    ["Monday", "Numbers straight from VITALS", "The agent reads the week's numbers and the latest scan image itself.", "Agent", false],
    ["If unopened twice", "A short call", "The agent flags it; you call.", "You", false]]],
  ["Every month", [["First Monday", "Review meeting", "20 minutes: numbers against plan, what's next.", "You", true], ["Month end", "Value so far", "One page: issues caught, days saved, since we started.", "Agent", false]]],
  ["Every quarter", [["Quarter start", "Their next project", "Ask about the next launch; offer a free POC.", "You", true], ["When it's going well", "Case study and one intro", "Feature the project with their sign-off; ask for one introduction.", "You", true]]]];
function pbContactForm(c) {
  return `<form class="pb-form" data-pbform="contact:${c.id}" style="margin-top:6px"><p class="pb-hint" style="grid-column:1/-1;margin:0">No email, phone or LinkedIn for ${esc(c.name)} yet. Add any one and their weekly update goes there.</p>
    <label class="half"><span>Contact</span><input name="contact" value="${esc(c.contact || "")}" maxlength="120"></label><label class="half"><span>Email</span><input name="email" type="email" maxlength="200"></label>
    <label class="half"><span>Phone (WhatsApp)</span><input name="phone" maxlength="40" placeholder="+91 …"></label><label class="half"><span>LinkedIn</span><input name="linkedin" maxlength="300" placeholder="https://www.linkedin.com/in/…"></label>
    <div class="pb-btns one"><button type="submit" class="pb-btn pri">Save contact</button></div></form>`;
}
// An open client (sir, 3 Dec): existing or previous, every contact who gets our news, and for existing clients the weekly project update.
function clDetail(c, prev) {
  const tick = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
  const opts = [["existing", "Existing client"], ["previous", "Previous client"]], cur = c.status || "existing";
  const chip = `<div class="ev-stat-w"><button type="button" class="ev-stat ${cur === "existing" ? "booked" : ""}" data-act="cl-stat-menu" data-id="${c.id}" aria-expanded="${S.clStatMenu === c.id}">${esc(opts.find(([k]) => k === cur)[1])}<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
    ${S.clStatMenu === c.id ? `<div class="ev-menu" role="menu">${opts.map(([k, l]) => `<button type="button" role="menuitemradio" aria-checked="${k === cur}" data-act="cl-status" data-id="${c.id}" data-status="${k}">${l}${k === cur ? tick : ""}</button>`).join("")}</div>` : ""}</div>`;
  const people = (c.contacts || []).map((x) => `<div class="cl-person"><span class="cl-pm"><b>${esc(x.name || x.email)}</b><small>${esc([x.role, x.name ? x.email : ""].filter(Boolean).join(" · "))}</small></span>${x.role === "Main contact" ? "" : `<button type="button" class="cl-x" data-act="cl-contact-del" data-id="${c.id}" data-email="${esc(x.email)}" aria-label="Remove ${esc(x.email)}">×</button>`}</div>`).join("");
  const add = pbForm(`ccontact:${c.id}`, "Add a contact", [{ name: "name", label: "Name", half: true, ph: "Anita Rao" }, { name: "role", label: "Role", half: true, ph: "Projects head" }, { name: "email", label: "Email", req: true, type: "email", ph: "name@company.com" }]);
  return `<div class="pb-body cl-detail">${chip}
    <p class="cl-h">${prev ? "News every week" : "News every month · project update every week"}</p>${people || `<p class="pb-hint">No one yet.</p>`}
    ${add || `<button type="button" class="pb-addline" data-act="pb-form" data-form="ccontact:${c.id}">+ Add a contact</button>`}
    ${prev ? "" : pbForm(`update:${c.id}`, "This week's update", [{ name: "v1", label: "Number", half: true, req: true, ph: "96%", max: 60 }, { name: "l1", label: "What it is", half: true, req: true, ph: "of spaces captured", max: 60 },
          { name: "v2", label: "Number", half: true, ph: "+2 days", max: 60 }, { name: "l2", label: "What it is", half: true, ph: "ahead of plan", max: 60 }, { name: "v3", label: "Number", half: true, ph: "14", max: 60 }, { name: "l3", label: "What it is", half: true, ph: "clashes caught", max: 60 },
          { name: "note", label: "What happened and the value", area: true, ph: "Level 15 slab is 2 days ahead; 14 sleeve clashes caught before the pour." }], "Draft the email")
          + (!c.channel ? pbContactForm(c) : S.pbForm === `update:${c.id}` ? "" : `<div class="pb-body"><button type="button" class="pb-btn pri" style="width:100%" data-act="pb-form" data-form="update:${c.id}">Write this week's update</button></div>`)}</div>`;
}
function clientsPage(forceTab) {
  const pb = S.pb || {}, clients = pb.clients || [], updates = pb.client_updates || {};
  const pending = SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => updates[String(i.id)] && i.state === "pending").map((i) => ({ key: `e${i.id}`, i }));
  const tab = forceTab || (["week", "clients", "previous", "rhythm"].includes(S.clTab) ? S.clTab : "week");
  let body = "";
  const ready = SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => updates[String(i.id)] && i.state === "approved" && i.channel !== "Email");
  const readyHtml = ready.length ? `<p class="pb-phase">Approved · ready to send</p>` + ready.map((i) => { const c = pbClientOf(i.id);
    return `<div class="pb-rrow"><div class="pb-rhead"><span class="pb-rmain"><b>${esc(i.title)}</b><small class="pb-rval">To ${esc(c?.contact || c?.name || "")} on ${esc(i.channel)}</small></span><button type="button" class="pb-btn pri" style="height:36px;padding:0 12px" data-act="cl-send" data-id="${i.id}" data-busy="…">${i.channel === "WhatsApp" ? "Open WhatsApp" : "Copy, open LinkedIn"}</button></div></div>`; }).join("") : "";
  if (tab === "week") body = readyHtml + (pending.length ? `<p class="pb-hint" style="margin-top:12px">Approve them here. Email updates go out with Outlook from Outreach → Email → Approved; WhatsApp and LinkedIn ones show above, one tap to send.</p>` + pending.map((w, n) => pbWaitRow(w, (pending[n + 1] || pending[n - 1] || {}).key)).join("")
    : `<p class="pb-empty">No updates waiting. Open Clients and tap “Write this week's update”.</p>`);
  else if (tab === "clients" || tab === "previous") {
    const prev = tab === "previous", list = clients.filter((c) => (c.status || "existing") === (prev ? "previous" : "existing"));
    body = pbForm("client", prev ? "Add a previous client" : "Add a client project", [{ name: "name", label: "Client", req: true, ph: "My Home" }, { name: "project", label: "Project", ph: "Vyoma towers" },
      { name: "service", label: "Offering", options: SERVICES.map((x) => [x.id, x.name]) }, { name: "status", label: "Client", options: prev ? [["previous", "Previous client"], ["existing", "Existing client"]] : [["existing", "Existing client"], ["previous", "Previous client"]] },
      { name: "contact", label: "Contact", half: true, ph: "Srinivas M" }, { name: "email", label: "Email", half: true, ph: "name@company.com" },
      { name: "phone", label: "Phone (WhatsApp)", half: true, ph: "+91 98480 12345" }, { name: "linkedin", label: "LinkedIn", half: true, ph: "https://www.linkedin.com/in/…" }, { name: "country", label: "Country", ph: "India" }])
    + (list.length ? list.map((c) => { const lu = c.last_update, open = S.clOpen === c.id, n = (c.contacts || []).length;
      const sub = [svc(c.service)?.name || c.service, n ? `${n} ${n === 1 ? "contact" : "contacts"}` : "no contact", prev && c.last_news ? `last news ${new Date(c.last_news).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })}` : ""].filter(Boolean).join(" · ");
      const pill = !n && !c.channel ? `<span class="pb-pill warn">Needs a contact</span>` : prev ? `<span class="pb-pill${c.news_sent ? " on" : ""}">${c.news_sent ? `${c.news_sent} sent` : "News weekly"}</span>`
        : c.overdue_days ? `<span class="pb-pill warn">No update for ${c.overdue_days} days</span>` : `<span class="pb-pill${lu?.state === "done" ? " on" : ""}">${lu ? { pending: "Update waiting", approved: "Update approved", done: "Update sent", rejected: "Update rejected" }[lu.state] || "Update drafted" : "No update yet"}</span>`;
      return `<div class="pb-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="cl-open" data-id="${c.id}"><span class="pb-ic">${pbSvg("user")}</span><span class="pb-rm"><b>${esc(c.name)}${c.project ? " · " + esc(c.project) : ""}</b><small>${esc(sub)}</small></span>${pill}</button>
        ${open ? clDetail(c, prev) : ""}</div>`; }).join("")
      : `<p class="pb-empty">${prev ? "No previous clients yet. Tap + to add one." : "No client projects yet. Tap + to add one."}</p>`);
  }
  else body = `<div class="pb-why"><b>Why</b><p>Clients who see the value every week renew, give us their next project and introduce us. Their next project is the cheapest one we will ever win.</p></div>` + pbStepCards(CL_RHYTHM);
  if (forceTab) return body;
  return pbShell("Clients", pbSeg("cl-tab", [["week", "This week", pending.length], ["clients", "Clients", clients.length], ["rhythm", "Rhythm"]], tab), body);
}

const VIS_SOURCES = [["Reddit", "Engineers ask and answer here; AI tools quote it often."], ["LinkedIn articles", "Long posts from our team are quoted for how-to questions."], ["YouTube", "Short walkthroughs are quoted for “how do I” questions."],
  ["Industry directories", "PCI, ICI and BIM directories are where AI tools look for who does what."], ["Trade press", "News items make us a named source."], ["Review sites", "G2 and Capterra profiles for XIM."]];
// An answer page the agent wrote (sir, 1 Dec): you approve it, the team publishes it on voxel1.com and adds its link.
function aeoPage(x) {
  const open = S.apOpen === x.id, q = (S.pb?.questions || []).find((y) => y.id === x.question_id);
  const pill = x.status === "Live" ? " on" : "";
  let body = "";
  if (open && S.apEdit === x.id) body = `<form class="pb-body" id="ap-form" data-id="${x.id}"><label class="px-field"><span>Title</span><input id="ap-title" maxlength="120" value="${esc(x.title)}"></label>
      <label class="px-field"><span>Page</span><textarea id="ap-body" rows="16">${esc(x.body)}</textarea></label><p class="px-hint px-err" id="ap-err" hidden></p>
      <div class="pb-btns"><button type="button" class="pb-btn" data-act="ap-cancel">Cancel</button><button type="submit" class="pb-btn pri" data-busy="Saving…">Save and approve</button></div></form>`;
  else if (open) body = `<div class="pb-body">${q ? `<p class="pb-hint">Answers: “${esc(q.text)}”${q.checks?.Gemini?.named_instead ? ` · Gemini names ${esc(q.checks.Gemini.named_instead)} today` : ""}</p>` : ""}
      <div class="em-paper"><div class="em-text"><b>${esc(x.title)}</b><br><br>${esc(x.body).replace(/\n/g, "<br>")}</div></div>
      ${x.status === "To approve" ? `<div class="pb-btns"><button type="button" class="pb-btn" data-act="ap-edit" data-id="${x.id}">Edit</button><button type="button" class="pb-btn" data-act="ap-act" data-op="redo" data-id="${x.id}" data-busy="…">Write again</button><button type="button" class="pb-btn pri" data-act="ap-act" data-op="approve" data-id="${x.id}" data-busy="Approving…">Approve</button></div>`
        : x.status === "Ready to publish" ? `<p class="pb-hint">Approved. voxel1.com publishes it by itself at <b>voxel1.com/answers/${esc(x.slug || "")}</b>; this turns Live once the page is seen there${x.checked_at ? ` (last looked ${esc(new Date(x.checked_at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }))})` : ""}. The weekly Gemini check then shows whether Voxel1 is named.</p>
          <div class="pb-btns"><button type="button" class="pb-btn" data-act="ap-edit" data-id="${x.id}">Edit</button><button type="button" class="pb-btn" data-act="ap-copy" data-id="${x.id}">Copy page</button></div>`
        : x.url ? `<p class="pb-hint"><a href="${esc(safeUrl(x.url) || "#")}" target="_blank" rel="noopener noreferrer">${esc(x.url)} ↗</a></p>` : ""}</div>`;
  return `<div class="pb-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="ap-open" data-id="${x.id}"><span class="pb-ic">${pbSvg("file")}</span><span class="pb-rm"><b>${esc(x.title)}</b><small>Answer page${x.play ? " · " + esc(x.play) : ""}</small></span><span class="pb-pill${pill}">${esc(x.status)}</span></button>${body}</div>`;
}
function visibilityPage(forceTab) {
  const pb = S.pb || {}, qs = pb.questions || [], pages = pb.pages || [], engines = pb.engines || [];
  const tab = forceTab || (["questions", "pages", "sources", "search"].includes(S.visTab) ? S.visTab : "questions");
  let body = "";
  if (tab === "questions") {
    const checked = qs.filter((q) => q.checks.Gemini), named = checked.filter((q) => q.checks.Gemini.named);
    body = `<div class="pb-why"><b>${checked.length ? `Gemini names Voxel1 in ${named.length} of ${checked.length}` : "Nothing checked yet"}</b><p>When a buyer asks an AI tool who can do this work, is Voxel1 named? The agent writes the questions each play's buyers ask, asks them in Gemini every week and records who is named instead, so the Answer pages can win those questions. ${engines.filter((e) => !e.connected).map((e) => e.name).join(", ")} ${engines.filter((e) => !e.connected).length === 1 ? "is" : "are"} not connected yet.</p></div>`
      + pbForm("question", "Add a question buyers ask", [{ name: "text", label: "Question", req: true, max: 300, ph: "Who does precast shop drawings from India?" }, { name: "play", label: "Play", ph: "R1", max: 8 }])
      + (qs.length ? qs.map((q) => { const g = q.checks.Gemini, open = S.vqOpen === q.id;
        const chips = engines.map((e) => { const c = q.checks[e.name]; return `<span class="pb-sc ${!e.connected ? "na" : c ? (c.named ? "live" : "miss") : ""}">${e.name}${!e.connected ? " · not connected" : c ? (c.named ? " · names us" : " · not us") : " · not checked"}</span>`; }).join("");
        return `<div class="pb-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="vq-open" data-id="${q.id}"><span class="pb-ic">${pbSvg(g?.named ? "check" : "help")}</span><span class="pb-rm"><b>${esc(q.text)}</b><span class="pb-schips">${chips}</span></span>${q.play ? `<span class="pb-pill">${esc(q.play)}</span>` : "<span></span>"}</button>
          ${open ? `<div class="pb-body">${g ? `<dl class="pb-kv"><dt>Gemini said</dt><dd>${esc(g.answer)}</dd><dt>Named instead</dt><dd>${esc(g.named_instead || "No one specific")}</dd><dt>Checked</dt><dd>${esc(new Date(g.checked_at).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }))}</dd></dl>` : `<p class="pb-hint" style="margin-left:42px">Not checked yet.</p>`}
            <div class="pb-btns one" style="margin-left:42px"><button type="button" class="pb-btn pri" data-act="vq-check" data-id="${q.id}" data-busy="Asking Gemini…">Check now in Gemini</button></div></div>` : ""}</div>`; }).join("")
        : `<p class="pb-empty">The agent is writing your buyers' questions for each running play; the first answers are checked within minutes. You can add your own with +.</p>`);
  } else if (tab === "pages") body = pbForm("page", "Add an answer page", [{ name: "title", label: "Title", req: true, ph: "BBS reconciliation, step by step" }, { name: "url", label: "Link", ph: "https://voxel1.com/…" }, { name: "status", label: "Status", options: [["Drafting", "Drafting"], ["Live", "Live"], ["Updating", "Updating"]] }])
    + (pages.length ? pages.map((x) => x.body ? aeoPage(x) : `<div class="pb-blk"><div class="pb-it static"><span class="pb-ic">${pbSvg("file")}</span><span class="pb-rm"><b>${esc(x.title)}</b>${x.url ? `<small><a href="${esc(safeUrl(x.url) || "#")}" target="_blank" rel="noopener noreferrer">${esc(x.url)} ↗</a></small>` : "<small>No link yet</small>"}</span><span class="pb-pill${x.status === "Live" ? " on" : ""}">${esc(x.status)}</span></div></div>`).join("") : `<p class="pb-empty">The agent writes one page for each question where Gemini does not name Voxel1, a few minutes after it is checked.</p>`)
    + (S.pbForm === "page" ? "" : `<button type="button" class="pb-addline" data-act="pb-form" data-form="page">+ Add an answer page</button>`);
  else if (tab === "sources") body = `<p class="pb-hint" style="margin-top:12px">Where AI tools get their answers. Being here is how Voxel1 gets named. Not tracked automatically yet.</p>` + VIS_SOURCES.map(([n, why]) => `<div class="pb-blk"><div class="pb-it static"><span class="pb-ic">${pbSvg("said")}</span><span class="pb-rm"><b>${n}</b><small>${why}</small></span><span class="pb-pill">Not tracked yet</span></div></div>`).join("");
  else body = `<div class="pb-why"><b>Google Search Console is not connected</b><p>Once it is, this shows clicks, how often we are shown, where we rank for each search, and pages that are slow on phones.</p></div>`;
  if (forceTab) return body;
  return pbShell("Visibility", pbSeg("vis-tab", [["questions", "Questions", qs.length], ["pages", "Pages", pages.length], ["sources", "Sources"], ["search", "Search"]], tab), body);
}
function clientUpdatesCard() {
  const updates = S.pb?.client_updates || {}, out = SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => updates[String(i.id)]);
  const pending = out.filter((i) => i.state === "pending").length, ready = out.filter((i) => i.state === "approved" && i.channel !== "Email").length;
  return statCard("clients", "updates", "Weekly updates", pending + ready, pending ? "to approve" : "to send", `${out.filter((i) => i.state === "done" && (i.updated_at || "") > weekAgo()).length} sent this week`);
}
// Existing clients and AI visibility open like Outreach and Content (sir, 30 Nov): three cards in a row, each opening
// its page, then what is waiting for your approval.
function clientsMaster() {
  const sub = subOf(), pb = S.pb || {}, clients = pb.clients || [], updates = pb.client_updates || {};
  if (sub === "updates") return subPage("clients", "", clientsPage("week"));
  if (sub === "list") return subPage("clients", "", clientsPage("clients"));
  if (sub === "previous") return subPage("clients", "", clientsPage("previous"));
  if (sub === "rhythm") return subPage("clients", "", clientsPage("rhythm"));
  const waiting = [...SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => updates[String(i.id)] && i.state === "pending" && (i.body || "").trim()).map((i) => ({ key: `e${i.id}`, i })),
    ...clients.filter((c) => !c.channel).map((c) => ({ key: `c${c.id}`, c }))];
  return masterPage(clientsCards(), `Waiting for your approval${waiting.length ? ` · ${waiting.length}` : ""}`,
    waiting.length ? waiting.map((w, k) => pbWaitRow(w, (waiting[k + 1] || waiting[k - 1] || {}).key)).join("") : `<p class="pb-empty">Nothing to approve.</p>`);
}
function clientsCards() {
  const all = S.pb?.clients || [], clients = all.filter((c) => (c.status || "existing") === "existing"), old = all.filter((c) => c.status === "previous");
  const needs = clients.filter((c) => !c.channel || c.overdue_days).length, overdue = clients.filter((c) => c.overdue_days).length, people = old.reduce((a, c) => a + (c.contacts || []).length, 0);
  return clientUpdatesCard()
    + statCard("clients", "list", "Existing", needs, needs ? "need attention" : "all up to date", `${clients.length} ${clients.length === 1 ? "company" : "companies"} working with us`)
    + statCard("clients", "previous", "Previous", old.length, "news weekly", `${people} ${people === 1 ? "contact" : "contacts"}`)
    + statCard("clients", "rhythm", "Retention", overdue, overdue ? "updates overdue" : "none overdue", "");
}
function visibilityMaster() {
  const sub = subOf(), pb = S.pb || {}, pages = pb.pages || [];
  if (sub === "answers") return subPage("visibility", "", visibilityPage("questions"));
  if (sub === "pages") return subPage("visibility", "", visibilityPage("pages"));
  if (sub === "sources") return subPage("visibility", "", visibilityPage("sources"));
  const waiting = pages.filter((x) => x.status === "To approve");
  return masterPage(visibilityCards(true), `Waiting for your approval${waiting.length ? ` · ${waiting.length}` : ""}`,
    waiting.length ? waiting.map((x) => `<div class="pb-blk"><button type="button" class="pb-it" data-view="visibility" data-sub="pages"><span class="pb-ic">${pbSvg("file")}</span><span class="pb-rm"><b>${esc(x.title)}</b><small>Answer page · ${esc(x.status)}</small></span><span class="pb-chev">›</span></button></div>`).join("")
      : `<p class="pb-empty">Nothing to approve.</p>`);
}
function visibilityCards(sources = false) {
  const pb = S.pb || {}, qs = pb.questions || [], pages = pb.pages || [];
  const checked = qs.filter((q) => q.checks.Gemini), named = checked.filter((q) => q.checks.Gemini.named).length;
  return statCard("visibility", "answers", "AI answers", named, checked.length ? `of ${checked.length} name Voxel1` : "not checked yet", `${qs.length} questions tracked · checked every Monday`)
    + statCard("visibility", "pages", "Answer pages", pages.filter((x) => x.status === "Live").length, "live", `${pages.filter((x) => x.status === "To approve").length} to approve · ${pages.filter((x) => x.status === "Ready to publish").length} to publish`)
    + (sources ? statCard("visibility", "sources", "Sources", VIS_SOURCES.length, "places AI tools read", "Not tracked yet") : "");
}
// The agent, docked on every screen.
function pbDock() {
  const dock = $("pb-dock"); if (!dock || !S.growth) return;
  const msgs = S.pb?.messages || [], open = Boolean(S.pbChat);
  dock.classList.toggle("open", open);
  // The page behind the open agent is dimmed and blurred; a tap on it closes the agent (sir, 30 Nov).
  if ($("pb-veil")) $("pb-veil").hidden = !open;
  // The last reply no longer sits at the bottom of every screen (sir, 29 Nov): only "Thinking…" shows; the chat has the rest.
  $("pb-peek-t").textContent = S.pbBusy ? "Thinking…" : S.pbHearing ? "Writing out what you said…" : "";
  dock.classList.toggle("nopeek", !(S.pbBusy || S.pbHearing) || Boolean(document.querySelector(".own-dock, .pb-revdock")));
  $("pb-msgs").innerHTML = (msgs.length ? msgs : [{ role: "agent", text: "Tell me what to change in the plays, something you heard, or ask how anything is going." }])
    .map((m) => `<div class="pb-msg ${m.role === "you" ? "you" : "agent"}"><p>${esc(m.text)}</p></div>`).join("") + (S.pbBusy ? `<div class="pb-msg agent"><p>…</p></div>` : "");
  if (open) $("pb-msgs").scrollTop = $("pb-msgs").scrollHeight;
  const vb = $("pb-voice"); if (vb) { vb.hidden = !("speechSynthesis" in window); vb.textContent = pbVoiceOn() ? "Voice on" : "Voice off"; vb.setAttribute("aria-pressed", String(pbVoiceOn())); }
  if ($("pb-mic")) $("pb-mic").hidden = !PB_CAN_RECORD;
  const mh = $("pb-michelp"); if (mh) { mh.hidden = !(open && S.pbMicHelp); mh.innerHTML = open ? pbMicHelpHtml() : ""; }
  document.documentElement.style.setProperty("--pb-dock-h", `${dock.offsetHeight}px`);
}
// Talk to the agent and let it take you around the app (sir, 29 Nov: "I might as well use AI to help me use the app").
// What each screen holds right now, counted the way the screens count (sir, 29 Nov: the agent opened an empty
// To review screen). The agent gets these with every message, and the app will not open an empty screen.
function appCounts() {
  const leads = mergedLeads(), prev = S.lf, nLeads = (f) => { S.lf = f; const n = leads.filter(leadFilter).length; S.lf = prev; return n; };
  const o = outreachData(), posts = S.growth?.own_posts || [], li = S.pb?.linkedin?.items || [];
  const replies = (S.pb?.replies || []).filter((x) => !x.bounce), threads = Object.values(S.pb?.threads || {});
  return { leads_review: nLeads("active"), leads_approved: nLeads("approved"), named_accounts: (S.pb?.named_accounts || []).length,
    emails_approve: o.waiting.length, emails_going: o.going.length, emails_sent: o.sent.length, replies: replies.length,
    positive_replies_to_answer: threads.filter((t) => String(t.status).startsWith("Answer")).length,
    linkedin: li.filter((x) => x.stage !== "skipped").length, whatsapp: o.waTodo.length, calls: o.callTodo.length,
    posts: posts.filter((p) => p.state === "draft").length, posts_scheduled: posts.filter((p) => p.state === "approved").length,
    ads: posts.filter((p) => p.ad?.on).length, events: (S.pb?.events || []).filter((e) => !["done", "skipped"].includes(e.status)).length,
    clients: (S.pb?.clients || []).length, playbook: (S.pb?.plays || []).length };
}
function agentWhere() {
  const l = S.leadOpen && mergedLeads().find((x) => x.id === S.leadOpen);
  return { screen: S.page !== "service" ? S.page : [section(), subOf(), S.subTab].filter(Boolean).join(" / "), play: S.pbPlay || "", tab: S.pbPtab || "", lead: l ? `${l.contact_name || ""} ${l.company}`.trim() : "" };
}
function agentOpen(o) {
  const go = (view, sub = null, extra = {}) => Object.assign(S, { page: "service", view, sub, subTab: null, lead: null, leadOpen: null, companyOpen: null, menu: false, review: false, pbPlay: null }, extra);
  const T = { overview: () => go("overview"), playbook: () => go("playbook", null, { pbTab: "plays" }),
    play: () => go("playbook", null, { page: "playbook", pbTab: "plays", pbPlay: String(o.play || "").toUpperCase() || null, pbPtab: o.tab || "results" }),
    leads_review: () => go("leads", null, { lf: "active" }), leads_approved: () => go("leads", null, { lf: "approved" }), named_accounts: () => go("accounts"),
    lead: () => { const q = String(o.lead || "").toLowerCase().trim(); const l = q && mergedLeads().find((x) => `${x.contact_name || ""} ${x.company || ""}`.toLowerCase().includes(q) || (x.company && q.includes(String(x.company).toLowerCase())));
      go("leads", null, { lf: "approved", leadOpen: l ? l.id : null }); },
    emails_approve: () => go("emails", "email", { subTab: "review" }), emails_going: () => go("emails", "email", { subTab: "going" }), emails_sent: () => go("emails", "email", { subTab: "sent" }),
    replies: () => go("emails", "email", { subTab: "replies" }), linkedin: () => go("emails", "linkedin"), whatsapp: () => go("emails", "whatsapp"), calls: () => go("emails", "calls"),
    posts: () => go("content", "posts"), ads: () => go("content", "ads"), performance: () => go("content", "performance"),
    weekly_updates: () => go("clients", "updates"), clients: () => go("clients"), keep_clients: () => go("clients", "rhythm"),
    ai_answers: () => go("visibility", "answers"), answer_pages: () => go("visibility", "pages"), events: () => go("events"),
    outlook: () => go("overview", null, { page: "outlook" }), sales_team: () => go("overview", null, { page: "team" }) };
  if (!T[o.screen]) return;
  const n = appCounts()[o.screen];
  if (n === 0 && ["leads_review", "emails_approve", "emails_going", "posts", "replies", "linkedin", "whatsapp", "calls"].includes(o.screen)) {
    pbMicSay("That screen is empty right now, so I stayed here."); return;
  }
  T[o.screen](); S.pbChat = false; window.scrollTo({ top: 0 }); render();
}
const pbVoiceOn = () => { try { return localStorage.getItem("pbVoice") === "1"; } catch { return false; } };
function pbSpeak(text) {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(String(text || "").replace(/\[Attached:[^\]]*\]/g, "")); u.lang = "en-IN"; u.rate = 1.05;
  window.speechSynthesis.speak(u);
}
const PB_CAN_RECORD = Boolean(window.MediaRecorder && navigator.mediaDevices?.getUserMedia);
// The mic says what is wrong instead of blinking forever (sir, 29 Nov: "the mic just blinks and nothing happens").
// A mic problem shows in the chat, where it stays readable, not as a toast that disappears.
// When the phone blocks the mic (sir, 30 Nov: "you still haven't fixed the microphone"): the app cannot switch a blocked
// microphone back on; only the phone can. So it finds out which block it is and shows those steps only, with Try again,
// and the keyboard's own mic as a way to talk now.
const PB_MIC_STEPS = {
  site: ["Chrome has blocked the microphone for this app.", ["Tap the icon just left of the web address at the top.", "Tap Permissions, then Microphone, then Allow.",
    "If you don't see it: Chrome ⋮ menu › Settings › Site settings › Microphone › under Blocked, tap voxel1-growthengine.vercel.app › Allow."]],
  phone: ["Your phone isn't letting Chrome use the microphone.", ["Phone Settings › Apps › Chrome › Permissions › Microphone › Allow only while using the app.",
    "Swipe down from the top of the screen and check that Mic access is on."]],
  busy: ["Another app is using the microphone, or Mic access is off.", ["Close any call or recording app.", "Swipe down from the top of the screen and check that Mic access is on."]],
  none: ["No microphone was found on this device.", []],
};
async function pbMicBlocked(err) {
  let state = "";
  try { state = (await navigator.permissions.query({ name: "microphone" })).state; } catch { /* not every browser says */ }
  const kind = err?.name === "NotFoundError" ? "none" : err?.name === "NotReadableError" ? "busy" : err?.name === "NotAllowedError" ? (state === "granted" ? "phone" : "site") : "busy";
  S.pbMicHelp = kind; S.pbChat = true; pbDock();
}
function pbMicHelpHtml() {
  const k = S.pbMicHelp; if (!k) return "";
  const [title, steps] = PB_MIC_STEPS[k] || PB_MIC_STEPS.busy;
  return `<div class="pb-mh-h"><b>${esc(title)}</b><button type="button" class="pb-link" data-act="pb-mic-help-x" aria-label="Close">Close</button></div>
    ${steps.length ? `<ol>${steps.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>` : ""}
    <div class="pb-mh-btns">${k !== "none" ? `<button type="button" class="pb-btn pri" data-act="pb-mic-retry">Try again</button>` : ""}<button type="button" class="pb-btn" data-act="pb-mic-keyboard">Keyboard mic</button></div>
    <p class="pb-hint">Or talk now: tap the box below, then the mic on your keyboard; it types what you say.</p>`;
}
function pbMicSay(text) {
  S.pb = { ...(S.pb || { plays: [], feed: [] }), messages: [...(S.pb?.messages || []), { role: "agent", text }] };
  S.pbChat = true; pbDock();
}
// Voice (sir, 29 Nov: the phone's own speech recognition beeped at every pause and misheard "add a new play"):
// the app records quietly while you talk, for as long as you like; tap send (or the mic) when done. The recording is
// written out by Gemini with the app's own words as hints, then sent to the agent.
async function pbListen() {
  if (S.pbRec) { pbStopRecording(true); return; }
  if (!PB_CAN_RECORD) { pbMicSay("This browser can't record. Use the mic on your keyboard instead."); $("pb-in").focus(); return; }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
  catch (err) { await pbMicBlocked(err); return; }
  const rec = new MediaRecorder(stream), chunks = [];
  rec.ondataavailable = (e) => { if (e.data?.size) chunks.push(e.data); };
  rec.onstop = () => {
    stream.getTracks().forEach((t) => t.stop());
    clearInterval(S.pbRecTick); pbMicUi(false);
    if (S.pbRecSend && chunks.length) pbTranscribe(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
  };
  S.pbRec = rec; S.pbRecSend = false; S.pbRecSince = Date.now(); S.pbChat = true; pbDock();
  window.speechSynthesis?.cancel();
  rec.start(1000);
  pbMicUi(true);
  S.pbRecTick = setInterval(() => {
    const secs = Math.round((Date.now() - S.pbRecSince) / 1000);
    // 90 seconds at most: a longer one, as a 16 kHz WAV, is over the 4.5 MB a Vercel request can carry and never arrives.
    if (secs >= 90) { pbStopRecording(true); return; }
    $("pb-in").placeholder = `Recording ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}… tap send when you're done`;
  }, 500);
}
function pbMicUi(on) {
  const mic = $("pb-mic"), input = $("pb-in"); if (!mic) return;
  mic.classList.toggle("on", on); mic.setAttribute("aria-pressed", String(on));
  input.placeholder = on ? "Recording… tap send when you're done" : "Tell the agent anything";
}
function pbStopRecording(send) {
  const rec = S.pbRec; if (!rec) return false;
  S.pbRec = null; S.pbRecSend = send;
  try { rec.stop(); } catch { pbMicUi(false); }
  return true;
}
// A 16 kHz mono WAV: small, and a format Gemini reads everywhere.
async function pbWav(blob) {
  const Ctx = window.AudioContext || window.webkitAudioContext, ctx = new Ctx();
  try {
    const buf = await ctx.decodeAudioData(await blob.arrayBuffer());
    const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(buf.duration * 16000)), 16000), src = off.createBufferSource();
    src.buffer = buf; src.connect(off.destination); src.start();
    const pcm = (await off.startRendering()).getChannelData(0), out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
    const str = (o, t) => [...t].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
    str(0, "RIFF"); out.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true);
    out.setUint16(22, 1, true); out.setUint32(24, 16000, true); out.setUint32(28, 32000, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true);
    str(36, "data"); out.setUint32(40, pcm.length * 2, true);
    pcm.forEach((v, i) => out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 0x7fff, true));
    return new Blob([out], { type: "audio/wav" });
  } finally { ctx.close?.(); }
}
async function pbTranscribe(blob) {
  const input = $("pb-in"), typed = input.value.trim();
  S.pbHearing = true; pbDock(); input.placeholder = "Writing out what you said…";
  let text = "";
  try {
    let audio = blob;
    try { audio = await pbWav(blob); } catch { /* send the recording as it is */ }
    const out = await api("/api/playbook/transcribe", { method: "POST", body: JSON.stringify({ audio: await pbB64(audio), type: audio.type.split(";")[0] }) });
    text = [typed, out.text || ""].filter(Boolean).join(" ").trim().replace(/[\s,.]*\b(send it|send now|send)[.!]?$/i, "").trim();
  } catch (error) { pbMicSay(error.message || "Couldn't write out the recording. Try again."); }
  finally { S.pbHearing = false; input.placeholder = "Tell the agent anything"; pbDock(); }
  if (!text) { if (!typed) pbMicSay("I didn't catch anything. Tap the mic and try again."); return; }
  input.value = ""; S.pbSpoken = true; pbSay(text);
}
// Screenshots and files in the chat (sir, 29 Nov; 10 at a time since 30 Nov, for ads of new launches): pictures are made
// smaller here (1280 px) so ten of them stay under the 4.5 MB one request can carry.
const PB_FILE_TYPES = ["image/png", "image/jpeg", "image/webp", "application/pdf", "text/plain", "text/csv"];
function pbFilesBar() {
  const files = S.pbFiles || [], bar = $("pb-files"); if (!bar) return;
  bar.hidden = !files.length;
  bar.innerHTML = files.map((f, i) => `<span class="pb-file">${f.type.startsWith("image/") ? `<img src="data:${f.type};base64,${f.data}" alt="">` : `<i>${esc(f.type === "application/pdf" ? "PDF" : "TXT")}</i>`}<small>${esc(f.name)}</small><button type="button" data-act="pb-file-x" data-i="${i}" aria-label="Remove ${esc(f.name)}">×</button></span>`).join("");
  pbDock();
}
const pbB64 = (blob) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(blob); });
async function pbShrink(file) {
  if (!file.type.startsWith("image/")) return { type: file.type, data: await pbB64(file) };
  const img = await createImageBitmap(file), k = Math.min(1, 1280 / Math.max(img.width, img.height));
  const c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return { type: "image/jpeg", data: await pbB64(await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.8))) };
}
async function pbAddFiles(list) {
  const out = [...(S.pbFiles || [])];
  for (const f of list) {
    if (out.length >= 10) { notice("Attach up to 10 files at a time."); break; }
    if (!PB_FILE_TYPES.includes(f.type)) { notice("Attach images, PDFs or text files."); continue; }
    if (f.size > 5e6 && !f.type.startsWith("image/")) { notice(`${f.name} is over 5 MB.`); continue; }
    try { out.push({ name: f.name, ...(await pbShrink(f)) }); } catch { notice(`${f.name} could not be read.`); }
  }
  S.pbFiles = out; S.pbChat = true; pbFilesBar();
}
async function pbSay(text) {
  text = String(text || "").trim();
  const files = S.pbFiles || [];
  if ((!text && !files.length) || S.pbBusy) return;
  S.pbChat = true; S.pbBusy = true; S.pbFiles = []; pbFilesBar();
  S.pb = { ...(S.pb || { plays: [], feed: [] }), messages: [...(S.pb?.messages || []), { role: "you", text: text + files.map((f) => `
[Attached: ${f.name}]`).join("") }] };
  pbDock();
  const spoken = S.pbSpoken; S.pbSpoken = false;
  try {
    S.pb = await api("/api/playbook/chat", { method: "POST", body: JSON.stringify({ text, files, where: agentWhere(), counts: appCounts() }) });
    const reply = [...(S.pb.messages || [])].reverse().find((m) => m.role === "agent");
    if (reply && (spoken || pbVoiceOn())) pbSpeak(reply.text);
    if (S.pb.open) { const o = S.pb.open; delete S.pb.open; agentOpen(o); }
  }
  catch (error) { S.pb.messages = [...S.pb.messages, { role: "agent", text: error.message }]; S.pbFiles = files; }
  finally { S.pbBusy = false; render(); pbFilesBar(); }
}
const OUT_CH = [["email", "Email"], ["linkedin", "LinkedIn"], ["phone", "Phone"]];
const phoneLeads = () => mergedLeads().filter((l) => !String(l.email || "").includes("@") && (l.contact_phone || l.phone) && emailDecision(l) === "approved" && (l.review_decision || "active") === "active");
function phoneList() {
  const list = phoneLeads();
  if (!list.length) return `<p class="pb-empty">No one to call. Approved leads that have only a phone number appear here.</p>`;
  return `<p class="pb-hint" style="margin:12px 0 10px">Approved leads with a phone number but no email. Call, or send a WhatsApp.</p>${list.map((l) => {
    const phone = String(l.contact_phone || l.phone), digits = phone.replace(/[^\d+]/g, ""), play = S.pb?.lead_plays?.[String(l.id)];
    const text = encodeURIComponent(`Hello ${(l.contact_name || "").split(" ")[0] || ""}, this is Voxel1. We help teams like ${l.company} with ${play ? "your" : "their"} BIM and construction delivery, starting with a free proof of concept. Would a short call this week suit you?`.replace("  ", " "));
    return `<div class="pb-rrow"><div class="pb-rhead"><span class="pb-rmain"><b>${esc(l.contact_name || l.company)}${l.contact_name ? ` · ${esc(l.company)}` : ""}</b><small class="pb-rval">${esc([l.contact_title, l.country, phone].filter(Boolean).join(" · "))}</small>${play ? `<small class="pb-ruse">Play ${esc(play)}</small>` : ""}</span></div>
      <div class="pb-rbody"><div class="pb-btns"><a class="pb-btn" style="display:grid;place-items:center;text-decoration:none" href="tel:${esc(digits)}">Call</a><a class="pb-btn pri" style="display:grid;place-items:center;text-decoration:none" href="https://wa.me/${esc(digits.replace(/^\+/, ""))}?text=${text}" target="_blank" rel="noopener noreferrer">WhatsApp</a></div></div></div>`;
  }).join("")}`;
}
function outRow(i) {
  const open = S.outOpen === i.id, l = i.lead_id ? lead(i.lead_id) : null, name = l?.contact_name || l?.company || "No lead linked";
  const when = i.state === "done" ? (i.updated_at ? new Date(i.updated_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) : "Sent") : emShortWhen(i).join(", ");
  return `<div class="pb-blk em-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="out-open" data-id="${i.id}" aria-expanded="${open}"><span class="pb-ic">${PB_ICON.mail}</span><span class="pb-rm"><b>${esc(i.title)}</b><small>To ${esc(name)}${l?.contact_name && l?.company ? `, ${esc(l.company)}` : ""} · ${esc(when)}</small>${emTags(i)}</span><span class="pb-chev">›</span></button>
    ${open ? `<div class="pb-body">${emDetail(i)}${i.state === "approved" ? itemButtons(i) : ""}</div>` : ""}</div>`;
}
const subTabs = (list, def) => { const t = list.some(([id]) => id === S.subTab) ? S.subTab : def; return [t, `<nav class="own-seg" aria-label="Show">${list.map(([id, label, n]) => `<button type="button" data-act="sub-tab" data-tab="${id}" aria-pressed="${t === id}">${label}${n ? `<span>${n}</span>` : ""}</button>`).join("")}</nav>`]; };
const subPage = (view, tabsHtml, body) => `<div class="rf em pb-page">${tabsHtml ? `<header class="rf-top">${tabsHtml}</header>` : ""}<div class="pb">${body}</div></div>`;
// A status card on a master page: what needs you, then one line of status; tapping opens the sub-page.
const statCard = (view, sub, label, need, needLabel, line, attrs = "") => `<button type="button" class="pb-card" data-view="${view}" data-sub="${sub}" ${attrs}><span class="pb-card-h">${esc(label)}<span class="pb-chev">›</span></span><b class="${need ? "" : "zero"}">${need}</b><small>${esc(needLabel)}</small><span class="pb-card-l">${esc(line)}</span></button>`;
const masterPage = (cards, approveTitle, approveHtml, extra = "", top = "") => `<div class="pb pb-master">${top}<div class="pb-cards">${cards}</div>${approveTitle ? `<div class="pb-sh"><h2>${approveTitle}</h2></div>${approveHtml}` : ""}${extra}</div>`;
const weekAgo = () => new Date(Date.now() - 7 * 864e5).toISOString();
const touchOf = (id, ch) => S.pb?.touches?.[String(id)]?.[ch];
function waMessage(l) {
  const first = (l.contact_name || "").split(" ")[0];
  return `Hello${first ? " " + first : ""}, this is Voxel1. We help teams like ${l.company} with BIM and construction delivery, and we can start with a free proof of concept on one part of a live project. Would a short call this week suit you?`;
}
function outreachData() {
  const all = SERVICES.flatMap((x) => items(x.id, "outreach")).filter((i) => i.channel === "Email" && !pbClientOf(i.id));
  const waiting = all.filter((i) => i.state === "pending" && (i.body || "").trim()).sort(byDue).map((i) => ({ key: `e${i.id}`, i }));
  const going = all.filter((i) => i.state === "approved").sort(byDue), sent = all.filter((i) => i.state === "done").sort(byDue).reverse();
  const li = S.pb?.linkedin?.items || [], phones = phoneLeads();
  const waTodo = phones.filter((l) => !touchOf(l.id, "whatsapp")), callTodo = phones.filter((l) => !touchOf(l.id, "call"));
  return { all, waiting, going, sent, li, phones, waTodo, callTodo };
}
const outreachCards = ({ waiting, going, sent, li, phones, waTodo, callTodo }) => statCard("emails", "email", "Email", waiting.length, "to approve", `${going.length} going out · ${sent.filter((i) => (i.updated_at || "") > weekAgo()).length} sent this week`)
      + statCard("emails", "linkedin", "LinkedIn", li.filter((x) => x.stage === "to_connect").length, "to connect", `${li.filter((x) => x.stage === "request_sent").length} requested · ${li.filter((x) => ["connected", "talking"].includes(x.stage)).length} connected`)
      + statCard("emails", "whatsapp", "WhatsApp", waTodo.length, "to message", `${phones.length - waTodo.length} messaged`)
      + statCard("emails", "calls", "Calls", callTodo.length, "to call", `${phones.filter((l) => touchOf(l.id, "call")?.state === "spoke").length} spoken to`);
// What the results say (sir, 29 Nov: a dashboard should help us learn and change strategy, not just give numbers).
const LN_VERDICT = { working: ["Working", "ok"], below: ["Below target", "warn"], not_working: ["Not working", "bad"], early: ["Too early", ""] };
const lnPill = (r) => { const [t, c] = LN_VERDICT[r.verdict] || LN_VERDICT.early; return `<span class="ln-pill ${c}">${t}</span>`; };
function lnSugg(x, names) {
  const btns = x.status === "open" ? `<div class="ln-btns"><button type="button" class="ln-btn pri" data-act="ln-sugg" data-id="${x.id}" data-op="apply" data-busy="…">${x.action === "note" ? "Done" : x.action === "pause" ? "Pause the play" : "Change the play"}</button><button type="button" class="ln-btn" data-act="ln-sugg" data-id="${x.id}" data-op="ignore" data-busy="…">Ignore</button></div>`
    : x.status === "undone" ? `<p class="ln-since">${esc(x.outcome || "Undone")}</p>`
    : `<p class="ln-since">${x.action === "note" ? "Done" : x.by_ === "agent" ? "Changed by the agent" : "Applied"} ${esc(pxDm(x.decided_at))} · before: ${x.before ?? "–"}% reply${x.after_sent ? ` · since: ${x.after}% from ${x.after_sent} ${x.after_sent === 1 ? "email" : "emails"}` : " · no emails sent since yet"}${x.outcome ? ` · ${esc(x.outcome)}` : ""}</p>`
      // Every change the agent makes can be undone (sir, 5 Dec); it undoes one itself when replies fall.
      + (["drop_role", "drop_country"].includes(x.action) ? `<div class="ln-btns"><button type="button" class="ln-btn" data-act="ln-sugg" data-id="${x.id}" data-op="undo" data-busy="…">Undo</button></div>` : "");
  return `<div class="ln-sugg${x.status === "open" ? "" : " done"}"><span class="ln-code">${esc(x.play)}</span><div><p>${esc(x.text)}</p>${btns}</div></div>`;
}
// Subject line tests (sir, 1 Dec): what the agent is testing on this play, why, how each line is doing, and every decision.
function pxSubjectTests(p) {
  const t = S.pb?.subject_tests?.[p.code], on = (S.pb?.rules || []).find((r) => r.key === "subject_tests")?.on;
  const head = `<div class="px-phase" style="margin:0">Subject line tests</div>`;
  if (!on) return `<div class="px-card" id="px-sec-subj">${head}<p class="px-hint">Switched off in Rules › Emails.</p></div>`;
  if (!t || !t.variants.length) return `<div class="px-card" id="px-sec-subj">${head}<p class="px-hint">${p.status === "live" ? "The agent writes the first lines to test within a few minutes." : "Starts when the play is running."} Up to 3 subject lines take turns on new first emails; a line is dropped only after ${t?.min_sends || 30} sends each, when it has under a 5% chance of being the best.</p></div>`;
  const ST = { active: ["Testing", "run"], leader: ["Leading", "ok"], dropped: ["Dropped", ""] };
  const order = { leader: 0, active: 1, dropped: 2 };
  const rows = [...t.variants].sort((a, b) => order[a.status] - order[b.status] || b.id - a.id).map((v) => {
    const [label, cls] = ST[v.status] || [v.status, ""];
    const nums = v.sent ? `${v.sent} sent · ${v.replies} ${v.replies === 1 ? "reply" : "replies"} (${v.rate}%)` : `${v.assigned || 0} in drafts · none sent yet`;
    return `<div class="sl-row${v.status === "dropped" ? " off" : ""}"><div class="sl-top"><b>${esc(v.template).replace(/\{(company|first_name)\}/g, (m, k) => `<span class="sl-ph">${k === "company" ? "Company" : "First name"}</span>`)}</b><span class="px-pill ${cls}">${label}</span></div>
      <small class="sl-angle">${esc(v.angle)}</small><p class="sl-why">${esc(v.hypothesis)}</p>
      <div class="sl-nums"><span>${esc(nums)}</span>${v.chance_best != null && v.sent && v.status !== "dropped" ? `<span>${v.chance_best}% chance best</span>` : ""}</div>
      ${v.status === "dropped" && v.note ? `<small class="sl-note">${esc(v.note)}</small>` : ""}</div>`;
  }).join("");
  const log = t.log.length ? `<p class="ln-h sl-h">Decisions</p><ul class="sl-log">${t.log.map((x) => `<li><small>${esc(pxDm(x.at))}</small> ${esc(x.text)}</li>`).join("")}</ul>` : "";
  return `<div class="px-card" id="px-sec-subj">${head}<p class="px-hint">Lines take turns on new first emails; only the subject differs. Judged on replies, after ${t.min_sends} sends each.</p>${rows}${log}</div>`;
}
function pxResults(p, st) {
  const L = S.pb?.learn || {}, r = L.plays?.[p.code], s = st.sources || {};
  const card = (id, title, body) => `<div class="px-card" id="px-sec-${id}"><div class="px-phase" style="margin:0">${title}</div><div class="ln">${body}</div></div>`;
  const fig = (n, label) => `<span><b>${n}</b>${label}</span>`;
  const sources = card("src", "Lead sources", `${pxChart(st)}<p class="px-hint">${esc(s.post ? `Posts brought ${s.post} ${s.post === 1 ? "lead" : "leads"} at no search cost.` : "People who engage with this play's posts show here as they become leads.")}</p>`);
  if (!r) return pxSubjectTests(p) + card("sum", "Performance summary", `<div class="px-fun">${fig(st.leads, "Leads found")}${fig(st.sent, "Emails sent")}${fig("–", "Reply rate")}${fig(st.meetings, "Meetings")}</div>
    <p class="px-hint">No results yet. Once emails go out, this shows where the play converts and where it drops off.</p>`) + sources;
  const top = Math.max(1, r.n.found), mine = (L.suggestions || []).filter((x) => x.play === p.code);
  const funnel = r.funnel.map((x) => `<div class="ln-f"><span class="ln-fl">${esc(x.label)}</span><span class="ln-fb"><i style="width:${Math.max(2, Math.round(100 * x.n / top))}%"></i></span><b>${x.n}</b><small>${x.rate == null ? "" : x.rate + "%"}</small></div>`).join("");
  const seg = (title, rows) => rows.length ? `<p class="ln-h">${title}</p><div class="ln-t">${rows.map((g) => `<div class="ln-tr${g.enough ? "" : " few"}"><span>${esc(g.name)}</span><span>${g.replied} of ${g.emailed}</span><b>${g.enough ? g.rate + "%" : "too few"}</b></div>`).join("")}</div>` : "";
  const segments = seg("Job title", r.by_role) + seg("Country", r.by_country) + seg("Sender", r.by_sender);
  const nav = [["sum", "Summary"], ["fun", "Funnel"], ["subj", "Subjects"], ...(segments ? [["seg", "Segments"]] : []), ...(mine.length ? [["chg", "Changes"]] : []), ["src", "Sources"]];
  return `<nav class="px-jump" aria-label="Sections">${nav.map(([id, label]) => `<button type="button" data-act="px-jump" data-to="px-sec-${id}">${label}</button>`).join("")}</nav>`
    + card("sum", "Performance summary", `<div class="ln-v">${lnPill(r)}<p>${esc(r.verdict_text)}</p></div>
      <div class="px-fun">${fig(r.n.found, "Leads found")}${fig(r.n.emailed, "Emails sent")}${fig(r.n.emailed ? `${r.reply_rate}%` : "–", "Reply rate")}${fig(r.n.meeting, "Meetings")}</div>
      ${r.leak ? `<div class="ln-leak"><b>Drop-off point</b><p>${esc(r.leak)}</p></div>` : ""}`)
    + card("fun", "Conversion funnel <small>· % of the previous stage</small>", `<div class="ln-fun">${funnel}</div>`)
    + pxSubjectTests(p)
    + (segments ? card("seg", "Reply rate by segment", segments + `<p class="ln-note">A play is judged after ${L.min_emails || 30} emails; a job title or country after 5. A cold-email reply rate of ${L.good_reply || 5}% or more is good.</p>`) : "")
    + (mine.length ? card("chg", "Recommended changes", mine.map((x) => lnSugg(x)).join("")) : "")
    + sources;
}
// ---------- Overview graphs (sir, 30 Nov): one graph per section, all the same kind: bars ----------
// Horizontal bars with the number at the end.
function ovBars(title, rows, note = "") {
  const max = Math.max(1, ...rows.map((r) => r.v));
  return `<div class="px-card">${title ? `<div class="ov-ch"><b>${esc(title)}</b></div>` : ""}${rows.map((r) => `<div class="px-bar" title="${esc(`${r.label}: ${fmtN(r.v)}${r.unit ? " " + r.unit : ""}`)}"><span class="px-bl"><b>${esc(r.label)}</b>${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</span>
    <span class="px-bt"><i style="width:${r.v ? Math.max(3, Math.round(100 * r.v / max)) : 0}%"></i></span><span class="px-bv">${fmtN(r.v)}</span></div>`).join("")}${note ? `<p class="px-hint">${esc(note)}</p>` : ""}</div>`;
}
// Each section's graph has one bar per card on that section's page, with the card's number (sir, 30 Nov).
function ovFromCards(title, cardsHtml) {
  const box = document.createElement("div"); box.innerHTML = cardsHtml;
  return ovBars(title, [...box.querySelectorAll(".pb-card")].map((c) => ({ label: c.querySelector(".pb-card-h")?.firstChild?.textContent.trim() || "", v: Number((c.querySelector("b")?.textContent || "0").replace(/[^\d.]/g, "")) || 0, unit: c.querySelector("small")?.textContent || "",
    // What the number counts, and the card's second line (sir, 1 Dec: "Leads 0" read as no leads; it was 0 to review).
    sub: [c.querySelector("small")?.textContent || "", c.querySelector(".pb-card-l")?.textContent || ""].filter(Boolean).join(" · ") })));
}
// Apollo and Brave requests this month against each plan (sir, 2 Dec).
function ovUsage() {
  const b = S.usage;
  if (!b?.limits) return "";
  const rows = [["apollo", "Apollo"], ["brave", "Brave"]].filter(([k]) => b.limits[k]).map(([k, label]) => {
    const used = (b.used[k] || 0) + (b.held?.[k] || 0), lim = b.limits[k];
    return `<div class="px-bar"><span class="px-bl"><b>${label}</b><small>of ${fmtN(lim)} this month</small></span>
      <span class="px-bt"><i style="width:${used ? Math.max(3, Math.min(100, Math.round(100 * used / lim))) : 0}%"></i></span><span class="px-bv">${fmtN(used)}</span></div>`;
  });
  return rows.length ? `<div class="pb-sh"><h2>Search usage</h2></div><div class="pbx ov-dash"><div class="px-card">${rows.join("")}</div></div>` : "";
}
// Overview (sir, 30 Nov): one card per section in the standard layout, then each section's own cards below it.
function overviewPage() {
  const o = outreachData(), posts = S.growth.own_posts || [], drafts = posts.filter((p) => p.state === "draft").length;
  const review = leadsIn("active").length;
  const clients = S.pb?.clients || [], needs = clients.filter((c) => !c.channel || c.overdue_days).length;
  const qs = S.pb?.questions || [], checked = qs.filter((q) => q.checks?.Gemini), named = checked.filter((q) => q.checks.Gemini.named).length;
  const live = (S.pb?.plays || []).filter((p) => p.status === "live").length;
  const cards = statCard("playbook", "", "Playbook", review, "leads to review", `${live} ${live === 1 ? "play" : "plays"} running`)
    + statCard("emails", "", "Outreach", o.waiting.length, "to approve", `${o.sent.filter((i) => (i.updated_at || "") > weekAgo()).length} emails sent this week`)
    + statCard("content", "", "Content", drafts, "posts to approve", `${posts.filter((p) => p.state === "approved").length} scheduled`)
    + statCard("clients", "", "Existing clients", needs, needs ? "need attention" : "all up to date", `${clients.length} ${clients.length === 1 ? "client" : "clients"}`)
    + statCard("visibility", "", "AEO", named, checked.length ? `of ${checked.length} name Voxel1` : "not checked yet", `${qs.length} questions tracked`)
    + (() => { const up = evUniq((S.pb?.events || []).filter(evOpen).sort(evSort)), next = up[0];
      return statCard("events", "", "Events", up.length, "coming up", next ? `Next: ${next.name}${evWhen(next) ? ` · ${evWhen(next)}` : ""}` : "None planned"); })();
  // Below the cards, each section's dashboard as graphs (sir, 30 Nov: "dashboard for each, not cards, like graphs").
  const part = (view, charts) => `<div class="pb-sh"><h2>${esc(SECTIONS.find(([id]) => id === view)[1])}</h2></div><div class="pbx ov-dash">${charts}</div>`;
  const blk = S.pb?.blockers || [];
  const needsYou = blk.length ? `<div class="em-day needs-you"><p class="em-day-n"><b>Needs you · ${blk.length}</b></p>${blk.map((b) => `<p class="ny-line">${esc(b)}</p>`).join("")}</div>` : "";
  return `<div class="pb pb-master ov">${needsYou}${evRemind()}<div class="pb-cards">${cards}</div>${ovUsage()}
    ${part("playbook", ovFromCards("", playbookCards()))}${part("emails", ovFromCards("", outreachCards(o)))}${part("content", ovFromCards("", postsCards() + perfCard(false)))}${part("clients", ovFromCards("", clientsCards()))}${part("visibility", ovFromCards("", visibilityCards(true)))}${part("events", ovFromCards("", eventsCards()))}</div>`;
}
function emailsPage() {
  const sub = subOf();
  const { all, waiting, going, sent, li, phones, waTodo, callTodo } = outreachData();
  if (!sub) {
    const cards = outreachCards({ waiting, going, sent, li, phones, waTodo, callTodo });
    return masterPage(cards, `Waiting for your approval${waiting.length ? ` · ${waiting.length}` : ""}`,
      waiting.length ? waiting.map((w, k) => pbWaitRow(w, (waiting[k + 1] || waiting[k - 1] || {}).key)).join("") : `<p class="pb-empty">Nothing to approve. LinkedIn notes, WhatsApp messages and calls are one tap each on their pages.</p>`);
  }
  if (sub === "email") {
    const replies = (S.pb?.replies || []).filter((r) => !r.bounce);
    const [t, tabs] = subTabs([["review", "To approve", waiting.length], ["going", "Going out", going.length], ["sent", "Sent"], ["replies", "Replies", replies.length]], "review");
    if (t === "replies") {
      const KIND = { positive: ["Positive", " on"], not_now: ["Not now", ""], not_interested: ["Not interested", ""], wrong_person: ["Wrong person", ""], out_of_office: ["Out of office", ""], unsubscribe: ["Not to be contacted", ""], other: ["Reply", ""] };
      return subPage("emails", tabs, replies.length ? replies.map((r) => { const l = r.lead_id ? lead(r.lead_id) : null, k = KIND[r.kind] || KIND.other;
        return `<div class="pb-blk"><button type="button" class="pb-it" ${l ? `data-act="px-lead" data-id="${l.id}" data-svc="${esc(l.service)}"` : ""}><span class="pb-ic">${PB_ICON.mail}</span><span class="pb-rm"><b>${esc(l ? `${l.contact_name || l.company}${l.contact_name ? ", " + l.company : ""}` : r.sender)}</b><small>"${esc((r.preview || r.subject || "").slice(0, 140))}"</small><small>${esc(new Date(r.received_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" }))} · to ${esc((S.pb?.sellers || []).find((x) => x.id === r.seller_id)?.name || "the team")}</small></span><span class="pb-pill${k[1]}">${k[0]}</span></button></div>`; }).join("")
        : `<p class="pb-empty">No replies yet. Replies arrive in each seller's Outlook; the app reads them, sorts them and shows them here and on the lead.</p>`);
    }
    const d = S.emailDay, dayLine = d && d.planned ? `<div class="em-day"><p class="em-day-n"><b>Today</b> ${d.sent} of ${d.planned} sent${d.to_go ? ` · ${d.to_go} to go` : ""}${d.why ? ` · <span class="em-day-short">${esc(d.why)}</span>` : ""}</p></div>` : "";
    const body = t === "review" ? (waiting.length ? waiting.map((w, k) => pbWaitRow(w, (waiting[k + 1] || waiting[k - 1] || {}).key)).join("") : `<p class="pb-empty">No emails to approve.</p>`)
      : t === "going" ? (going.length ? going.map(outRow).join("") : `<p class="pb-empty">Nothing waiting to go out.</p>`)
      : (sent.length ? sent.slice(0, 80).map(outRow).join("") : `<p class="pb-empty">Nothing sent yet.</p>`);
    return subPage("emails", tabs, (t === "review" || t === "going" ? dayLine : "") + body);
  }
  if (sub === "linkedin") {
    // From your own LinkedIn: a connection request, then liking their posts. No notes or messages (sir, 30 Nov).
    const stages = [["to_connect", "To connect"], ["request_sent", "Requested"], ["talking", "Connected"]];
    const inStage = (st) => li.filter((x) => st === "talking" ? ["connected", "talking"].includes(x.stage) : x.stage === st);
    const [t, tabs] = subTabs(stages.map(([id, label]) => [id, label, inStage(id).length]), "to_connect");
    return subPage("emails", tabs, pbLinkedinList(inStage(t), t));
  }
  if (sub === "whatsapp") {
    const [t, tabs] = subTabs([["todo", "To message", waTodo.length], ["done", "Messaged"]], "todo");
    const list = t === "todo" ? waTodo : phones.filter((l) => touchOf(l.id, "whatsapp"));
    return subPage("emails", tabs, (list.length ? list.map((l) => phoneCard(l, "whatsapp")).join("") : `<p class="pb-empty">${t === "todo" ? "No one to message. Approved leads with only a phone number appear here." : "Nobody messaged yet."}</p>`));
  }
  const [t, tabs] = subTabs([["todo", "To call", callTodo.length], ["done", "Called"]], "todo");
  const list = t === "todo" ? callTodo : phones.filter((l) => touchOf(l.id, "call"));
  return subPage("emails", tabs, (list.length ? list.map((l) => phoneCard(l, "call")).join("") : `<p class="pb-empty">${t === "todo" ? "No one to call. Approved leads with only a phone number appear here." : "No calls recorded yet."}</p>`));
}
function phoneCard(l, ch) {
  const phone = String(l.contact_phone || l.phone), digits = phone.replace(/[^\d+]/g, ""), done = touchOf(l.id, ch), play = S.pb?.lead_plays?.[String(l.id)];
  const key = `${ch}${l.id}`, open = S.phOpen === key;
  const state = done ? ({ sent: "Messaged", spoke: "Spoke", no_answer: "No answer" }[done.state] || done.state) : "";
  let body = "";
  if (open && ch === "whatsapp") body = done ? `<div class="pb-actrow"><button type="button" class="pb-link" data-act="touch" data-id="${l.id}" data-ch="whatsapp" data-state="" data-busy="…">Move back</button><span></span></div>`
    : `<p class="pb-linote">${esc(waMessage(l))}</p><div class="pb-actrow"><span></span><button type="button" class="pb-btn pri pb-act" data-act="wa-open" data-id="${l.id}" data-busy="…">Send on WhatsApp</button></div><p class="pb-hint">Opens WhatsApp with this message.</p>`;
  if (open && ch === "call") body = `<div class="pb-actrow"><button type="button" class="pb-link" data-act="touch" data-id="${l.id}" data-ch="call" data-state="no_answer" data-busy="…">No answer</button><a class="pb-btn pri pb-act" href="tel:${esc(digits)}">Call ${esc(phone)}</a></div>
    <div class="pb-actrow" style="margin-top:6px"><span></span><button type="button" class="pb-link" data-act="touch" data-id="${l.id}" data-ch="call" data-state="spoke" data-busy="…">Mark as spoken to</button></div>`;
  return `<div class="pb-blk${open ? " open" : ""}"><button type="button" class="pb-it" data-act="ph-row" data-key="${key}" aria-expanded="${open}"><span class="pb-ic">${pbSvg(ch === "call" ? "lead" : "said")}</span><span class="pb-rm"><b>${esc(l.contact_name || l.company)}${l.contact_name ? ` · ${esc(l.company)}` : ""}</b><small>${esc([l.contact_title, l.country].filter(Boolean).join(" · "))}</small></span>${state ? `<span class="pb-pill${done.state === "no_answer" ? "" : " on"}">${esc(state)}</span>` : play ? `<span class="pb-pill">${esc(play)}</span>` : `<span class="pb-chev">›</span>`}</button>${body ? `<div class="pb-body">${body}</div>` : ""}</div>`;
}
// Content → Performance (sir, 28 Nov): how posts did, by platform, format, offering, play, day and time; the best and
// weakest posts. Numbers are what each platform reported for published posts (refreshed by the worker).
const PERF_PLATS = [["all", "All"], ["linkedin", "LinkedIn"], ["instagram", "Instagram"], ["facebook", "Facebook"], ["x", "X"]];
const PERF_DAYS = [[7, "7 days"], [30, "30 days"], [90, "90 days"], [0, "All time"]];
const pct = (v) => v == null ? "–" : `${(v * 100).toFixed(v >= 0.1 ? 0 : 1)}%`;
// The post's picture for a small preview: the first image it has, or nothing.
const ownPic = (p) => { const slot = ["square", "portrait", "slide1", "landscape", "story"].find((x) => p?.images?.[x]); return slot ? ownImg(p, slot) : ""; };
function perfRows() {
  const days = S.perfDays ?? 30, since = days ? new Date(Date.now() - days * 864e5).toISOString() : "";
  const out = [];
  for (const p of S.growth.own_posts || []) {
    if (p.state !== "done") continue;
    for (const plat of Object.keys(PUB_NAME)) {
      const st = p.stats?.[plat], r = p.results?.[plat];
      if (!r || r.state !== "sent") continue;
      const at = r.at || p.scheduled_at || p.updated_at || "";
      if (since && at < since) continue;
      const views = st ? (int(st.views) ? st.views : int(st.reached) ? st.reached : 0) : 0;
      const acts = st ? OWN_ACTS.reduce((t, [k]) => t + (int(st[k]) ? st[k] : 0), 0) : 0;
      const slides = Object.keys(p.images || {}).filter((k) => /^slide\d+$/.test(k)).length;
      const local = at ? new Date(at) : null;
      out.push({ p, plat, at, views, acts, read: !!st, rate: views ? acts / views : null, st: st || {},
        format: p.plan?.[plat]?.image === "carousel" || slides > 1 ? "Carousel" : "Single image",
        offering: svc(p.service)?.name || "Other", play: S.pb?.post_plays?.[p.id] || "",
        day: local ? local.toLocaleDateString("en-GB", { weekday: "long" }) : "", slot: local ? (local.getHours() < 12 ? "Morning" : local.getHours() < 17 ? "Afternoon" : "Evening") : "" });
    }
  }
  return out;
}
function perfSum(rows) {
  const read = rows.filter((r) => r.read), views = read.reduce((a, r) => a + r.views, 0), acts = read.reduce((a, r) => a + r.acts, 0);
  return { posts: new Set(rows.map((r) => r.p.id)).size, views, acts, rate: views ? acts / views : null, read: read.length, n: rows.length };
}
function perfGroup(rows, key, label, open) {
  const groups = {};
  rows.filter((r) => r.read && r[key]).forEach((r) => (groups[r[key]] ||= []).push(r));
  const list = Object.entries(groups).map(([k, rs]) => ({ k, ...perfSum(rs) })).sort((a, b) => (b.rate || 0) - (a.rate || 0));
  if (list.length < 2) return "";
  const max = Math.max(...list.map((g) => g.rate || 0)) || 1, best = list[0], next = list[1];
  const few = best.posts < 3 || next.posts < 2;
  const headline = few ? `Too few posts to tell yet. Keep posting; this fills in.`
    : next.rate ? `${best.k} gets ${(best.rate / next.rate).toFixed(1)}× the engagement of ${next.k}.` : `${best.k} does best.`;
  return `<div class="px-card"><div class="px-phase" style="margin:0">${esc(label)}</div><p class="px-perf-h${few ? " few" : ""}">${esc(headline)}</p>
    ${list.slice(0, open || 6).map((g) => `<div class="px-bar"><span class="px-bl"><b>${esc(key === "play" ? `${g.k} · ${(S.pb?.plays || []).find((x) => x.code === g.k)?.name || ""}` : g.k)}</b><small>${g.posts} ${g.posts === 1 ? "post" : "posts"} · ${fmtN(g.views)} views</small></span>
      <span class="px-bt"><i style="width:${Math.max(3, Math.round(100 * (g.rate || 0) / max))}%"${g === best && !few ? ' class="top"' : ""}></i></span><span class="px-bv">${pct(g.rate)}</span></div>`).join("")}</div>`;
}
function perfPostRow(r) {
  const pic = ownPic(r.p);
  return `<button type="button" class="px-row" data-act="perf-post" data-id="${esc(r.p.id)}">${pic ? `<img class="px-thumb" src="${pic}" alt="" loading="lazy">` : ""}<span class="px-m"><b>${esc(r.p.title)}</b><small>${esc(PUB_NAME[r.plat])} · ${esc(r.format)} · ${esc(pxDm(r.at))}${r.play ? ` · ${esc(r.play)}` : ""}</small>
    <span class="px-mini"><span><b>${fmtN(r.views)}</b> views</span><span><b>${fmtN(r.acts)}</b> reactions</span>${r.st.comments ? `<span><b>${r.st.comments}</b> ${r.st.comments === 1 ? "comment" : "comments"}</span>` : ""}${r.st.saves ? `<span><b>${r.st.saves}</b> ${r.st.saves === 1 ? "save" : "saves"}</span>` : ""}${r.st.clicks ? `<span><b>${r.st.clicks}</b> ${r.st.clicks === 1 ? "click" : "clicks"}</span>` : ""}</span></span>
    <span class="px-pill${r.rate >= 0.05 ? " ok" : r.rate < 0.02 ? " warn" : ""}">${pct(r.rate)}</span></button>`;
}
// The performance dashboard: Content › Performance, with a back link to Content.
const contentShell = (body) => subPage("content", "", body);
function performancePage() {
  const plat = PERF_PLATS.some(([id]) => id === S.perfPlat) ? S.perfPlat : "all", days = S.perfDays ?? 30, sort = S.perfSort || "rate";
  const all = perfRows(), rows = plat === "all" ? all : all.filter((r) => r.plat === plat), sum = perfSum(rows);
  const count = (id) => new Set((id === "all" ? all : all.filter((r) => r.plat === id)).map((r) => r.p.id)).size;
  const seg = `<nav class="px-seg" aria-label="Platform">${PERF_PLATS.map(([id, label]) => `<button type="button" data-act="perf-plat" data-v="${id}" class="${plat === id ? "on" : ""}" aria-pressed="${plat === id}">${label}${count(id) ? `<i>${count(id)}</i>` : ""}</button>`).join("")}</nav>`;
  // One menu row only (sir, 3 Dec: "no double menus"): the period is one chip that opens a short list.
  const tick = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
  const plabel = (v) => v ? `Last ${(PERF_DAYS.find(([x]) => x === v) || [, ""])[1]}` : "All time";
  const period = `<div class="px-per"><div class="ev-stat-w"><button type="button" class="ev-stat" data-act="perf-days-menu" aria-expanded="${Boolean(S.perfMenu)}">${esc(plabel(days))}<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
    ${S.perfMenu ? `<div class="ev-menu" role="menu">${PERF_DAYS.map(([v]) => `<button type="button" role="menuitemradio" aria-checked="${days === v}" data-act="perf-days" data-v="${v}">${esc(plabel(v))}${days === v ? tick : ""}</button>`).join("")}</div>` : ""}</div></div>`;
  if (!rows.length) return contentShell(`<div class="pbx px-scr">${seg}${period}<p class="px-hint" style="padding:24px 0">No ${plat === "all" ? "" : PUB_NAME[plat] + " "}posts published in this period.${plat === "linkedin" ? " Posts go to LinkedIn once it is switched on for a post." : ""}</p></div>`);
  const read = rows.filter((r) => r.read);
  const ranked = [...read].sort((a, b) => sort === "views" ? b.views - a.views : sort === "acts" ? b.acts - a.acts : (b.rate || 0) - (a.rate || 0));
  const weak = read.filter((r) => r.views >= 100).sort((a, b) => (a.rate || 0) - (b.rate || 0)).slice(0, 3).filter((r) => !ranked.slice(0, 5).includes(r));
  const byPlat = plat === "all" ? (() => {
    const list = Object.keys(PUB_NAME).map((id) => ({ id, ...perfSum(rows.filter((r) => r.plat === id)) })).filter((g) => g.n);
    const max = Math.max(...list.map((g) => g.views)) || 1;
    return `<div class="px-card"><div class="px-phase" style="margin:0">By platform</div>${list.map((g) => `<button type="button" class="px-bar" data-act="perf-plat" data-v="${g.id}"><span class="px-bl"><b>${PUB_NAME[g.id]}</b><small>${g.posts} ${g.posts === 1 ? "post" : "posts"} · ${pct(g.rate)} engagement</small></span>
      <span class="px-bt"><i style="width:${Math.max(3, Math.round(100 * g.views / max))}%"></i></span><span class="px-bv">${fmtN(g.views)}</span></button>`).join("")}<p class="px-hint">Bars show views; tap a platform to see only its posts.</p></div>`;
  })() : "";
  const stamps = read.map((r) => r.st.at).filter(Boolean).sort(), unread = rows.length - read.length;
  return contentShell(`<div class="pbx px-scr">${seg}${period}
    <div class="px-card"><div class="px-fun"><span><b>${sum.posts}</b>Posts</span><span><b>${fmtN(sum.views)}</b>Views</span><span><b>${fmtN(sum.acts)}</b>Reactions</span><span><b>${pct(sum.rate)}</b>Engagement</span></div>
      <p class="px-hint">Engagement = likes, comments, shares, saves and clicks ÷ views.${stamps.length ? ` Numbers read ${esc(pxDay(stamps[stamps.length - 1]).toLowerCase() === "today" ? "today" : "on " + pxDm(stamps[stamps.length - 1]))}.` : ""}${unread ? ` ${unread} ${unread === 1 ? "post has" : "posts have"} no numbers yet.` : ""}</p></div>
    ${byPlat}
    <div class="px-phase">What works</div>
    <div class="px-grid">${perfGroup(rows, "format", "Format")}${perfGroup(rows, "offering", "Offering")}${perfGroup(rows, "play", "Play", 5)}${perfGroup(rows, "day", "Day posted")}${perfGroup(rows, "slot", "Time posted")}</div>
    <div class="px-phase">Top posts <span class="px-sorts">${[["rate", "Engagement"], ["views", "Views"], ["acts", "Reactions"]].map(([v, l]) => `<button type="button" class="px-em${sort === v ? " on" : ""}" data-act="perf-sort" data-v="${v}" aria-pressed="${sort === v}">${l}</button>`).join("")}</span></div>
    <div>${ranked.slice(0, 5).map(perfPostRow).join("") || `<p class="px-hint">No numbers read yet for these posts.</p>`}</div>
    ${weak.length ? `<div class="px-phase">Needs a look</div><p class="px-hint">Seen by people, but few reacted. Try another hook, format or time.</p><div>${weak.map(perfPostRow).join("")}</div>` : ""}
  </div>`);
}
// The Content page's Performance card: last 30 days at a glance; opens the dashboard.
function perfCard(wide = true) {
  const keep = S.perfDays; S.perfDays = 30;
  const rows = perfRows(); S.perfDays = keep;
  const sum = perfSum(rows), plats = Object.keys(PUB_NAME).map((id) => ({ id, ...perfSum(rows.filter((r) => r.plat === id)) })).filter((g) => g.read).sort((a, b) => (b.rate || 0) - (a.rate || 0));
  const line = sum.posts ? `${fmtN(sum.views)} views · ${pct(sum.rate)} engagement${wide && plats.length > 1 ? ` · best on ${PUB_NAME[plats[0].id]}` : ""}` : "No posts published in the last 30 days";
  return `<button type="button" class="pb-card${wide ? " pb-card-wide" : ""}" data-view="content" data-sub="performance"><span class="pb-card-h">Performance<span class="pb-chev">›</span></span><b class="${sum.posts ? "" : "zero"}">${sum.posts}</b><small>posts in 30 days</small><span class="pb-card-l">${esc(line)}</span></button>`;
}
function contentPage() {
  // Social posts and Ads: the same template, To review · Approved · Published · Rejected (sir, 30 Nov).
  if (subOf() === "posts" || subOf() === "ads") return feed();
  if (subOf() === "performance") return performancePage();
  if (subOf() === "ideas") return ideasPage();
  // Content opens like Outreach (sir, 30 Nov): its pages as cards in one row, then what is waiting for your approval.
  // Each card opens its page: Social posts and Ads with the standard tabs, Performance with the dashboard.
  const drafts = (S.growth.own_posts || []).filter((p) => p.state === "draft").map((p) => ({ key: `p${p.id}`, p }));
  return masterPage(postsCards() + perfCard(false) + ideasCard(), `Waiting for your approval${drafts.length ? ` · ${drafts.length}` : ""}`,
    drafts.length ? drafts.map((w, k) => pbWaitRow(w, (drafts[k + 1] || drafts[k - 1] || {}).key)).join("") : `<p class="pb-empty">No posts to approve.</p>`);
}
// Content › Ideas (sir, 30 Nov): post and content ideas, mostly from screenshots shared with the agent.
const ideasCard = () => statCard("content", "ideas", "Ideas", (S.pb?.ideas || []).length, "post ideas", "");
function ideasPage() {
  const list = S.pb?.ideas || [], day = (x) => pxDm(x.created_at);
  const rows = list.map((x) => `<div class="pb-blk"><div class="pb-it static"><span class="pb-ic">${pbSvg("post")}</span><span class="pb-rm"><b>${esc(x.text)}</b><small>${esc([day(x), x.play].filter(Boolean).join(" · "))}</small></span>
    <button type="button" class="pb-link" data-act="idea-remove" data-id="${x.id}" data-busy="…">Remove</button></div></div>`).join("");
  return subPage("content", "", (rows || `<p class="pb-empty">No ideas yet. Share a screenshot of a post you like with the agent, or tell it an idea; it is kept here.</p>`)
    + `<button type="button" class="pb-addline" data-act="idea-add">+ Tell the agent an idea</button>`);
}
function postsCards() {
  const posts = S.growth.own_posts || [], drafts = posts.filter((p) => p.state === "draft"), adPosts = posts.filter((p) => p.ad?.on);
  return statCard("content", "posts", "Social posts", drafts.length, "to approve", `${posts.filter((p) => p.state === "approved").length} scheduled · ${posts.filter((p) => p.state === "done" && (p.updated_at || "") > weekAgo()).length} published this week`)
    + statCard("content", "ads", "Ads", adPosts.filter((p) => ["active", "paused", "creating"].includes(p.ad_result?.state)).length, "running", `${adPosts.length} posts set as ads`)
    ;
}

function emReview(list) {
  let at = list.findIndex((i) => i.id === S.emCur);
  if (at < 0) at = 0;
  const i = list[at]; S.emCur = i.id;
  return `<article class="em-card"><h2 class="em-subj">${esc(i.title)}</h2>${emBody(i) ? emDetail(i) : "<p><i>No text yet.</i></p>"}
    </article>
    <div class="own-dock" role="toolbar" aria-label="Decide on this email"><div class="own-dock-btns">
      <button type="button" class="own-dock-btn reject" data-item="reject" data-id="${i.id}" data-busy="Rejecting…"><span>Reject</span></button>
      <button type="button" class="own-dock-btn edit" data-item="edit" data-id="${i.id}"><span>Edit</span></button>
      <button type="button" class="own-dock-btn approve" data-item="approve" data-id="${i.id}" data-busy="Approving…"><span>Approve</span></button>
    </div></div>`;
}
function emRow(i) {
  const l = i.lead_id ? lead(i.lead_id) : null, open = S.emOpen === i.id;
  const name = l?.contact_name || l?.company || pbClientOf(i.id)?.contact || pbClientOf(i.id)?.name || "No lead linked";
  const right = i.state === "done" ? `<b>${esc(i.updated_at ? new Date(i.updated_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) : "Sent")}</b>` : `<b>${esc(emShortWhen(i)[0])}</b><small>${esc(emShortWhen(i)[1])}</small>`;
  return `<div class="em-item${open ? " open" : ""}"><button type="button" class="em-row" data-act="em-open" data-id="${i.id}" aria-expanded="${open}">
      <span class="em-av">${esc(emInitials(name))}</span><span class="em-mid"><b>${esc(name)}${l?.contact_name && l?.company ? " · " + esc(l.company) : ""}</b><small>${esc(i.title)}</small></span><span class="em-r">${right}</span></button>
    ${open ? `<div class="em-open">${emDetail(i)}${itemButtons(i)}</div>` : ""}</div>`;
}
function emails(s) {
  const all = items(s.id, "outreach").sort(byDue);
  const groups = [["Waiting for your approval", all.filter((i) => i.state === "pending"), "Nothing waiting. Drafts appear here when the assistant writes to a lead."],
    ["Approved, ready to send", all.filter((i) => i.state === "approved"), "No approved emails waiting to go out."],
    ["Sent", all.filter((i) => i.state === "done").reverse().slice(0, 20), "No emails recorded as sent yet."]];
  const row = (i) => {
    const l = i.lead_id ? lead(i.lead_id) : null;
    return `<tr><td class="wk-date"><b>${esc(fmtDate(i.updated_at || i.due) || "—")}</b></td>
      <td><b class="strong">${esc(i.title)}</b><span class="sub">${l ? `To: <button class="linkish" type="button" data-lead="${l.id}">${esc(l.company)}</button>${l.contact_name ? " · " + esc(l.contact_name) : ""}` : "No lead linked"} · ${esc(i.channel)}${i.label ? " · " + esc(i.label) : ""}</span>${draftText(i)}${itemButtons(i)}</td>
      <td>${itemStatus(i)}</td></tr>`;
  };
  return groups.map(([title, list, empty], n) => `<section class="panel"><div class="panel-h"><div><h2>${title}</h2><p class="note">${list.length} ${list.length === 1 ? "email" : "emails"}${n === 0 ? " · Nothing is sent without your approval." : ""}</p></div></div>
    <div class="tw"><table class="wk"><thead><tr><th>Date</th><th>Email</th><th>Status</th></tr></thead><tbody>${list.length ? list.map(row).join("") : `<tr><td colspan="3" class="empty-cell">${empty}</td></tr>`}</tbody></table></div></section>`).join("");
}

function content(s) {
  const days = weekDays();
  const managed = items(s.id, "content").filter((i) => contentRhythmPost(i.id));
  const record = (day) => S.growth.content_rhythm?.days?.find((d) => d.service === s.id && d.day === day);
  // VITALS rows: day badge · title and time · coloured dot, status, then channel and format in grey.
  const badge = (day, n) => { const d = new Date(day + "T00:00:00"); return `<span class="vbadge${n === 0 ? " today" : ""}"><small>${d.toLocaleDateString("en-GB", { weekday: "short" })}</small>${d.getDate()}</span>`; };
  const line = (cls, label, key) => `<span class="r2"><i class="vdot ${cls}"></i><span class="loc">${esc(label)}</span>${key ? `<span class="sep">·</span><span class="key">${esc(key)}</span>` : ""}</span>`;
  const rows = days.map((day, n) => {
    const posts = managed.filter((i) => i.due === day).sort(byDue);
    if (!posts.length) {
      const d = record(day);
      const [cls, label] = d?.state === "generating" ? ["run", "Preparing idea…"] : d?.state === "failed" ? ["you", "Couldn't prepare the idea"] : ["later", "Proposed automatically"];
      return `<div class="vrow empty">${badge(day, n)}<span class="vbody"><span class="r1"><b>No post yet</b></span>${line(cls, label, d?.state === "failed" ? d.error : "")}</span></div>`;
    }
    return posts.map((i) => {
      const st = postStatus(i), open = S.openPost === i.id;
      return `<button type="button" class="vrow${open ? " open" : ""}" data-act="post" data-post="${i.id}" aria-expanded="${open}">${badge(day, n)}
        <span class="vbody"><span class="r1"><b>${esc(i.title)}</b><time>${esc((i.due_time || "").replace(/^0/, ""))}</time></span>${line(st.cls, st.label, `${i.channel} · ${formatLabel(i)}`)}</span></button>${open ? `<div class="vdetail">${postReview(i)}</div>` : ""}`;
    }).join("");
  }).join("");
  const waiting = waitingPosts(s.id), ideas = waiting.filter((i) => postStatus(i).step === 1);
  const missing = days.some((day) => !managed.some((i) => i.due === day) && (!record(day) || record(day).state === "failed"));
  const history = items(s.id, "content").filter((i) => !(contentRhythmPost(i.id) && days.includes(i.due))).sort(byDue).reverse();
  return `<section class="panel wk-panel"><div class="vsec"><span>This week</span>${waiting.length ? `<b>${waiting.length} waiting for you</b>` : "<span>Nothing waiting</span>"}</div>
      <div class="vacts">${ideas.length > 1 ? `<button class="btn pri" type="button" data-act="approve-all-ideas" ${paused(s.id) ? "disabled" : ""}>Approve all ${ideas.length} ideas</button>` : waiting.length ? `<button class="btn pri" type="button" data-act="post" data-post="${waiting[0].id}">Review next</button>` : ""}${missing ? `<button class="btn" type="button" data-act="generate-content-rhythm" ${paused(s.id) ? "disabled" : ""}>Prepare the week</button>` : ""}<button class="btn" type="button" data-act="edit-content-rhythm">Edit rhythm</button></div>
    <div class="vlist">${rows}</div></section>
    ${history.length ? `<details class="panel content-history"><summary>Earlier posts and other drafts · ${history.length}</summary><div class="content-list">${history.map(contentDecisionCard).join("")}</div></details>` : ""}`;
}

/* ---------- Agent settings (sir's design): one set per offering ---------- */
const DAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];
const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MIX = [["educational", "Educational"], ["capability", "Capability"], ["cta", "Call to action"]];
const IMAGE_SIZES = [["4:5", "Portrait 4:5 (1080 × 1350)"], ["1:1", "Square 1:1 (1080 × 1080)"], ["1.91:1", "Landscape 1.91:1 (1200 × 628)"]];
const savedAgent = (service) => JSON.parse(JSON.stringify(S.growth.content_rhythm?.agents?.[service] || {}));
function openAgent(service) {
  S.agentPage = service; S.agentDraft = savedAgent(service);
  window.scrollTo({ top: 0 }); render();
}
const agentChanged = () => S.agentPage && JSON.stringify(S.agentDraft) !== JSON.stringify(savedAgent(S.agentPage));
const agToggle = (key, label, help) => `<div class="ag-row"><span><b>${label}</b><small>${help}</small></span><button type="button" class="ag-switch" role="switch" aria-checked="${Boolean(S.agentDraft[key])}" aria-label="${label}" data-act="ag-flip" data-key="${key}"></button></div>`;
// Regions are picked from a list (sir: "a list of countries to choose"); "Other…" still allows a typed name.
const REGION_GROUPS = [
  ["Regions", ["GCC", "Middle East", "South Asia", "Southeast Asia", "APAC", "Europe", "North America", "Latin America", "Africa", "Oceania"]],
  ["Countries", ["Australia", "Bahrain", "Bangladesh", "Canada", "China", "Egypt", "France", "Germany", "Hong Kong", "India", "Indonesia", "Ireland", "Italy", "Japan", "Kenya", "Kuwait", "Malaysia", "Nepal", "Netherlands", "New Zealand", "Nigeria", "Oman", "Philippines", "Qatar", "Saudi Arabia", "Singapore", "South Africa", "South Korea", "Spain", "Sri Lanka", "Sweden", "Switzerland", "Thailand", "Turkey", "UAE", "United Kingdom", "United States", "Vietnam"]],
];
// Countries to tick for lead searches: only Voxel1's six target markets (user, 17 Nov); "Other" still takes any country.
const TARGET_COUNTRIES = ["UAE", "Saudi Arabia", "Qatar", "India", "Singapore", "USA"];
function regionPicker() {
  const have = new Set(S.agentDraft.regions.map((c) => c.name.toLowerCase()));
  const groups = REGION_GROUPS.map(([label, names]) => `<optgroup label="${label}">${names.filter((n) => !have.has(n.toLowerCase())).map((n) => `<option>${n}</option>`).join("")}</optgroup>`).join("");
  return `<label class="ag-chip add ag-pick">+ Add<select id="ag-region-pick" aria-label="Add a region"><option value="" selected disabled>Choose a region</option>${groups}<option value="__other">Other…</option></select></label>`;
}
const agChips = (key, label) => `${S.agentDraft[key].map((c, n) => `<button type="button" class="ag-chip" aria-pressed="${c.on}" data-act="ag-chip" data-key="${key}" data-n="${n}">${esc(c.name)}</button>`).join("")}${key === "regions" ? regionPicker() : `<button type="button" class="ag-chip add" data-act="ag-chip-add" data-key="${key}" aria-label="Add ${label}">+ Add</button>`}`;
function addAgentChip(key, name) {
  const list = S.agentDraft[key];
  name = (name || "").trim().slice(0, 40);
  if (!name) return false;
  if (list.some((c) => c.name.toLowerCase() === name.toLowerCase())) { notice(`${name} is already in the list.`, true); return false; }
  if (list.length >= 20) { notice("Keep it to 20 or fewer.", true); return false; }
  list.push({ name, on: true }); return true;
}
// Company accounts, shared by every offering. Check reads the account name only; nothing is posted.
const ACCOUNTS = [["facebook", "Facebook Page", "Publishes approved posts"], ["instagram", "Instagram", "Publishes approved posts"], ["x", "X (Twitter)", "Publishes approved posts"]];
const connectedAccounts = () => `<section class="ag-card"><div class="ag-head"><h3>Connected accounts</h3><small>All offerings</small></div>
  ${ACCOUNTS.map(([id, label, use]) => { const ready = (id === "facebook" ? S.growth.facebook : S.growth.social?.[id])?.configured;
    return `<div class="ag-row"><span><b>${label}</b><small>${ready ? use : "Not set up: add its keys to the server"}</small></span><button type="button" class="rf-btn" data-act="ag-account-check" data-account="${id}" data-busy="Checking…" ${ready ? "" : "disabled"}>Check</button></div>`; }).join("")}
  ${linkedinRow()}
  <p class="ag-note">Check confirms which account is connected. Nothing is posted.</p></section>`;
// LinkedIn is connected by a page admin clicking Allow once; LinkedIn's access runs out after about 60 days unless it renews itself.
function linkedinRow() {
  const l = S.growth.linkedin || {};
  if (!l.configured) return `<div class="ag-row"><span><b>LinkedIn page</b><small>Not set up: add the LinkedIn app keys to the server</small></span><button type="button" class="rf-btn" disabled>Connect</button></div>`;
  if (!l.connected) return `<div class="ag-row"><span><b>LinkedIn page</b><small>Not connected. A Voxel1 BIM page admin clicks Connect and allows access.</small></span><button type="button" class="rf-btn dark" data-act="ag-linkedin-connect" data-busy="Opening…">Connect</button></div>`;
  const soon = !l.renews && l.until && new Date(l.until) - Date.now() < 7 * 86400000;
  return `<div class="ag-row"><span><b>LinkedIn page</b><small>${esc(l.page)} · publishes approved posts${l.renews ? "" : ` · connected until ${esc(contentTime(l.until))}`}</small></span>
    <span class="ag-row-btns"><button type="button" class="rf-btn${soon ? " dark" : ""}" data-act="ag-linkedin-connect" data-busy="Opening…">Reconnect</button><button type="button" class="rf-btn" data-act="ag-account-check" data-account="linkedin" data-busy="Checking…">Check</button></span></div>`;
}
function agentPage() {
  const a = S.agentDraft, service = S.agentPage, ids = S.growth.content_rhythm?.style_sample_ids?.[service] || [];
  const total = MIX.reduce((sum, [k]) => sum + (Number(a.mix[k]) || 0), 0);
  return `<div class="rf ag">
    <header class="ag-top"><button type="button" class="ag-back" data-act="ag-back" aria-label="Back to posts"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"></path></svg></button><b>Agent settings</b>
      <span class="rf-select"><select id="ag-service" aria-label="Offering">${SERVICES.map((s) => `<option value="${s.id}" ${service === s.id ? "selected" : ""}>${esc(svc(s.id).name)}</option>`).join("")}</select><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"></path></svg></span></header>
    <div class="ag-body">
    <section class="ag-card">${agToggle("active", "Agent active", "Drafts new posts on schedule")}${agToggle("auto_publish", "Auto-publish approved posts", a.auto_publish ? "On: approved posts publish at their time" : "Off: approved posts wait for you to release")}</section>
    <section class="ag-card"><div class="ag-row"><span><b>Ad posts</b><small>${S.growth.ad_plan?.enabled ? `On: after every ${S.growth.ad_plan.round || 5} posts Gemini recommends one for an ad (all offerings)` : "Off: no ads are recommended or run"}</small></span><button type="button" class="ag-switch" role="switch" aria-checked="${Boolean(S.growth.ad_plan?.enabled)}" aria-label="Ad posts" data-act="own-ad-switch" data-busy="…"></button></div></section>
    <section class="ag-card"><h3>Goal</h3>
      <div class="ag-seg" role="radiogroup" aria-label="Goal">${["Leads", "Awareness", "Enquiries"].map((g) => `<button type="button" role="radio" aria-checked="${a.goal === g}" data-act="ag-goal" data-goal="${g}">${g}</button>`).join("")}</div>
      <div class="ag-two"><label>Monthly target<input type="number" min="0" max="100000" inputmode="numeric" data-ag="monthly_target" value="${esc(a.monthly_target)}"></label>
      <label>Send leads to<input type="text" maxlength="200" data-ag="send_to" placeholder="Email or CRM" value="${esc(a.send_to)}"></label></div>
      <label>Call to action<input type="text" maxlength="120" data-ag="cta" value="${esc(a.cta)}"></label></section>
    <section class="ag-card"><h3>Audience</h3><div class="ag-chips">${agChips("audience", "an audience")}</div>
      <div class="ag-regions"><span>Regions</span><div class="ag-chips">${agChips("regions", "a region")}</div></div></section>
    <section class="ag-card"><h3>Frequency</h3>
      <div class="ag-row"><b>Posts per week</b><span class="ag-step"><button type="button" data-act="ag-posts" data-step="-1" aria-label="Fewer posts" ${a.days.length <= 1 ? "disabled" : ""}>−</button><output>${a.days.length}</output><button type="button" data-act="ag-posts" data-step="1" aria-label="More posts" ${a.days.length >= 7 ? "disabled" : ""}>+</button></span></div>
      <div class="ag-days">${DAY_LETTERS.map((l, d) => `<button type="button" aria-pressed="${a.days.includes(d)}" aria-label="${DAY_NAMES[d]}" data-act="ag-day" data-day="${d}">${l}</button>`).join("")}</div>
      <div class="ag-two"><label>Post time (IST)<input type="time" data-ag="post_time" value="${esc(a.post_time)}"></label>
      <label>Drafts ahead<select data-ag="weeks_ahead">${[1, 2, 3, 4].map((w) => `<option value="${w}" ${a.weeks_ahead === w ? "selected" : ""}>${w} week${w > 1 ? "s" : ""}</option>`).join("")}</select></label></div></section>
    <section class="ag-card"><h3>Content mix</h3>
      <div class="ag-bar" aria-hidden="true">${MIX.map(([k]) => `<i data-mixbar="${k}" style="flex:${Number(a.mix[k]) || 0}"></i>`).join("")}</div>
      <div class="ag-mix">${MIX.map(([k, label]) => `<label><span><input type="number" min="0" max="100" inputmode="numeric" data-mix="${k}" value="${esc(a.mix[k])}">%</span>${label}</label>`).join("")}</div>
      <p class="ag-warn" id="ag-mix-warn" ${total === 100 ? "hidden" : ""}>The mix adds up to <b>${total}%</b>; make it 100%.</p>
      <div class="ag-row"><b>Formats</b><span class="ag-chips">${[["single", "Single image"], ["carousel", "Carousel"]].map(([f, label]) => `<button type="button" class="ag-chip" aria-pressed="${a.formats.includes(f)}" data-act="ag-format" data-format="${f}">${label}</button>`).join("")}</span></div>
      <label>Image size<select data-ag="image_size">${IMAGE_SIZES.map(([v, label]) => `<option value="${v}" ${(a.image_size || "4:5") === v ? "selected" : ""}>${label}</option>`).join("")}</select></label></section>
    <section class="ag-card"><h3>Voice &amp; rules</h3>
      <label>Tone<input type="text" maxlength="200" data-ag="tone" value="${esc(a.tone)}"></label>
      <label>Never mention<textarea rows="2" maxlength="500" data-ag="never_mention">${esc(a.never_mention)}</textarea></label>
      <label>Instructions for every post and image<textarea rows="3" maxlength="1000" data-ag="instructions" placeholder="e.g. Dark background. Never squeeze the logo. Real site photos, not cartoons.">${esc(a.instructions || "")}</textarea></label>
      <div class="ag-row"><b>Max hashtags</b><span class="ag-step"><button type="button" data-act="ag-tags" data-step="-1" aria-label="Fewer hashtags" ${a.max_hashtags <= 0 ? "disabled" : ""}>−</button><output>${a.max_hashtags}</output><button type="button" data-act="ag-tags" data-step="1" aria-label="More hashtags" ${a.max_hashtags >= 10 ? "disabled" : ""}>+</button></span></div></section>
    <section class="ag-card"><div class="ag-head"><h3>Quality samples</h3><small>${ids.length} saved</small></div>
      <div class="ag-samples">${ids.map((id) => `<span class="ag-sample"><img src="/api/growth/style-samples/${service}/${id}.jpg" alt="Saved quality sample"><button type="button" data-act="ag-sample-remove" data-id="${id}" aria-label="Remove sample">×</button></span>`).join("")}
        ${ids.length < 6 ? `<label class="ag-sample add" aria-label="Add quality samples"><input type="file" id="ag-sample-input" accept="image/png,image/jpeg,image/webp" multiple hidden>+</label>` : ""}</div>
      <p class="ag-note">The agent matches new drafts to these. Samples attached in Changes with "Also use for future posts" are added here.</p></section>
    ${connectedAccounts()}
    </div>
    <footer class="ag-foot"><button type="button" class="rf-btn" data-act="ag-discard">Discard</button><button type="button" class="rf-btn dark" data-act="ag-save" data-busy="Saving…">Save settings</button></footer></div>`;
}
document.addEventListener("input", (e) => {
  if (!S.agentPage) return;
  const key = e.target.dataset?.ag, mix = e.target.dataset?.mix;
  if (key) S.agentDraft[key] = ["monthly_target", "weeks_ahead"].includes(key) ? Number(e.target.value) : e.target.value;
  if (mix) {
    S.agentDraft.mix[mix] = Number(e.target.value);
    const total = MIX.reduce((sum, [k]) => sum + (Number(S.agentDraft.mix[k]) || 0), 0);
    MIX.forEach(([k]) => { const bar = document.querySelector(`[data-mixbar="${k}"]`); if (bar) bar.style.flex = Number(S.agentDraft.mix[k]) || 0; });
    const warn = $("ag-mix-warn");
    if (warn) { warn.hidden = total === 100; warn.innerHTML = `The mix adds up to <b>${total}%</b>; make it 100%.`; }
  }
});
document.addEventListener("change", async (e) => {
  if (e.target.id === "ag-service") {
    if (agentChanged() && !confirm("Discard the unsaved changes for this offering?")) { e.target.value = S.agentPage; return; }
    openAgent(e.target.value); return;
  }
  if (e.target.dataset?.ag === "weeks_ahead") S.agentDraft.weeks_ahead = Number(e.target.value);
  if (e.target.id === "ag-region-pick") {
    const pick = e.target.value;
    if (addAgentChip("regions", pick === "__other" ? prompt("Add a region") : pick)) render(); else e.target.value = "";
    return;
  }
  if (e.target.id !== "ag-sample-input") return;
  const files = [...e.target.files].slice(0, 3);
  if (!files.length) return;
  const blobs = [];
  for (const file of files) { try { blobs.push(await sampleJpeg(file)); } catch { notice(`${file.name} could not be read. Add a PNG, JPEG or WebP screenshot.`, true); } }
  if (blobs.length) await run(async () => api(`/api/growth/content/style-samples/${S.agentPage}/add`, { method: "POST", headers: { "Content-Type": "application/x-image-list" }, body: await sizedList(blobs) }), `${blobs.length} quality sample${blobs.length > 1 ? "s" : ""} added.`).catch(() => {});
});
async function agentAct(d) {
  const a = S.agentDraft;
  switch (d.act) {
    case "ag-flip": a[d.key] = !a[d.key]; break;
    case "ag-goal": a.goal = d.goal; break;
    case "ag-chip": a[d.key][Number(d.n)].on = !a[d.key][Number(d.n)].on; break;
    case "ag-chip-add": {
      if (!addAgentChip(d.key, prompt(d.key === "regions" ? "Add a region" : "Add an audience"))) return;
      break;
    }
    case "ag-day": {
      const day = Number(d.day);
      if (a.days.includes(day)) { if (a.days.length > 1) a.days = a.days.filter((x) => x !== day); }
      else a.days = [...a.days, day].sort();
      break;
    }
    case "ag-posts": {
      if (Number(d.step) > 0) { const free = [0, 2, 4, 1, 3, 5, 6].find((x) => !a.days.includes(x)); if (free !== undefined) a.days = [...a.days, free].sort(); }
      else if (a.days.length > 1) a.days = a.days.slice(0, -1);
      break;
    }
    case "ag-format": {
      const on = a.formats.includes(d.format);
      if (on && a.formats.length === 1) { notice("Keep at least one format.", true); return; }
      a.formats = on ? a.formats.filter((f) => f !== d.format) : ["single", "carousel"].filter((f) => f === d.format || a.formats.includes(f));
      break;
    }
    case "ag-tags": a.max_hashtags = Math.max(0, Math.min(10, a.max_hashtags + Number(d.step))); break;
    case "ag-sample-remove":
      if (!confirm("Remove this quality sample?")) return;
      await run(() => api(`/api/growth/content/style-samples/${S.agentPage}/remove/${d.id}`, { method: "POST" }), "Sample removed.").catch(() => {});
      return;
    case "ag-account-check": {
      const name = Object.fromEntries([...ACCOUNTS, ["linkedin", "LinkedIn page"]].map(([id, label]) => [id, label]))[d.account];
      await run(() => api(d.account === "linkedin" ? "/api/linkedin/check" : `/api/growth/${d.account}/check`, { method: "POST" }),
        (r) => `${name} connected: ${r.page_name || r.page || "@" + r.username}. Nothing was posted.`).catch(() => {});
      return;
    }
    case "ag-linkedin-connect": {
      // LinkedIn's own page opens; after Allow it comes back here connected.
      const r = await api("/api/linkedin/connect", { method: "POST", body: "{}" }).catch((err) => { notice(err.message, true); return null; });
      if (r?.url) location.href = r.url;
      return;
    }
    case "ag-back": case "ag-discard":
      if (agentChanged() && !confirm("Discard your changes?")) return;
      S.agentPage = null; S.agentDraft = null; window.scrollTo({ top: 0 }); break;
    case "ag-save": {
      const revision = S.growth.content_rhythm.config.find((c) => c.service === S.agentPage).revision;
      await run(() => api(`/api/growth/content/agent/${S.agentPage}`, { method: "PUT", body: JSON.stringify({ revision, agent: a }) }), `Settings saved for ${svc(S.agentPage).name}.`)
        .then(() => { S.agentDraft = savedAgent(S.agentPage); render(); }).catch(() => {});
      return;
    }
    default: return;
  }
  render();
}

/* ---------- review feed (sir's Content design: one feed for every offering) ---------- */
const AGENTS = { bim: ["BS", "BIM Services agent", "Voxel1 BIM Services"], vitals: ["VT", "VITALS agent", "VITALS"], xim: ["XI", "XIM agent", "XIM Platform"], agents: ["AI", "AI Agents agent", "Voxel1 AI Agents"], rebar: ["RS", "Rebar Studio agent", "Rebar Studio (by Voxel1)"], training: ["AC", "Academy agent", "Voxel1 Academy"] };
const FEED_DECISIONS = ["approve-idea", "approve-final", "reject", "feed-send"];
const FEED_TABS = [["review", "To review"], ["approved", "Approved"], ["rejected", "Rejected"]];
const ago = (iso) => {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};
const slotText = (iso) => new Date(iso).toLocaleString("en-GB", { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const feedPool = () => S.growth.items.filter((i) => i.kind === "content" && SOCIAL.includes(i.channel) && AGENTS[i.service] && [i.service, "all"].includes(S.feedTarget || "all"));
const feedTab = (i) => i.state === "pending" ? "review" : i.state === "rejected" ? "rejected" : "approved";
// Where a post stands in the feed. Older posts (no rhythm record) with a caption are ready for final approval.
function feedStage(i) {
  const r = contentRhythmPost(i.id);
  if (i.state !== "pending") return i.state;
  if (r?.preparation === "failed") return "failed";
  if (r ? !r.idea_approved : !i.body.trim()) return "idea";
  if (r && !(r.preparation === "ready" && i.body.trim())) return "revising";
  return "post";
}
// The brief is the idea, then one "Change requested:" line per note sent to the agent.
const feedNotes = (i) => (contentMeta(i.id).brief || "").split(/\n\nChange requested: /);
function feedCaption(i) {
  const lines = i.body.trim().split("\n");
  const tags = [];
  while (lines.length && /^(#\S+\s*)+$/.test(lines.at(-1).trim())) tags.unshift(lines.pop().trim());
  return { text: lines.join("\n").trim(), tags: tags.join(" ") };
}
function feedVisual(i, stage) {
  if (!i.body.trim() || stage === "revising") {
    const what = stage === "revising" ? "The agent is making the caption and graphic." : `${isCarousel(i) ? "Carousel · cover and three slides" : "Single image"}, made after you approve this idea.`;
    return `<div class="rf-visual"><svg aria-hidden="true" width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"></rect><circle cx="9" cy="9" r="2"></circle><path d="m21 15-4.5-4.5L5 21"></path></svg><b>AI visual</b><span>${esc(what)}</span></div>`;
  }
  return isCarousel(i)
    ? `<div class="rf-carousel"><div class="rf-slides">${Array.from({ length: slideCount(i) }, (_, n) => `<img loading="lazy" src="${slideSrc(i, n + 1)}" alt="Slide ${n + 1} of ${slideCount(i)}">`).join("")}</div>
      <span class="rf-dots" aria-hidden="true">${Array.from({ length: slideCount(i) }, (_, n) => `<i${n ? "" : ' class="on"'}></i>`).join("")}</span></div>`
    : `<img class="rf-image" loading="lazy" src="${slideSrc(i, 1)}" alt="Graphic for ${esc(i.title)}">`;
}
// The open tab's posts in feed order; Approved shows scheduled first, then posted.
const feedList = (tab = S.feedTab || "review") => feedPool().filter((i) => feedTab(i) === tab).sort(tab === "approved" ? (a, b) => (a.state === "done") - (b.state === "done") || byDue(a, b) : byDue);
// One post on screen at a time. Stay on the same post across reloads; when it leaves the tab, show the one now in its place.
function feedAt(list) {
  let at = list.findIndex((i) => i.id === S.feedCur);
  if (at < 0) at = Math.min(S.feedIdx || 0, list.length - 1);
  S.feedCur = list[at].id; S.feedIdx = at;
  return at;
}
// Previous / Next as small arrows beside the post's agent, with "2/30" between them.
const feedNav = (list, at) => `<div class="rf-step"><button type="button" data-act="feed-move" data-step="-1" aria-label="Previous post" ${at ? "" : "disabled"}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"></path></svg></button>
  <span>${at + 1}/${list.length}</span>
  <button type="button" data-act="feed-move" data-step="1" aria-label="Next post" ${at < list.length - 1 ? "" : "disabled"}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"></path></svg></button></div>`;
// The post type picked in the open Changes box, else the post's own.
const feedFormat = (i) => S.feedPick || (isCarousel(i) ? "carousel" : "single");
function feedCard(i, nav = "") {
  const [initials, agent] = AGENTS[i.service], stage = feedStage(i), m = contentMeta(i.id), off = paused(i.service) ? "disabled" : "";
  const notes = feedNotes(i).slice(1);
  const badge = { idea: ["Idea to review", "review"], post: ["Post to review", "review"], revising: [notes.length ? "Revising" : "Preparing", "revising"], failed: ["Needs attention", "failed"], rejected: ["Rejected", "rejected"] }[stage];
  const cap = feedCaption(i);
  // The post's title, then its description (the caption, or the idea's brief before the caption is made).
  const body = `<b class="rf-title">${esc(i.title)}</b><p>${esc(i.body.trim() && stage !== "revising" ? cap.text : feedNotes(i)[0])}</p>`;
  const open = S.feedOpen === i.id;
  let foot = "";
  if (stage === "rejected") foot = `<div class="rf-done"><span>Rejected — the agent will not post this</span><button type="button" class="rf-btn" data-item="reopen" data-id="${i.id}" data-busy="Undoing…">Undo</button></div>`;
  else if (stage === "revising") foot = `<div class="rf-revising">${notes.length ? "Agent is revising this post from your notes…" : "Agent is preparing the caption and graphic…"}</div>`;
  else if (open) foot = `<div class="rf-note"><div class="rf-typerow"><span class="rf-label">Post type</span><div class="rf-format" role="radiogroup" aria-label="Post type">${[["single", "Single image"], ["carousel", "Carousel"]].map(([v, t]) => `<button type="button" role="radio" data-act="feed-format" data-format="${v}" aria-checked="${feedFormat(i) === v}">${t}</button>`).join("")}</div></div>
    <label for="rf-note-${i.id}">What should the agent change?</label><textarea id="rf-note-${i.id}" rows="3" maxlength="2000" placeholder="Shorter caption, drop the second hashtag">${esc(S.feedDraft || "")}</textarea>
    <p class="rf-hint" id="rf-note-error" role="alert" hidden>Choose a different post type, write a note or attach a sample first.</p>
    <div class="rf-attach"><label class="rf-attach-btn"><input type="file" id="rf-sample-input" accept="image/png,image/jpeg,image/webp" multiple hidden ${(S.feedSamples || []).length >= 3 ? "disabled" : ""}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"></path></svg>Attach sample</label>
      ${(S.feedSamples || []).map((x, n) => `<span class="rf-chip"><img src="${x.url}" alt=""><span><b>${esc(x.name)}</b><small>Quality reference</small></span><button type="button" data-act="feed-sample-remove" data-n="${n}" aria-label="Remove ${esc(x.name)}">×</button></span>`).join("")}${S.feedPreparing ? `<span class="rf-chip"><span class="rf-spin" aria-hidden="true"></span><span><b>Preparing ${S.feedPreparing} screenshot${S.feedPreparing > 1 ? "s" : ""}…</b><small>Quality reference</small></span></span>` : ""}</div>
    ${(S.feedSamples || []).length ? `<label class="rf-keep"><input type="checkbox" id="rf-keep" ${S.feedKeep ? "checked" : ""}> Also use for future ${esc(svc(i.service).name)} posts</label>` : ""}
    ${S.growth.content_rhythm?.style_samples?.[i.service] ? `<p class="rf-saved">${S.growth.content_rhythm.style_samples[i.service]} saved style samples guide new ${esc(svc(i.service).name)} posts. <button type="button" class="linkish" data-act="feed-clear-style" data-service="${i.service}">Clear</button></p>` : ""}
    <div class="rf-row"><button type="button" class="rf-btn" data-act="feed-cancel">Cancel</button><button type="button" class="rf-btn dark" data-item="feed-send" data-id="${i.id}" data-busy="Sending…" ${off}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"></path><path d="M22 2 15 22l-4-9-9-4 20-7z"></path></svg>Send to agent</button></div></div>`;
  else foot = `${off ? '<p class="rf-hint">Paused. Tap Resume at the top to use these buttons.</p>' : stage === "failed" ? '<p class="rf-hint">Approve is off until the agent remakes this post. Tap Changes to send it back.</p>' : ""}<div class="rf-actions"><button type="button" class="rf-btn" data-item="reject" data-id="${i.id}" data-busy="Rejecting…" ${off}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"></path></svg>Reject</button>
    <button type="button" class="rf-btn line" data-act="feed-changes" data-post="${i.id}" ${off}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>Changes</button>
    <button type="button" class="rf-btn dark" data-item="${stage === "idea" ? "approve-idea" : "approve-final"}" data-id="${i.id}" data-busy="Approving…" ${off || stage === "failed" ? "disabled" : ""}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"></path></svg>Approve</button></div>`;
  return `<article class="rf-card${open ? " is-changing" : ""}"><div class="rf-scroll" id="rf-scroll">
    <div class="rf-head"><div class="rf-who"><span class="rf-avatar">${initials}</span><span><b>${esc(agent)}</b><small>${stage === "post" ? "" : `<em class="rf-state ${badge[1]}">${badge[0]}</em> · `}v${i.revision} · ${esc(i.channel)} · ${esc(i.due ? `${dayLabel(i.due)}${i.due_time ? ", " + i.due_time : ""}` : ago(i.updated_at))}</small></span></div>${nav || `<span class="rf-badge ${badge[1]}">${badge[0]}</span>`}</div>
    ${feedVisual(i, stage)}
    ${notes.length && stage === "post" ? '<div class="rf-revised">Revised by the agent from your notes — review again.</div>' : ""}
    ${stage === "post" && contentRhythmPost(i.id)?.rule_warning ? `<div class="rf-rulewarn">${esc(contentRhythmPost(i.id).rule_warning)}. Tap Changes to fix it.</div>` : ""}
    <div class="rf-caption">${body}${cap.tags && stage !== "revising" ? `<span class="rf-tags">${esc(cap.tags)}</span>` : ""}</div>
    ${notes.length ? `<div class="rf-comments">${notes.map((n) => `<div><span><b>You</b>  ${esc(n)}</span><small>${stage === "revising" ? "Sent to agent" : "Applied"}</small></div>`).join("")}</div>` : ""}
    ${contentRhythmPost(i.id)?.error ? `<p class="rf-error" role="alert">${esc(contentRhythmPost(i.id).error)}</p>` : ""}</div>
    <div class="rf-dock">${foot}</div></article>`;
}
function feedRow(i) {
  const [, , offer] = AGENTS[i.service], m = contentMeta(i.id), posted = i.state === "done", url = safeUrl(m.posted_url);
  const trouble = ["failed", "uncertain"].includes(m.publish_state);
  const pill = posted ? `Posted · ${ago(m.published_at || i.updated_at)}` : trouble ? "Publishing needs attention" : m.scheduled_at ? `Scheduled · ${slotText(m.scheduled_at)}` : "Approved · not scheduled";
  const thumb = i.body.trim() ? `<img src="${slideSrc(i, 1)}" alt="" loading="lazy">` : `<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"></rect><circle cx="9" cy="9" r="2"></circle><path d="m21 15-4.5-4.5L5 21"></path></svg>`;
  const action = posted ? "" : trouble ? `<button type="button" class="rf-btn" data-item="retry-publishing" data-id="${i.id}" data-busy="Retrying…">Retry</button>` : m.publish_state === "sending" ? "" : `<button type="button" class="rf-btn" data-item="unapprove" data-id="${i.id}" data-busy="Undoing…">Undo</button>`;
  return `<div class="rf-line"><span class="rf-thumb">${thumb}</span><span class="rf-mid"><b>${esc(offer)}</b><span class="rf-clip">${esc(feedCaption(i).text || i.title)}</span>
    <span class="rf-pill ${posted ? "posted" : trouble ? "failed" : ""}">${esc(pill)}</span>
    ${posted ? (url ? `<a class="rf-meta" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open the ${esc(i.channel)} post ↗</a>` : '<small class="rf-meta">Post link not recorded</small>') : `<small class="rf-meta">${trouble ? esc(m.publish_error || "No clear answer from Facebook. Check the Page before retrying.") : i.channel !== "Facebook" ? `${esc(i.channel)} publishing is not connected yet` : m.scheduled_at ? "Interactions show once it goes live" : "Not scheduled. Undo, then approve again to schedule it."}</small>`}</span>${action}</div>`;
}
// Rejected posts as rows, like the Approved list; Undo puts one back in To review.
function feedRejectedRow(i) {
  const [, , offer] = AGENTS[i.service];
  const thumb = i.body.trim() ? `<img src="${slideSrc(i, 1)}" alt="" loading="lazy">` : `<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"></rect><circle cx="9" cy="9" r="2"></circle><path d="m21 15-4.5-4.5L5 21"></path></svg>`;
  return `<div class="rf-line"><span class="rf-thumb">${thumb}</span><span class="rf-mid"><b>${esc(offer)}</b><span class="rf-clip">${esc(i.title)}</span>
    <span class="rf-pill rejected">Rejected · ${esc(ago(i.updated_at))}</span>
    <small class="rf-meta">${esc(i.channel)}${i.due ? ` · ${esc(dayLabel(i.due))}${i.due_time ? ", " + esc(i.due_time) : ""}` : ""} · the agent will not post this</small></span>
    <button type="button" class="rf-btn" data-item="reopen" data-id="${i.id}" data-busy="Undoing…">Undo</button></div>`;
}
/* ---------- Posts from our own images (sir: images made in another AI tool; Gemini posts are off) ---------- */
const OWN_SLOTS = [["portrait", "Portrait 4:5"], ["square", "Square"], ["story", "Story 9:16"], ["landscape", "Landscape"]];
// Carousel: up to 10 slides of one shape (slide1…); X shows the first 4 (its limit).
const OWN_MAX_SLIDES = 10, OWN_X_SLIDES = 4;
const ownSlides = (p) => Array.from({ length: OWN_MAX_SLIDES }, (_, n) => `slide${n + 1}`).filter((s) => p.images[s]);
const OWN_PLATFORMS = [["facebook", "Facebook Page"], ["instagram", "Instagram"], ["instagram_story", "Instagram story"], ["facebook_story", "Facebook story"], ["x", "X (Twitter)"], ["linkedin", "LinkedIn page"]];
const OWN_NOTES = { instagram_story: "Posts the image as a story. Meta does not let apps add a link sticker, so the story has no clickable link.", facebook_story: "Posts the image as the Page's story. No link sticker (Meta does not allow it for apps).", x: "X charges per post on the pay-per-use plan. The link in the text is clickable." };
const ownPost = (id) => (S.growth.own_posts || []).find((p) => p.id === id);
const ownImg = (p, slot) => `/api/growth/own-posts/${p.id}/${slot}.img?r=${p.revision}`;
const istParts = (iso) => { if (!iso) return ["", ""]; const t = new Date(iso).toLocaleString("en-CA", { timeZone: "Asia/Kolkata", hour12: false, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }); const [d, h] = t.split(", "); return [d, h.replace(/^24/, "00")]; };
function ownState(p) {
  const results = OWN_PLATFORMS.filter(([id]) => p.plan[id]?.on).map(([id]) => p.results[id]?.state || "");
  if (p.state === "draft") return ["Draft", ""];
  if (results.some((r) => r === "failed" || r === "uncertain")) return ["Needs attention", "failed"];
  if (p.state === "done") return ["Published", "posted"];
  return [results.some(Boolean) ? "Publishing…" : "Approved", "posted"];
}
function ownResult(p, id, label) {
  const r = p.results[id] || {};
  if (!p.plan[id]?.on) return "";
  const text = r.state === "sent" ? (r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Posted ↗</a>` : "Posted") + (r.comment ? ` · link comment ${esc(r.comment)}` : "") + (r.of > 1 ? ` · ${r.stories} of ${r.of} stories out${r.story_error ? ` · ${esc(r.story_error)}` : ""}` : "")
    : r.state === "failed" ? `Failed: ${esc(r.error)}` : r.state === "uncertain" ? esc(r.error) : r.state === "sending" ? "Sending…" : p.state === "draft" ? "Will post" : "Waiting for its time";
  const retry = ["failed", "uncertain"].includes(r.state) ? `<button type="button" class="rf-btn" data-act="own-retry" data-id="${p.id}" data-platform="${id}" data-busy="…">Try again</button>` : "";
  return `<div class="ag-row"><span><b>${label}</b><small>${text}</small>${r.state === "sent" && !id.endsWith("_story") ? ownStats(p.stats?.[id]) : ""}</span>${retry}</div>`;
}
// The numbers each platform reports for the published post, read by the worker (hourly on day one, then every 6 hours).
const OWN_STATS = [["views", "Views"], ["reached", "Reached"], ["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["saves", "Saves"], ["replies", "Replies"], ["clicks", "Link clicks"]];
const AD_STATS = [["views", "Views"], ["reached", "Reached"], ["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["saves", "Saves"], ["clicks", "Learn more clicks"]];
// Numbers as small tiles: the number big, what it means underneath.
const statTiles = (n, list) => list.filter(([k]) => Number.isInteger(n[k]))
  .map(([k, l]) => `<span class="st-tile"><b>${n[k].toLocaleString("en-IN")}</b><small>${l}</small></span>`).join("");
function ownStats(n) {
  if (!n) return `<small class="st-note">Results appear within an hour</small>`;
  const tiles = statTiles(n, OWN_STATS);
  return `<div class="st-grid">${tiles || `<small class="st-note">No numbers from this platform yet</small>`}</div>
    <small class="st-note${n.error ? " bad" : ""}">${n.error ? "Last check failed: " + esc(n.error) : "Updated " + esc(ago(n.at))}</small>`;
}
function ownAd(p) {
  if (!p.ad?.on) return "";
  const r = p.ad_result || {}, n = r.numbers, budget = Number(p.ad.budget) || 0;
  const [label, tone] = { creating: ["Making the ad…", "wait"], paused: ["Paused test · spends nothing", "wait"], active: ["Running", "on"], finished: ["Finished", "done"], stopped: ["Stopped", "off"], failed: ["Could not make the ad", "bad"] }[r.state]
    || [p.ad_status?.live ? "Starts at the post's time" : "Not started · spending is off", "wait"];
  const buttons = [r.preview ? `<a class="rf-btn" href="${esc(r.preview)}" target="_blank" rel="noopener">See the ad</a>` : "",
    ["paused", "active"].includes(r.state) ? `<button type="button" class="rf-btn" data-act="own-ad-stop" data-id="${p.id}" data-busy="Stopping…">Stop ad</button>` : ""].join("");
  const spent = n ? Math.min(100, budget ? n.spent / budget * 100 : 0) : 0;
  return `<div class="own-ad">
    <div class="ad-head"><b>Ad with Learn more button</b><span class="ad-pill ${tone}">${esc(label)}</span></div>
    ${n ? `<div class="ad-spend"><span><b>Rs. ${n.spent.toLocaleString("en-IN")}</b> spent of Rs. ${budget.toLocaleString("en-IN")}</span><small>${esc(String(p.ad.days))} days</small></div>
      <div class="ad-bar"><i style="width:${spent.toFixed(1)}%"></i></div>
      <div class="st-grid">${statTiles(n, AD_STATS)}</div><small class="st-note">Updated ${esc(ago(n.checked))} · Facebook and Instagram together</small>`
      : `<small class="st-note">Up to Rs. ${budget.toLocaleString("en-IN")} over ${esc(String(p.ad.days))} days. Views, likes and clicks show here once it runs.</small>`}
    ${r.error || r.reason ? `<small class="st-note${r.error ? " bad" : ""}">${esc(r.error || r.reason)}</small>` : ""}
    ${buttons ? `<div class="own-actions">${buttons}</div>` : ""}</div>`;
}
// Sir's images come in four shapes; each goes to its slot by its shape.
const ownShape = (w, h) => { const r = w / h; return r < 0.68 ? "story" : r < 0.9 ? "portrait" : r <= 1.1 ? "square" : "landscape"; };
const OWN_LINK = "https://www.voxel1.com/#contact";
// Which image each platform uses: the feed takes portrait (else square), stories the 9:16 one, X the wide one (else square or portrait).
function ownPlanFor(slots, current) {
  const feed = ["portrait", "square"].find((s) => slots.has(s)), x = ["landscape", "square", "portrait"].find((s) => slots.has(s));
  const plan = JSON.parse(JSON.stringify(current));
  if (slots.has("slide1")) {
    // A carousel: all slides on Instagram and Facebook, the first 4 on X (the rest as a reply); LinkedIn takes single images.
    for (const id of ["facebook", "instagram"]) Object.assign(plan[id], { on: true, image: "carousel" });
    // Each slide also goes as its own story (sir, 18 Nov): the server makes every slide a 9:16 story picture.
    for (const id of ["instagram_story", "facebook_story"]) Object.assign(plan[id], { on: true, image: "slides" });
    Object.assign(plan.x, { on: Boolean(S.growth.social?.x?.configured), image: "carousel" });
    if (plan.linkedin) Object.assign(plan.linkedin, { on: false });
    return plan;
  }
  for (const id of ["facebook", "instagram"]) Object.assign(plan[id], { on: Boolean(feed), image: feed || "portrait" });
  for (const id of ["instagram_story", "facebook_story"]) Object.assign(plan[id], { on: slots.has("story"), image: "story" });
  Object.assign(plan.x, { on: Boolean(x) && Boolean(S.growth.social?.x?.configured), image: x || "landscape" });
  // LinkedIn takes the square image (else portrait or wide), once a page admin has connected it.
  const li = ["square", "portrait", "landscape"].find((s) => slots.has(s));
  if (plan.linkedin) Object.assign(plan.linkedin, { on: Boolean(li) && Boolean(S.growth.linkedin?.connected), image: li || "square" });
  return plan;
}
// Gemini chooses each new post's day and time (sir, 21 Nov), so the upload box has no date fields; ✎ Edit still changes it.
function ownNewBox() {
  return `<section class="ag-card own-new"><label class="own-drop"><input type="file" id="own-files" accept="image/png,image/jpeg,.zip,application/zip" multiple hidden>
      <span>+</span><b>Upload images</b><small>or ZIP</small></label>
    ${typeof linkedinSoon === "function" ? linkedinSoon() : ""}</section>`;
}
// The product's plan for paid ads: the ad running now, or the post it recommends for the next one; it starts only when a person approves.
function ownAdPlan() {
  const a = S.growth.ad_plan;
  if (!a || a.kind === "off") return "";  // Ad posts switched off in Agent settings: no card
  const p = a.post_id ? ownPost(a.post_id) : null, money = `Rs. ${Number(a.budget).toLocaleString("en-IN")} for ${a.days} days`;
  const see = p ? `<button type="button" class="rf-btn" data-act="own-ad-see" data-id="${p.id}">See the post</button>` : "";
  const start = a.published ? "Starts within the hour" : "Starts at the post's time";
  const states = { waiting: start, creating: "Being made", paused: a.live ? start : "Made, paused", active: "Running" };
  let body = "";
  if (a.kind === "running") {
    body = `<b>Ad now: ${esc(a.title)}</b><small>${esc(states[a.state] || a.state)}${a.until ? ` · until ${esc(contentTime(a.until))}` : ""}. The next ad is recommended when it ends; one ad runs at a time.</small>
      ${a.live ? "" : `<small class="st-note">Spending is switched off, so nothing is charged until it is switched on.</small>`}
      <div class="own-actions">${see}${p && ["waiting", "failed"].includes(a.state) ? `<button type="button" class="rf-btn" data-act="own-ad-cancel" data-id="${p.id}" data-busy="Cancelling…">Cancel ad</button>` : ""}</div>`;
  } else if (a.kind === "recommend" && p) {
    // The post Gemini picked from the last 5, shown as it looks, with one button to make it the ad.
    const slot = ["portrait", "square", "slide1", "landscape"].find((s) => p.images[s]);
    const caption = (p.plan.instagram?.caption || p.plan.facebook?.caption || "").trim();
    body = `<b>${a.by === "gemini" ? "Gemini recommends this post for the next ad" : "Best post for the next ad"}</b>
      <div class="ad-pick">${slot ? `<img src="${ownImg(p, slot)}" alt="${esc(p.title)}">` : ""}<div><b>${esc(p.title)}</b>${caption ? `<p class="ig-cap clamp">${esc(caption)}</p>` : ""}</div></div>
      <small>${a.by === "gemini" ? "Why: " : ""}${esc(a.reason)}</small><small>${esc(money)}, Learn more button.</small>
      <div class="own-actions">${see}<button type="button" class="rf-btn dark" data-act="own-ad-approve" data-id="${p.id}" data-busy="Starting…">Ad post</button></div>`;
  } else if (a.kind === "collecting") {
    // Progress to the next pick: one dot per post since the last ad.
    body = `<b>Next ad</b><span class="ad-dots" aria-label="${a.count} of ${a.round} posts">${Array.from({ length: a.round }, (_, i) => `<i class="${i < a.count ? "on" : ""}"></i>`).join("")}</span><small>${esc(a.reason)}</small>`;
  } else {
    body = `<b>Next ad</b><small>${esc(a.reason)}</small>`;
  }
  const tips = (a.tips || []).map((t) => `<li>${esc(t)}</li>`).join("");
  return `<section class="ag-card own-plan">${body}${tips ? `<ul class="own-tips">${tips}</ul>` : ""}</section>`;
}
// A ZIP of images (as sir's designer sends them) is opened in the browser: the PNG and JPEG files inside are used,
// anything else (folders, __MACOSX, notes) is skipped. Reads the ZIP's central directory, so sizes are always known.
const linkedinSoon = () => { const l = S.growth.linkedin || {};
  return l.connected && !l.renews && new Date(l.until) - Date.now() < 7 * 86400000
    ? `<p class="blocked">LinkedIn's connection runs out on ${esc(contentTime(l.until))}. A page admin clicks Reconnect in Agent settings (gear), or LinkedIn posts will stop.</p>` : ""; };
async function ownUnzip(zip) {
  const buf = new Uint8Array(await zip.arrayBuffer()), view = new DataView(buf.buffer);
  let end = buf.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error(`${zip.name} is not a ZIP file that can be opened.`);
  const out = [];
  for (let i = 0, at = view.getUint32(end + 16, true); i < view.getUint16(end + 10, true); i++) {
    if (view.getUint32(at, true) !== 0x02014b50) break;
    const method = view.getUint16(at + 10, true), size = view.getUint32(at + 20, true), nameLen = view.getUint16(at + 28, true);
    const extra = view.getUint16(at + 30, true), note = view.getUint16(at + 32, true), local = view.getUint32(at + 42, true);
    const name = new TextDecoder().decode(buf.subarray(at + 46, at + 46 + nameLen));
    at += 46 + nameLen + extra + note;
    const base = name.split("/").pop(), type = /\.png$/i.test(base) ? "image/png" : /\.jpe?g$/i.test(base) ? "image/jpeg" : "";
    if (!type || base.startsWith(".") || name.includes("__MACOSX")) continue;
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true), data = buf.subarray(start, start + size);
    if (method !== 0 && method !== 8) throw new Error(`${base} in the ZIP uses a compression this browser cannot open. Extract the ZIP and upload the images.`);
    const bytes = method === 0 ? data : await new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer();
    out.push(new File([bytes], base, { type }));
  }
  if (!out.length) throw new Error(`No PNG or JPEG images were found in ${zip.name}.`);
  return out;
}
async function ownCreate(chosen) {
  const service = S.feedTarget && S.feedTarget !== "all" ? S.feedTarget : SERVICES[0].id;
  const date = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);  // today (IST), for the title only
  const files = [];
  for (const file of chosen) {
    if (!/zip/.test(file.type) && !/\.zip$/i.test(file.name)) { files.push(file); continue; }
    try { files.push(...await ownUnzip(file)); } catch (err) { notice(err.message, true); return; }
  }
  const picked = [];
  for (const file of files) {
    if (!["image/png", "image/jpeg"].includes(file.type)) { notice(`${file.name} is not a PNG or JPEG image.`, true); return; }
    const bitmap = await createImageBitmap(file);
    picked.push({ file, slot: ownShape(bitmap.width, bitmap.height) });
  }
  // Several images of one shape make a carousel, in the order of their file names (01, 02, …).
  const shapes = new Set(picked.map((x) => x.slot));
  if (picked.length > 1 && shapes.size === 1 && !shapes.has("story")) {
    if (picked.length > OWN_MAX_SLIDES) { notice(`A carousel takes at most ${OWN_MAX_SLIDES} images; you chose ${picked.length}.`, true); return; }
    picked.sort((a, b) => a.file.name.localeCompare(b.file.name, undefined, { numeric: true, sensitivity: "base" }));
    picked.forEach((x, n) => { x.slot = `slide${n + 1}`; });
  } else {
    const twice = picked.map((x) => x.slot).find((slot, i, all) => all.indexOf(slot) !== i);
    if (twice) { notice(`Two images have the same shape (${OWN_SLOTS.find(([s]) => s === twice)[1]}). For a single post upload one of each shape; for a carousel upload 2–${OWN_MAX_SLIDES} images that all have the same shape.`, true); return; }
  }
  await run(async () => {
    let post = await api("/api/growth/own-posts", { method: "POST", body: JSON.stringify({ service }) });
    S.ownCur = post.id;
    for (const { file, slot } of picked) post = await api(`/api/growth/own-posts/${post.id}/image/${slot}`, { method: "POST", headers: { "Content-Type": file.type }, body: file });
    post = await api(`/api/growth/own-posts/${post.id}`, { method: "PUT", body: JSON.stringify({ revision: post.revision, title: `Post uploaded ${date}`, link: OWN_LINK,
      plan: ownPlanFor(new Set(picked.map((x) => x.slot)), post.plan), ad: { on: false, budget: 1500, days: 5, countries: "worldwide" } }) });  // paid ads start later: switch on: true when told
    // If Gemini fails, the post stays with a "Write captions" button.
    await api(`/api/growth/own-posts/${post.id}/captions`, { method: "POST", body: JSON.stringify({ revision: post.revision, note: "" }) });
    // Gemini picks the day and time; if it fails now, the worker tries again within 30 minutes.
    await api("/api/growth/own-posts/schedule", { method: "POST", body: "{}" }).catch(() => {});
  }, "Post added. Review it, then approve.").catch(() => {});
}
// Captions fold away; on a draft they can be edited and saved, or written again by Gemini (with an optional wish).
function ownCaptions(p) {
  const rows = [["instagram", "Instagram"], ["facebook", "Facebook"], ["linkedin", "LinkedIn"], ["x", "X (Twitter)"]].filter(([id]) => p.plan[id]?.on);
  if (!rows.length || p.state !== "draft" || S.ownCapsOpen !== p.id) return "";
  return `<div class="own-caps-edit" data-caps="${p.id}">
    ${rows.map(([id, l]) => `<label><small>${PLAT_ICON[id]}${l}${id === "x" ? " · up to 280 characters" : id === "linkedin" ? " · up to 3,000 characters" : ""}</small><textarea rows="${id === "x" ? 3 : 7}" data-cap="${id}">${esc(p.plan[id].caption)}</textarea></label>`).join("")}
    <div class="own-actions"><button type="button" class="rf-btn" data-act="own-caps-toggle" data-id="${p.id}">Cancel</button><button type="button" class="rf-btn dark" data-act="own-cap-save" data-id="${p.id}" data-busy="Saving…">Save captions</button></div>
    <label class="own-rewrite"><small>Or let Gemini rewrite them</small><span><input type="text" maxlength="300" data-cap-note="${p.id}" placeholder="What to change, e.g. shorter"><button type="button" class="rf-btn" data-act="own-captions" data-id="${p.id}" data-busy="Writing…">Rewrite</button></span></label></div>`;
}
// The post's date and time; on a draft an Edit button beside it turns it into date and time boxes (IST) with Save / Cancel.
function ownWhen(p) {
  const movable = p.state === "draft" || (p.state === "approved" && !OWN_PLATFORMS.some(([id]) => p.results[id]?.state));
  if (!movable || S.ownWhenOpen !== p.id) {
    const at = p.scheduled_at ? new Date(p.scheduled_at) : null, ist = { timeZone: "Asia/Kolkata" };
    const day = at ? at.toLocaleDateString("en-GB", { ...ist, weekday: "long", day: "numeric", month: "long" }) : p.state === "draft" ? "Gemini is choosing the day…" : "No time set";
    const time = at ? `${at.toLocaleTimeString("en-US", { ...ist, hour: "numeric", minute: "2-digit" })} IST` : "";
    const cal = `<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="15.5" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>`;
    const chev = movable ? `<svg class="own-chev" aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>` : "";
    return `<button type="button" class="own-when-row" data-act="own-when-edit" data-id="${p.id}" ${movable ? 'aria-label="Change date and time"' : "disabled"}>${cal}<span><b>${esc(day)}</b>${time ? `<small>${esc(time)}</small>` : ""}</span>${chev}</button>`;
  }
  const [d, t] = istParts(p.scheduled_at);
  return `<div class="own-when-form"><label>Date<input type="date" data-when-date="${p.id}" value="${esc(d)}"></label><label>Time (IST)<input type="time" data-when-time="${p.id}" value="${esc(t)}"></label>
    <div class="own-when-btns"><button type="button" class="rf-btn" data-act="own-when-cancel" data-id="${p.id}">Cancel</button><button type="button" class="rf-btn dark" data-act="own-when-save" data-id="${p.id}" data-busy="Saving…">Save</button></div></div>`;
}
const ownWhere = (p) => [p.plan.facebook?.on && "Facebook", p.plan.instagram?.on && "Instagram", (p.plan.instagram_story?.on || p.plan.facebook_story?.on) && "stories", p.plan.x?.on && "X", p.plan.linkedin?.on && "LinkedIn"].filter(Boolean).join(", ");
// One image shown large, as the post will look (tap it for full size); buttons below switch to the post's other sizes.
const OWN_VIEW = { portrait: "Feed 4:5 · Facebook, Instagram", square: "Square", story: "Story 9:16", landscape: "X · wide" };
const ownShown = (p) => { const have = ["portrait", "square", "landscape", "story"].filter((s) => p.images[s]);
  return have.includes((S.ownView || {})[p.id]) ? S.ownView[p.id] : have[0]; };
// The caption under the image, as the platform shows it: Instagram's for the feed images, X's for the wide one, none for a story.
function ownIgCaption(p) {
  const shown = ownShown(p), x = shown === "landscape" && p.plan.x?.on;
  if (shown === "story") return `<p class="ig-cap ig-story">Story: the image only, no caption.</p>`;
  const text = (x ? p.plan.x.caption : p.plan.instagram?.on ? p.plan.instagram.caption : p.plan.facebook?.caption) || "";
  if (!text.trim()) return `<p class="ig-cap ig-story">No caption yet.</p>`;
  const full = (S.ownFull || {})[p.id], long = text.length > 140 || text.split("\n").length > 3;
  return `<p class="ig-cap${full || !long ? "" : " clamp"}"><b>voxel1</b> ${esc(text)}</p>${long ? `<button type="button" class="ig-more" data-act="own-more" data-id="${p.id}">${full ? "less" : "more"}</button>` : ""}`;
}
function ownBig(p, x) {
  const have = ["portrait", "square", "landscape", "story"].filter((s) => p.images[s]);
  if (!have.length) return "";
  const shown = ownShown(p);
  const big = `<figure class="own-big"><a href="${ownImg(p, shown)}" target="_blank" rel="noopener" title="Open full size"><img src="${ownImg(p, shown)}" alt="${esc(OWN_VIEW[shown])} image"></a>${x(shown, `the ${OWN_VIEW[shown]} image`)}</figure>`;
  const sizes = have.length < 2 ? "" : `<div class="own-sizes" role="group" aria-label="Image sizes">${have.map((s) => `<button type="button" data-act="own-view" data-id="${p.id}" data-slot="${s}" aria-pressed="${s === shown}"><img src="${ownImg(p, s)}" alt="">${esc(OWN_VIEW[s].split(" · ")[0])}</button>`).join("")}</div>`;
  return big + sizes;
}
// Platform logos (simplified marks in each brand's colour) for captions and image tabs.
const PLAT_ICON = {
  instagram: `<svg class="plat-ic" viewBox="0 0 24 24" aria-hidden="true"><defs><linearGradient id="ig-grad" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#FEDA75"/><stop offset=".35" stop-color="#FA7E1E"/><stop offset=".6" stop-color="#D62976"/><stop offset=".85" stop-color="#962FBF"/><stop offset="1" stop-color="#4F5BD5"/></linearGradient></defs><rect width="24" height="24" rx="6" fill="url(#ig-grad)"/><rect x="5.5" y="5.5" width="13" height="13" rx="4" fill="none" stroke="#fff" stroke-width="1.8"/><circle cx="12" cy="12" r="3.1" fill="none" stroke="#fff" stroke-width="1.8"/><circle cx="16.1" cy="7.9" r="1" fill="#fff"/></svg>`,
  facebook: `<svg class="plat-ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="12" fill="#1877F2"/><path d="M13.4 24v-8.6h2.9l.4-3.4h-3.3V9.9c0-1 .3-1.6 1.7-1.6h1.8V5.3c-.3 0-1.4-.1-2.6-.1-2.6 0-4.3 1.6-4.3 4.4V12H7.1v3.4H10V24z" fill="#fff"/></svg>`,
  linkedin: `<svg class="plat-ic" viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="5" fill="#0A66C2"/><path d="M6.2 9.4h2.6v8.4H6.2zM7.5 5.3a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3zM10.5 9.4H13v1.2c.4-.7 1.3-1.4 2.7-1.4 2.8 0 3.3 1.8 3.3 4.2v4.4h-2.6V14c0-.9 0-2.1-1.3-2.1s-1.5 1-1.5 2v3.9h-2.6z" fill="#fff"/></svg>`,
  x: `<svg class="plat-ic" viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="5" fill="#000"/><path d="M6.2 5.8h3.6l3 4.2 3.6-4.2h1.6l-4.5 5.2 5 7.2h-3.6l-3.3-4.6-3.9 4.6H6.1l4.9-5.6z" fill="#fff"/></svg>`,
};
const PLAT_COLOR = { instagram: "#C13584", facebook: "#1877F2", linkedin: "#0A66C2", x: "#000" };
const OWN_RATIOS = [["portrait", "4:5", 4, 5], ["square", "1:1", 1, 1], ["landscape", "16:9", 16, 9]];
// To review shows one post at a time; Reject, Edit and Approve stay pinned at the bottom.
// After a decision the post leaves the list and the next one waiting takes its place.
function ownReview(list) {
  const at = ownAt(list), p = list[at], missing = OWN_PLATFORMS.some(([id]) => p.plan[id]?.on && "caption" in p.plan[id] && !p.plan[id].caption.trim());
  const editing = S.ownCapsOpen === p.id, moving = S.ownWhenOpen === p.id;
  return `${ownCard(p, true)}
    <div class="own-dock" role="toolbar" aria-label="Decide on this post">
      <span class="own-dock-count">${at + 1} of ${list.length}</span>
      ${S.ownDeleting === p.id && !editing && !moving ? `<label class="own-why"><span>Why reject it? You can rework it later from Rejected.</span><input type="text" maxlength="500" data-reject-note="${p.id}" placeholder="e.g. Wrong tone, image too busy"></label>` : ""}
      <div class="own-dock-btns${editing || moving || S.ownDeleting === p.id ? " two" : ""}">${S.ownDeleting === p.id && !editing && !moving ? `
        <button type="button" class="own-dock-btn" data-act="own-reject-cancel" data-id="${p.id}"><span>Cancel</span></button>
        <button type="button" class="own-dock-btn reject confirm" data-act="own-delete" data-id="${p.id}" data-busy="Rejecting…"><span>Reject</span></button>` : moving && !editing ? `
        <button type="button" class="own-dock-btn" data-act="own-when-cancel" data-id="${p.id}"><span>Cancel</span></button>
        <button type="button" class="own-dock-btn approve" data-act="own-when-save" data-id="${p.id}" data-busy="Saving…"><span>Save date</span></button>` : editing ? `
        <button type="button" class="own-dock-btn" data-act="own-caps-toggle" data-id="${p.id}"><span>Cancel</span></button>
        <button type="button" class="own-dock-btn approve" data-act="own-cap-save" data-id="${p.id}" data-busy="Saving…"><span>Save captions</span></button>` : `
        ${S.ownDeleting === p.id ? "" : `<button type="button" class="own-dock-btn reject" data-act="own-delete" data-id="${p.id}"><span>Reject</span></button>
        <button type="button" class="own-dock-btn edit" data-act="${missing ? "own-captions" : "own-caps-toggle"}" data-id="${p.id}" data-busy="Writing…"><span>${missing ? "Write" : "Edit"}</span></button>
        <button type="button" class="own-dock-btn approve" data-act="own-approve" data-id="${p.id}" data-busy="Approving…"><span>Approve</span></button>`}`}
      </div>
    </div>`;
}
function ownCard(p, docked = false) {
  const [label, cls] = ownState(p), started = OWN_PLATFORMS.some(([id]) => p.results[id]?.state);
  const slides = ownSlides(p);
  // On a draft each image has a ✕ to take a wrongly uploaded one off.
  const x = (slot, label) => p.state === "draft" ? `<button type="button" class="own-x" data-act="own-img-x" data-id="${p.id}" data-slot="${slot}" data-busy="…" aria-label="Remove ${esc(label)}" title="Remove ${esc(label)}">✕</button>` : "";
  // A carousel shows its slides in a strip you swipe (or scroll) through, numbered like Instagram's dots.
  const pics = slides.length ? `<div class="own-slides" tabindex="0" aria-label="Carousel, ${slides.length} slides">${slides.map((s, n) => `<figure><img src="${ownImg(p, s)}" alt="Slide ${n + 1} of ${slides.length}" loading="lazy"><figcaption>${n + 1}/${slides.length}</figcaption>${x(s, `slide ${n + 1}`)}</figure>`).join("")}</div>`
    : ownBig(p, x);
  const missing = p.state === "draft" && OWN_PLATFORMS.some(([id]) => p.plan[id]?.on && "caption" in p.plan[id] && !p.plan[id].caption.trim());
  const actions = p.state === "draft"
    ? `${missing ? `<button type="button" class="rf-btn" data-act="own-captions" data-id="${p.id}" data-busy="Writing…">Write captions</button>` : ""}<button type="button" class="rf-btn" data-act="own-delete" data-id="${p.id}" data-busy="Removing…">${S.ownDeleting === p.id ? "Tap again to reject" : "Reject"}</button><button type="button" class="rf-btn dark" data-act="own-approve" data-id="${p.id}" data-busy="Approving…">Approve</button>`
    : p.state === "approved" && !started ? `<button type="button" class="rf-btn" data-act="own-unapprove" data-id="${p.id}" data-busy="Undoing…">Undo approval</button>` : "";
  const who = (AGENTS[p.service]?.[2] || "Voxel1").replace(/^Voxel1 /, "");
  // The three image shapes used across the market, as small proportion icons: tap one to check that image.
  // A carousel counts as the shape of its slides; a shape with no image yet shows greyed out.
  const slideShape = slides.length && p.images[slides[0]] ? ownShape(p.images[slides[0]].width, p.images[slides[0]].height) : "";
  const shapes = OWN_RATIOS.map(([slot, label, w, h]) => ({ slot, label, w, h, carousel: !p.images[slot] && slideShape === slot, has: Boolean(p.images[slot]) || slideShape === slot }));
  const picked = shapes.find((x) => x.has && x.slot === (S.ownPlat || {})[p.id]) || shapes.find((x) => x.has);
  const carouselHere = Boolean(picked?.carousel);
  const media = !picked ? "" : carouselHere ? pics : `<figure class="own-big"><img src="${ownImg(p, picked.slot)}" alt="${picked.label} image">${x(picked.slot, "this image")}</figure>`;
  const tabs = `<div class="own-ratios" role="group" aria-label="Image shape">${shapes.map((x) => `<button type="button" data-act="own-plat" data-id="${p.id}" data-plat="${x.slot}" aria-pressed="${x === picked}" ${x.has ? "" : "disabled"} title="${x.label}${x.has ? "" : " · no image yet"}"><i style="width:${Math.round(18 * x.w / Math.max(x.w, x.h))}px;height:${Math.round(18 * x.h / Math.max(x.w, x.h))}px"></i>${x.label}</button>`).join("")}</div>`;
  // Every platform's caption, open, one after another; platforms with the same text share one block.
  const plats = [["instagram", "Instagram"], ["facebook", "Facebook"], ["linkedin", "LinkedIn"], ["x", "X (Twitter)"]].filter(([id]) => p.plan[id]?.on);
  const same = [];
  plats.forEach(([id, l]) => { const text = (p.plan[id].caption || "").trim(), b = same.find((c) => c.text === text); b ? b.plats.push([id, l]) : same.push({ text, plats: [[id, l]] }); });
  // Closed (the default): the first caption, three lines, and Read more; open: every caption in full.
  const full = Boolean((S.ownFull || {})[p.id]), first = same[0]?.text || "";
  const more = same.length > 1 || first.length > 160 || first.split("\n").length > 3;
  const shown = full || !more ? same : same.slice(0, 1);
  const cap = shown.map((c, i) => `<div class="own-capline${!full && more && i === 0 ? " short" : ""}" style="--plat:${c.plats.length > 1 ? "#000" : PLAT_COLOR[c.plats[0][0]]}"><small>${c.plats.map(([id]) => PLAT_ICON[id]).join("")}<span>${c.plats.map(([, l]) => l).join(" · ")}</span></small>${c.text ? `<p class="ig-cap">${esc(!full && more && i === 0 ? c.text.replace(/\s*\n\s*/g, " ") : c.text)}</p>` : `<p class="ig-cap ig-story">No caption yet.</p>`}</div>`).join("") + (more ? `<button type="button" class="own-readmore" data-act="own-more" data-id="${p.id}" aria-expanded="${full}">${full ? "Show less" : same.length > 1 ? `Read more · ${same.length} captions` : "Read more"}</button>` : "");
  return `<section class="ag-card own-card"><header class="ig-head"><b>${esc(who)}</b>${tabs}</header>
    <div class="own-pics${carouselHere ? " is-carousel" : ""}">${media || `<span class="own-noimg">No image</span>`}</div>
    <div class="own-caphead"><span>Captions</span>${p.state === "draft" ? `<button type="button" class="own-capedit" data-act="own-caps-toggle" data-id="${p.id}">${S.ownCapsOpen === p.id ? "Cancel" : "Edit"}</button>` : ""}</div>
    ${S.ownCapsOpen === p.id && p.state === "draft" ? ownCaptions(p) : `<div class="ig-text">${cap}</div>`}
    <div class="own-sum${S.ownWhenOpen === p.id ? " editing" : ""}">${ownWhen(p)}</div>${cls === "failed" || label === "Publishing…" ? `<span class="rf-pill ${cls}">${esc(label)}</span>` : ""}
    ${(() => { const why = String(S.growth.post_schedule?.[p.id] || ""); return why && !/could not|failed|error|unavailable/i.test(why) ? `<small class="own-why">Why this time: ${esc(why)}</small>` : ""; })()}
    ${p.ad?.on ? `<small class="st-note">Ad with Learn more button</small>` : ""}
    ${p.state === "draft" || !started ? "" : OWN_PLATFORMS.map(([id, l]) => ownResult(p, id, l)).join("") + ownAd(p)}
    ${actions && !docked ? `<div class="own-actions">${actions}</div>` : ""}</section>`;
}
const OWN_TABS = [["review", "To review"], ["approved", "Approved"], ["published", "Published"], ["rejected", "Rejected"]];
// The open tab's own posts. One is shown at a time, with left / right arrows, like the agent's posts.
const ownList = () => { const target = S.feedTarget || "all", tab = OWN_TABS.some(([id]) => id === S.feedTab) ? S.feedTab : "review";
  const list = (S.growth.own_posts || []).filter((p) => (target === "all" || p.service === target) && (subOf() !== "ads" || p.ad?.on) && ownTab(p) === tab);
  // To review and Approved: the soonest post first (a post still waiting for its day comes last). Published: the latest first.
  const at = (p) => p.scheduled_at || "9999";
  return tab === "published" ? list : list.sort((a, b) => at(a).localeCompare(at(b))); };
function ownAt(list) {
  let at = list.findIndex((p) => p.id === S.ownCur);
  if (at < 0) at = Math.min(S.ownIdx || 0, list.length - 1);
  S.ownCur = list[at].id; S.ownIdx = at;
  return at;
}
const ownStep = (list, at) => list.length < 2 ? "" : feedNav(list, at).replaceAll('data-act="feed-move"', 'data-act="own-move"').replace('class="rf-step"', 'class="rf-step own-step"');
const ownTab = (p) => p.state === "draft" ? "review" : p.state === "done" ? "published" : p.state === "rejected" ? "rejected" : "approved";
// Published is about results, not the post: totals per product, then each post as a small row with its numbers.
// Reach = people reached (views where a platform gives no reach); interactions = likes, comments, shares, saves, clicks.
const OWN_ACTS = [["likes", "likes"], ["comments", "comments"], ["shares", "shares"], ["saves", "saves"], ["clicks", "link clicks"], ["replies", "replies"]];
const PUB_NAME = { instagram: "Instagram", facebook: "Facebook", linkedin: "LinkedIn", x: "X" };
const int = (v) => Number.isInteger(v);
function ownNums(n) {
  if (!n || !Object.keys(n).some((k) => k === "reached" || k === "views" || OWN_ACTS.some(([a]) => a === k))) return null;
  return { reach: int(n.reached) ? n.reached : int(n.views) ? n.views : 0, acts: OWN_ACTS.reduce((t, [k]) => t + (int(n[k]) ? n[k] : 0), 0) };
}
function ownPostNums(p) {
  let out = null;
  Object.keys(PUB_NAME).forEach((id) => { const x = ownNums(p.stats?.[id]); if (x) out = { reach: (out?.reach || 0) + x.reach, acts: (out?.acts || 0) + x.acts }; });
  return out;
}
const fmtN = (n) => n == null ? "–" : n >= 10000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1).replace(/\.0$/, "")}k` : n.toLocaleString("en-US");
const productName = (s) => (AGENTS[s]?.[2] || "Voxel1").replace(/^Voxel1 /, "");
function ownPublished(list) {
  const by = {};
  list.forEach((p) => { const b = by[p.service] ||= { posts: 0, reach: 0, acts: 0 }, n = ownPostNums(p); b.posts++; if (n) { b.reach += n.reach; b.acts += n.acts; } });
  const products = Object.entries(by).sort((a, b) => b[1].reach - a[1].reach);
  const stamps = list.flatMap((p) => Object.values(p.stats || {}).map((n) => n?.at)).filter(Boolean).sort();
  const head = (first) => `<div class="pub-head${first === "Post" ? " posts" : ""}"><span>${first}</span><span>Reach</span><span>Interactions</span></div>`;
  const posts = [...list].sort((a, b) => (byOffering() ? productName(a.service).localeCompare(productName(b.service)) : 0) || (b.scheduled_at || "").localeCompare(a.scheduled_at || ""));
  return `<section class="pub">
    <h2 class="pub-title">By product</h2>
    ${head("Product")}
    ${products.map(([sv, b]) => `<div class="pub-prod"><span><b>${esc(productName(sv))}</b><small>${b.posts} ${b.posts === 1 ? "post" : "posts"}</small></span><span class="n">${fmtN(b.reach)}</span><span class="n">${fmtN(b.acts)}</span></div>`).join("")}
    ${stamps.length ? `<p class="pub-note">Numbers updated ${esc(ago(stamps[stamps.length - 1]))}</p>` : ""}
    <h2 class="pub-title">Posts</h2>${ownSortRow()}
    ${head("Post")}
    ${posts.map(ownPubRow).join("")}
  </section>`;
}
function ownPubRow(p) {
  const slot = ["square", "portrait", "slide1", "landscape", "story"].find((x) => p.images[x]);
  const n = ownPostNums(p), open = S.ownPubOpen === p.id;
  const plats = Object.keys(PUB_NAME).filter((id) => p.plan[id]?.on);
  const trouble = OWN_PLATFORMS.some(([id]) => p.plan[id]?.on && ["failed", "uncertain"].includes(p.results[id]?.state));
  const day = p.scheduled_at ? new Date(p.scheduled_at).toLocaleDateString("en-GB", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" }) : "";
  const detail = !open ? "" : `<div class="pub-post done">${ownCard(p)}</div><div class="pub-detail">${plats.map((id) => {
      const r = p.results[id] || {}, st = p.stats?.[id], x = ownNums(st);
      const parts = OWN_ACTS.filter(([k]) => int(st?.[k]) && st[k]).map(([k, l]) => `${fmtN(st[k])} ${st[k] === 1 ? l.replace(/ies$/, "y").replace(/s$/, "") : l}`).join(" · ");
      const name = r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${PUB_NAME[id]} ↗</a>` : PUB_NAME[id];
      return `<div class="pub-plat"><span>${PLAT_ICON[id] || ""}<span><b>${name}</b><small>${["failed", "uncertain"].includes(r.state) ? `<em>${esc(r.error || "Not posted")}</em>` : parts || (st?.error ? `<em>Last check failed</em>` : "No numbers yet")}</small></span></span><span class="n">${x ? fmtN(x.reach) : "–"}</span><span class="n">${x ? fmtN(x.acts) : "–"}</span></div>`;
    }).join("")}${OWN_PLATFORMS.filter(([id]) => ["failed", "uncertain"].includes(p.results[id]?.state)).map(([id, l]) => ownResult(p, id, l)).join("")}</div>`;
  return `<div class="pub-item${open ? " open" : ""}"><button type="button" class="pub-row" data-act="own-pub-open" data-id="${p.id}" aria-expanded="${open}">
      ${slot ? `<img src="${ownImg(p, slot)}" alt="" loading="lazy">` : `<i class="pub-noimg"></i>`}
      <span class="pub-main"><b>${esc(p.title || "Post")}</b><small>${esc(productName(p.service))}</small><small class="pub-meta"><span class="pub-icons">${plats.map((id) => PLAT_ICON[id] || "").join("")}</span>${esc(day)}${trouble ? ` · <em>Needs attention</em>` : ""}</small></span>
      <span class="n">${n ? fmtN(n.reach) : "–"}</span><span class="n">${n ? fmtN(n.acts) : "–"}</span>
    </button>${detail}</div>`;
}
// Approved is about what goes out when: the posts in order, grouped by day, each a small row (thumbnail, title,
// product, platforms, time). Tap one to change its date or take the approval back.
// Approved, Published and Rejected can be sorted by date or by offering (sir, 26 Nov).
const ownSortRow = () => `<div class="own-sort" role="group" aria-label="Sort"><span>Sort by</span>${[["date", "Date"], ["offering", "Offering"]].map(([v, l]) =>
  `<button type="button" data-act="own-sort" data-sort="${v}" aria-pressed="${(S.ownSort || "date") === v}">${l}</button>`).join("")}</div>`;
const byOffering = () => S.ownSort === "offering";
function ownGrouped(list, dayOf, row, newestFirst = false) {
  const ist = { timeZone: "Asia/Kolkata" };
  const today = new Date().toLocaleDateString("en-CA", ist), tomorrow = new Date(Date.now() + 86400000).toLocaleDateString("en-CA", ist), yesterday = new Date(Date.now() - 86400000).toLocaleDateString("en-CA", ist);
  const dayKey = (p) => dayOf(p) ? new Date(dayOf(p)).toLocaleDateString("en-CA", ist) : "";
  const dayLabel = (k) => { if (!k) return "No date"; const d = new Date(`${k}T12:00:00+05:30`).toLocaleDateString("en-GB", { ...ist, weekday: "long", day: "numeric", month: "long" });
    return k === today ? `Today · ${d}` : k === tomorrow ? `Tomorrow · ${d}` : k === yesterday ? `Yesterday · ${d}` : d; };
  const t = (p) => dayOf(p) || "9999";
  const sorted = [...list].sort((a, b) => (byOffering() ? productName(a.service).localeCompare(productName(b.service)) : 0) || (newestFirst ? t(b).localeCompare(t(a)) : t(a).localeCompare(t(b))));
  let last = null;
  return sorted.map((p) => { const k = byOffering() ? productName(p.service) : dayLabel(dayKey(p)); const head = k !== last ? `<h2 class="pub-title">${esc(k)}</h2>` : ""; last = k; return head + row(p); }).join("");
}
function ownRejected(list) {
  return `<section class="pub appr">${ownSortRow()}${ownGrouped(list, (p) => p.updated_at, ownRejRow, true)}</section>`;
}
function ownRejRow(p) {
  const slot = ["square", "portrait", "slide1", "landscape", "story"].find((x) => p.images[x]);
  const plats = Object.keys(PUB_NAME).filter((id) => p.plan[id]?.on), open = S.ownRejOpen === p.id;
  const why = (p.reject_note || "").trim();
  const detail = !open ? "" : `<div class="pub-post rej">${ownCard(p)}</div><div class="rej-detail">
      <p class="rej-why-full"><b>Why it was rejected</b>${why ? esc(why) : "No reason was given."}</p>
      <div class="rej-btns"><button type="button" class="rf-btn" data-act="own-purge" data-id="${p.id}" data-busy="Deleting…">${S.ownPurge === p.id ? "Yes, delete it" : "Delete for good"}</button>
      <button type="button" class="rf-btn dark" data-act="own-restore" data-id="${p.id}" data-busy="Moving…">Back to To review</button></div>
    </div>`;
  return `<div class="pub-item${open ? " open" : ""}"><button type="button" class="pub-row appr-row" data-act="own-rej-open" data-id="${p.id}" aria-expanded="${open}">
      ${slot ? `<img src="${ownImg(p, slot)}" alt="" loading="lazy">` : `<i class="pub-noimg"></i>`}
      <span class="pub-main"><b>${esc(p.title || "Post")}</b><small>${esc(productName(p.service))}</small><small class="rej-why">${why ? esc(why) : "No reason given"}</small></span>
      <span class="appr-time"><span class="pub-icons">${plats.map((id) => PLAT_ICON[id] || "").join("")}</span></span>
    </button>${detail}</div>`;
}
function ownApproved(list) {
  return `<section class="pub appr">${ownSortRow()}${ownGrouped(list, (p) => p.scheduled_at, ownApprRow)}</section>`;
}
function ownApprRow(p) {
  const slot = ["square", "portrait", "slide1", "landscape", "story"].find((x) => p.images[x]);
  const plats = Object.keys(PUB_NAME).filter((id) => p.plan[id]?.on), open = S.ownApprOpen === p.id;
  const [label, cls] = ownState(p), started = OWN_PLATFORMS.some(([id]) => p.results[id]?.state);
  const time = p.scheduled_at ? new Date(p.scheduled_at).toLocaleTimeString("en-US", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" }) : "–";
  const note = cls === "failed" ? `<em>Needs attention</em>` : label === "Publishing…" ? "Publishing…" : "";
  // Tapping the row opens the whole post: big image (tap for full screen), shapes, captions, date, Undo approval.
  const detail = !open ? "" : `<div class="pub-post">${ownCard(p)}</div>`;
  return `<div class="pub-item${open ? " open" : ""}"><button type="button" class="pub-row appr-row" data-act="own-appr-open" data-id="${p.id}" aria-expanded="${open}">
      ${slot ? `<img src="${ownImg(p, slot)}" alt="" loading="lazy">` : `<i class="pub-noimg"></i>`}
      <span class="pub-main"><b>${esc(p.title || "Post")}</b><small>${esc(productName(p.service))}</small><small class="pub-meta"><span class="pub-icons">${plats.map((id) => PLAT_ICON[id] || "").join("")}</span>${note}</small></span>
      <span class="appr-time"><b>${esc(time)}</b><small>IST</small></span>
    </button>${detail}</div>`;
}
function ownFeed() {
  // The original Growth Engine layout (V1 menu, Agent settings, offering, tabs, footer), holding posts made from our own images.
  const target = S.feedTarget || "all", tab = OWN_TABS.some(([id]) => id === S.feedTab) ? S.feedTab : "review";
  const pool = (S.growth.own_posts || []).filter((p) => (target === "all" || p.service === target) && (subOf() !== "ads" || p.ad?.on));
  const list = ownList(), approved = pool.filter((p) => p.state === "approved");
  const next = approved.map((p) => p.scheduled_at).filter(Boolean).sort()[0];
  const on = SERVICES.filter((s) => S.growth.content_rhythm?.agents?.[s.id]?.auto_publish && (target === "all" || target === s.id));
  return `<div class="rf">
    <header class="rf-top"><nav class="own-seg" aria-label="Post status">${OWN_TABS.map(([id, label]) => { const n = pool.filter((p) => ownTab(p) === id).length;
      return `<button type="button" data-act="feed-tab" data-tab="${id}" aria-pressed="${tab === id}">${label}${n ? `<span class="${id === "review" ? "hot" : ""}">${n}</span>` : ""}</button>`; }).join("")}</nav></header>
    ${tab === "approved" && approved.length && !on.length ? `<p class="own-note">Auto-publish is off, so these won't go out on their own. Switch it on in Agent settings (☰ menu).</p>` : ""}
    <div class="rf-main own-main">${linkedinSoon()}
      ${list.length ? (tab === "review" ? ownReview(list) : tab === "published" ? ownPublished(list) : tab === "rejected" ? ownRejected(list) : ownApproved(list)) : `<div class="rf-empty"><b>${{ review: "Nothing to review", approved: "Nothing approved yet", published: "Nothing published yet", rejected: "Nothing rejected" }[tab]}</b><span>${tab === "review" ? "Tap + at the top to add a post." : tab === "approved" ? "Approved posts wait here until their date and time." : tab === "rejected" ? "Posts you reject are kept here, with the reason, so you can rework them." : "Published posts appear here with their links."}</span></div>`}${ownAdPlan()}</div>
    </div>`;
}
async function ownAct(d) {
  const p = d.id ? ownPost(d.id) : null, body = (extra = {}) => JSON.stringify({ revision: p.revision, ...extra });
  switch (d.act) {
    case "own-appr-open": S.ownApprOpen = S.ownApprOpen === p.id ? null : p.id; S.ownWhenOpen = null; render(); return;
    case "own-pub-open": S.ownPubOpen = S.ownPubOpen === p.id ? null : p.id; render(); return;
    case "own-plat": S.ownPlat = { ...(S.ownPlat || {}), [p.id]: d.plat }; render(); return;
    case "own-caps-toggle": S.ownCapsOpen = S.ownCapsOpen === p.id ? null : p.id; S.ownWhenOpen = null; render(); return;
    case "own-more": S.ownFull = { ...(S.ownFull || {}), [p.id]: !(S.ownFull || {})[p.id] }; render(); return;
    case "own-view": S.ownView = { ...(S.ownView || {}), [p.id]: d.slot }; render(); return;
    case "own-ad-see": {
      // Open the tab that holds the post and show it.
      S.feedTab = ownTab(p); S.feedTarget = "all"; S.ownCur = p.id; render();
      return;
    }
    case "own-ad-approve":
      if (!confirm(`Post "${p.title}" as an ad: Rs. ${Number(S.growth.ad_plan?.budget || 1500).toLocaleString("en-IN")} for ${S.growth.ad_plan?.days || 5} days?`)) return;
      await run(() => api(`/api/growth/own-posts/${p.id}/ad/approve`, { method: "POST", body: body() }),
        S.growth.ad_plan?.live ? "Ad posted. It starts within the hour." : "Ad set up. Spending is switched off on the server, so it is made paused and charges nothing.").catch(() => {});
      return;
    case "own-ad-switch": {
      // "Ad posts" in Agent settings: on, Gemini recommends one of every 5 posts for an ad; off, no ad card and no ads.
      const on = !S.growth.ad_plan?.enabled;
      if (on && !confirm("Switch ad posts on? After every 5 posts Gemini recommends one for an ad; it runs only when you press Ad post.")) return;
      await run(() => api("/api/growth/ad-posts", { method: "PUT", body: JSON.stringify({ on }) }), on ? "Ad posts are on." : "Ad posts are off.").catch(() => {});
      return;
    }
    case "own-ad-cancel":
      await run(() => api(`/api/growth/own-posts/${p.id}/ad/cancel`, { method: "POST", body: body() }), "Ad cancelled.").catch(() => {});
      return;
    case "own-img-x": {
      // Take one image off the draft; the platforms that used it are switched off by the server.
      if (!confirm("Remove this image from the post?")) return;
      await run(() => api(`/api/growth/own-posts/${p.id}/image/${d.slot}/remove`, { method: "POST", body: body() }), "Image removed.").catch(() => {});
      return;
    }
    case "own-move": {
      const list = ownList(), next = list[list.findIndex((x) => x.id === S.ownCur) + Number(d.step)];
      if (next) { S.ownCur = next.id; S.ownDeleting = null; render(); }
      return;
    }
    case "own-captions": {
      const note = document.querySelector(`[data-cap-note="${p.id}"]`)?.value || "";
      S.ownCapsOpen = null;
      await run(() => api(`/api/growth/own-posts/${p.id}/captions`, { method: "POST", body: body({ note }) }), "New captions written.").catch(() => {});
      return;
    }
    case "own-when-edit": S.ownWhenOpen = p.id; S.ownCapsOpen = null; render(); return;
    case "own-when-cancel": S.ownWhenOpen = null; render(); return;
    case "own-when-save": {
      // Move a draft or an approved post to another date and time (IST); approval, captions, images and platforms stay as they are.
      const date = document.querySelector(`[data-when-date="${p.id}"]`)?.value, time = document.querySelector(`[data-when-time="${p.id}"]`)?.value;
      if (!date || !time) { notice("Choose the date and the time.", true); return; }
      if (new Date(`${date}T${time}:00+05:30`) <= new Date()) { notice("Choose a time in the future.", true); return; }
      S.ownWhenOpen = null;
      await run(() => api(`/api/growth/own-posts/${p.id}/reschedule`, { method: "POST", body: body({ date, time }) }), `Moved to ${date} at ${time} IST.`).catch(() => {});
      return;
    }
    case "own-cap-save": {
      // Save only the captions; everything else stays as it is.
      const box = document.querySelector(`[data-caps="${p.id}"]`), plan = JSON.parse(JSON.stringify(p.plan));
      box.querySelectorAll("[data-cap]").forEach((t) => { plan[t.dataset.cap].caption = t.value.trim(); });
      const [date, time] = istParts(p.scheduled_at);
      S.ownCapsOpen = null;
      await run(() => api(`/api/growth/own-posts/${p.id}`, { method: "PUT", body: body({ title: p.title, link: p.link, date, time, plan }) }), "Captions saved.").catch(() => {});
      return;
    }
    case "own-ad-stop": await run(() => api(`/api/growth/own-posts/${p.id}/ad/stop`, { method: "POST" }), "Ad stopped.").catch(() => {}); return;
    case "own-approve": await run(() => api(`/api/growth/own-posts/${p.id}/approve`, { method: "POST", body: body() }),
      (out) => out?.moved_to ? `Its time had passed, so it posts at the next free slot: ${new Date(out.moved_to).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" })} IST.` : null)
      .then(() => window.scrollTo({ top: 0 })).catch(() => {}); return;
    case "own-unapprove": await run(() => api(`/api/growth/own-posts/${p.id}/unapprove`, { method: "POST", body: body() }), "Moved back to To review. It won't be posted.").catch(() => {}); return;
    case "own-reject-cancel": S.ownDeleting = null; render(); return;
    case "own-sort": S.ownSort = d.sort; render(); return;
    case "own-rej-open": S.ownRejOpen = S.ownRejOpen === p.id ? null : p.id; S.ownPurge = null; render(); return;
    case "own-restore": await run(() => api(`/api/growth/own-posts/${p.id}/restore`, { method: "POST", body: body() }), "Back in To review. Edit it there, then approve.").catch(() => {}); return;
    case "own-purge":
      if (S.ownPurge !== p.id) { S.ownPurge = p.id; render(); return; }
      S.ownPurge = null;
      await run(() => api(`/api/growth/own-posts/${p.id}/delete`, { method: "POST", body: body() }), "Deleted for good.").catch(() => {});
      return;
    case "own-delete": {
      // First tap asks why; the second rejects. The post is kept in Rejected with the reason.
      if (S.ownDeleting !== p.id) { S.ownDeleting = p.id; render(); setTimeout(() => document.querySelector(`[data-reject-note="${p.id}"]`)?.focus(), 0); return; }
      const note = document.querySelector(`[data-reject-note="${p.id}"]`)?.value.trim() || "";
      S.ownDeleting = null;
      await run(() => api(`/api/growth/own-posts/${p.id}/reject`, { method: "POST", body: body({ note }) }), null).then(() => window.scrollTo({ top: 0 })).catch(() => {});
      return;
    }
    case "own-retry": {
      const unsure = p.results[d.platform]?.state === "uncertain";
      if (unsure && !confirm("The last attempt may have posted. Check the account first. Is the post NOT there?")) return;
      await run(() => api(`/api/growth/own-posts/${p.id}/retry/${d.platform}`, { method: "POST", body: body({ checked: unsure }) }), "It will be tried once more on the next worker pass.").catch(() => {});
      return;
    }
  }
}

function feed() {
  if (S.agentPage) return agentPage();
  if (!S.growth.content_rhythm?.ai_posts) return ownFeed();
  const target = S.feedTarget || "all", tab = S.feedTab || "review", pool = feedPool();
  const count = (t) => pool.filter((i) => feedTab(i) === t).length;
  const list = feedList(tab), reel = tab === "review" && list.length;
  const services = target === "all" ? SERVICES.map((s) => s.id) : [target];
  const stopped = services.filter((id) => paused(id));
  const failed = (S.growth.content_rhythm?.days || []).filter((d) => services.includes(d.service) && d.state === "failed" && weekDays().includes(d.day));
  const waiting = pool.filter((i) => i.state === "approved");
  const next = waiting.filter((i) => !contentMeta(i.id).publish_state).map((i) => contentMeta(i.id).scheduled_at).filter(Boolean).sort()[0];
  const empty = { review: "All caught up — the agents will drop new drafts here.", approved: "Approved posts will appear here.", rejected: "Nothing rejected." }[tab];
  return `<div class="rf${reel ? " is-reel" : ""}">
    <header class="rf-top"><nav class="rf-tabs" aria-label="Post status">${FEED_TABS.map(([id, label]) => `<button type="button" data-act="feed-tab" data-tab="${id}" aria-pressed="${tab === id}">${label} <span>${count(id)}</span></button>`).join("")}</nav></header>
    ${stopped.length ? `<div class="rf-banner"><span>${settings("global").paused ? "Everything is paused" : `${esc(stopped.map((id) => svc(id).name).join(", "))} ${stopped.length === 1 ? "is" : "are"} paused`}. Approving is blocked until you resume.</span><button type="button" class="rf-btn" data-act="feed-resume" data-service="${settings("global").paused ? "global" : stopped[0]}" data-busy="Resuming…">Resume</button></div>` : ""}
    ${failed.length && tab === "review" ? `<div class="rf-banner warn"><span>Couldn't prepare ideas for ${failed.length} ${failed.length === 1 ? "day" : "days"}. ${esc(failed[0].error)}</span><button type="button" class="rf-btn" data-act="feed-retry" data-service="${failed[0].service}" data-busy="Preparing…">Try again</button></div>` : ""}
    <div class="rf-main">${!list.length ? `<div class="rf-empty"><svg aria-hidden="true" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"></path></svg><b>Nothing here</b><span>${empty}</span>${tab === "review" ? `<div class="rf-make">${services.filter((id) => !paused(id)).map((id) => `<button type="button" class="rf-btn dark" data-act="feed-retry" data-service="${id}" data-busy="Making posts…">Make new ${esc(AGENTS[id][2].replace(/^Voxel1 /, ""))} posts</button>`).join("")}</div>` : ""}</div>`
      : tab !== "review" ? `<div class="rf-lines">${list.map(tab === "approved" ? feedRow : feedRejectedRow).join("")}</div>` : (() => { const at = feedAt(list); return feedCard(list[at], feedNav(list, at)); })()}</div>
    <footer class="rf-foot"><span><b>${waiting.length}</b> waiting · ${stopped.length ? "paused" : S.growth.content_rhythm?.delivery_enabled ? "publishing to Facebook" : "auto-publish off"}</span><span>${next ? `Next post ${esc(slotText(next))}` : "Nothing scheduled"}</span></footer></div>`;
}

/* ---------- lead room ---------- */
function historyText(h, serviceId) {
  const d = h.detail || {};
  const note = d.note ? ` “${esc(d.note)}”` : "";
  switch (h.event) {
    case "discovered": return `Added by ${esc(d.source || "search")}.`;
    case "found_again": return `Found again by ${esc(d.source || "search")}.`;
    case "interest": return `Interest: ${esc(d.from)} → ${esc(d.to)}.${note}`;
    case "review": return d.to === "active" ? `Restored to active leads.${note}` : `${d.to === "rejected" ? "Rejected" : "Archived"}: ${esc(reasonLabel(serviceId, d.reason))}.${note}`;
    case "lead_room_updated": return `Room saved: stage ${esc(STAGE_NAMES[d.stage] || d.stage)}${d.owner ? `, owner ${esc(d.owner)}` : ""}.`;
    case "created": return `${d.kind === "task" ? "Task" : "Draft"} added: ${esc(d.title)}.`;
    case "edited": return `Edited: ${esc(d.title)}.`;
    case "ai_drafted": return `AI wrote a ${esc((d.purpose || "").toLowerCase())} draft (${esc(d.model)}): ${esc(d.title)}. Waiting for review.`;
    case "ai_output_drafted": return `AI prepared a ${esc(d.kind)} draft (${esc(d.model)}): ${esc(d.title)}. Waiting for review.`;
    case "room_draft_applied": return `Approved outline applied to the internal room: ${esc(d.title)}.`;
    case "rhythm_output_created": return `${d.model ? `AI (${esc(d.model)}) prepared` : "Prepared"} a reviewable ${esc(d.kind)}: ${esc(d.title)}.`;
    case "approve": return `Approved draft: ${esc(d.title)} (not sent).`;
    case "reject": return `${d.kind === "task" ? "Skipped" : "Rejected"}: ${esc(d.title)}.`;
    case "complete": return d.kind === "task" ? `Done: ${esc(d.title)}.` : `Recorded as posted/sent: ${esc(d.title)}.`;
    case "reopen": return `Reopened: ${esc(d.title)}.`;
    default: return esc(h.event);
  }
}

function room(s, l) {
  const d = detail(l.id);
  const steps = S.growth.items.filter((i) => i.lead_id === l.id).sort((a, b) => (a.state === "pending" ? 0 : 1) - (b.state === "pending" ? 0 : 1) || byDue(a, b));
  const active = (l.review_decision || "active") === "active";
  const web = safeUrl(l.website), source = safeUrl(l.source_url);
  const apollo = l.source_id?.startsWith("apollo/");
  const sourceLabel = apollo ? "Apollo company record (website)" : l.source_id?.startsWith("manual/") ? "Entered manually" : /^(node|way|relation)\//.test(l.source_id || "") ? "OpenStreetMap record" : "Source";
  const outline = d.room_notes.split("\n").map((x) => x.trim()).filter(Boolean);
  const history = S.history[l.id];
  return `<section class="panel">
    <div class="panel-h"><div><span class="lbl">Lead room</span><h2 class="room-title">${esc(l.company)} <span class="muted" style="font-weight:400">· ${esc([l.city, l.country].filter(Boolean).join(", ") || "Location unknown")}</span></h2></div>
      <div class="actions">${interestBadge(l)}<button class="btn" type="button" data-act="back">Back to leads</button></div></div>
    <div class="stepper" role="group" aria-label="Sales stage">${STAGES.map((t, i) => `<button type="button" data-stage="${t}" class="${i <= STAGES.indexOf(d.stage) ? (d.stage === "won" ? "won on" : "on") : ""} ${t === d.stage ? "cur" : ""}" aria-pressed="${t === d.stage}"><i></i><span>${STAGE_NAMES[t]}</span></button>`).join("")}</div>
    ${d.stage === "lost" ? '<p class="panel-b note">Marked as lost. Choose a stage above to reopen it.</p>' : ""}
  </section>
  <div class="grid2">
    <section class="panel"><div class="panel-h"><h2>Next steps</h2><div class="actions"><button class="btn" type="button" data-act="lead-task">Add task</button><button class="btn" type="button" data-act="lead-draft">Draft message</button>${active ? '<button class="btn" type="button" data-act="ai-room">Draft room with AI</button><button class="btn pri" type="button" data-act="ai-draft">Write draft with AI</button>' : ""}</div></div>
      ${steps.length ? steps.map((i) => `<div class="ns"><span class="ck ${i.state === "done" || i.state === "approved" ? "done" : i.kind !== "task" && i.state === "pending" ? "you" : ""}">${i.state === "done" || i.state === "approved" ? CHECK : ""}</span>
        <div><b>${esc(i.title)}</b><span class="when">${esc(fmtWhen(i))} · ${i.kind === "task" ? esc(i.label || "Task") : esc(i.channel) + " draft"}</span> ${itemStatus(i)}${draftText(i)}${itemButtons(i)}</div>${who(i.owner)}</div>`).join("")
        : '<p class="panel-b note">No next steps yet. Add a task or draft a message for this lead.</p>'}
    </section>
    <div class="stack">
      <section class="panel"><div class="panel-h"><h2>Room outline</h2><span class="note">Private to your team</span></div><div class="panel-b">
        <div class="preview"><div class="pv-h"><b>VOXEL1</b><span>Prepared for ${esc(l.company)}</span></div>
          <div class="pv-b">${outline.length ? outline.map((x, i) => `<div class="pv-s"><i>${i + 1}</i><span>${esc(x)}</span></div>`).join("") : '<div class="pv-s"><span>No outline yet. Write one line per section below.</span></div>'}</div></div>
        <p class="eng">Not shared. This app has no client-facing room page and does not track opens.</p></div></section>
      <section class="panel"><div class="panel-h"><h2>Stage, owner &amp; outline</h2></div>
        <form class="panel-b form-grid" id="room-form">
          <label class="field">Stage<select name="stage">${[...STAGES, "lost"].map((t) => `<option value="${t}" ${t === d.stage ? "selected" : ""}>${STAGE_NAMES[t]}</option>`).join("")}</select></label>
          <label class="field">Owner<input name="owner" maxlength="120" value="${esc(d.owner)}" placeholder="e.g. Delivery head"></label>
          <label class="field full"><span class="flabel">Room outline <span class="optional">(one section per line)</span></span><textarea name="room_notes" rows="4" maxlength="10000">${esc(d.room_notes)}</textarea></label>
          <div class="full actions end"><button class="btn pri" type="submit">Save room</button></div>
        </form></section>
      <section class="panel"><div class="panel-h"><h2>Company &amp; review</h2></div><div class="panel-b facts">
        <div><span class="lbl">Why listed</span><p>${esc(l.match_reason || "No reason recorded. Saved before the app recorded why candidates were listed; verify fit on the website.")}</p>
          <p class="muted">${l.ai_screened ? (l.ai_reason ? `Gemini${l.ai_model ? ` (${esc(l.ai_model)})` : ""}${l.screened_at ? `, ${esc(fmtDate(l.screened_at))}` : ""}: “${esc(l.ai_reason)}” AI judgement, not proof of need.` : "Gemini marked it a plausible buyer earlier; its reason was not recorded.") : "Not screened by Gemini."}</p></div>
        <div><span class="lbl">Source</span><p>${source ? `<a href="${esc(source)}" target="_blank" rel="noopener noreferrer">${sourceLabel} ↗</a>` : esc(sourceLabel)}${web && web !== source ? ` · <a href="${esc(web)}" target="_blank" rel="noopener noreferrer">Website ↗</a>` : ""}</p><p class="muted">${esc(l.category && l.category !== "business" ? l.category : "Industry unconfirmed")}</p></div>
        <div><span class="lbl">Contact</span>${l.contact_name ? `<p><b>${esc(l.contact_name)}</b>${l.contact_title ? `<br><span class="muted">${esc(l.contact_title)}</span>` : ""}${l.contact_name.includes("*") ? '<br><span class="muted">Name partly hidden by provider</span>' : ""}</p>` : '<p class="muted">Decision-maker not found</p>'}
          ${l.email ? `<p><span class="muted">${apollo ? "Apollo email status: verified" : "Email (unverified)"}</span><br><a href="mailto:${encodeURIComponent(l.email)}">${esc(l.email)}</a></p>${domainMismatch(l) ? '<p class="blocked">This email’s domain doesn’t match the company website. The contact may not work here; confirm before using it. AI drafts won’t address this person by name.</p>' : ""}` : '<p class="muted">Work email unavailable</p>'}
          ${l.contact_phone ? `<p><span class="muted">Mobile (the contact's own number, from Apollo)</span><br><a href="tel:${encodeURIComponent(l.contact_phone)}">${esc(l.contact_phone)}</a></p>` : ""}
          ${l.phone ? `<p><span class="muted">${apollo ? "Company phone, not a direct line" : "Phone (unverified)"}</span><br><a href="tel:${encodeURIComponent(l.phone)}">${esc(l.phone)}</a></p>` : ""}${leadSocial(l)}</div>
        ${active ? `<div><span class="lbl">Interest (after a real response)</span><select id="interest" aria-label="Interest status"><option value="new" ${l.status === "new" ? "selected" : ""}>Needs review</option><option value="interested" ${l.status === "interested" ? "selected" : ""}>Interested</option><option value="not_interested" ${l.status === "not_interested" ? "selected" : ""}>Not interested</option></select>${l.notes ? `<p class="muted">“${esc(l.notes)}”</p>` : ""}</div>
          <div class="actions"><button class="btn" type="button" data-act="review" data-decision="rejected">Reject</button><button class="btn" type="button" data-act="review" data-decision="archived">Archive</button></div>`
          : `<div><span class="lbl">${l.review_decision === "rejected" ? "Rejected" : "Archived"}</span><p>${esc(reasonLabel(s.id, l.review_reason))}${l.reviewed_at ? `, ${esc(fmtDate(l.reviewed_at))}` : ""}</p>${l.review_note ? `<p class="muted">“${esc(l.review_note)}”</p>` : ""}<p class="muted">Kept with its history. Later searches skip it.</p></div>
          <div class="actions"><button class="btn pri" type="button" data-act="restore">Restore to active</button></div>`}
      </div></section>
      <section class="panel"><div class="panel-h"><h2>Done so far</h2></div><div class="hist">${!history ? '<div><span class="d"></span><span class="muted">Loading history…</span></div>' : history.length ? history.map((h) => `<div><span class="d">${esc(fmtDate(h.created_at))}</span><span>${historyText(h, s.id)}</span></div>`).join("") : '<div><span class="d"></span><span class="muted">No history recorded yet. Events are recorded from this version onward.</span></div>'}</div></section>
    </div>
  </div>`;
}

/* ---------- approvals ---------- */
function approvalRows() {
  return S.growth.items.filter((i) => i.kind !== "task" && (i.body.trim() || contentRhythmPost(i.id)) && (i.state === "pending" || i.state === "approved")).map((i) => {
    const l = i.lead_id ? lead(i.lead_id) : null;
    const stage = l ? detail(l.id).stage : "";
    const pri = i.kind !== "content" ? (["proposal", "negotiation"].includes(stage) || l?.status === "interested" ? "High" : "Medium") : "Low";
    const why = pri === "High" ? (l?.status === "interested" ? "Interested lead" : "Deal at proposal stage") : i.kind === "room" ? "Internal room draft" : i.kind === "outreach" ? "Message to a lead" : "Planned content";
    return { i, l, pri, why: i.kind === "brief" ? "Internal research / planning" : why, type: i.kind === "brief" ? "Brief" : i.kind === "room" ? "Room" : i.kind === "outreach" ? "Outreach" : "Content" };
  }).sort((a, b) => ({ High: 0, Medium: 1, Low: 2 })[a.pri] - ({ High: 0, Medium: 1, Low: 2 })[b.pri] || byDue(a.i, b.i));
}

function outlookPage() {
  const o = S.growth.outlook;
  if (!o) return pbShell("Outlook", "", `<p class="pb-empty">Outlook is not ready on the server yet. Refresh after the next deploy.</p>`);
  const auto = ((S.pb?.rules || []).find((r) => r.key === "auto_send") || {}).on !== false;
  const state = !o.connected ? ["Not connected", false] : !o.tested ? ["Test needed", false] : ["Connected", true];
  const STATE = { queued: "Waiting", sending: "Sending", sent: "Sent", accepted: "Sent", failed: "Failed", uncertain: "Check Sent Items", cancelled: "Cancelled" };
  const rows = o.queue.map((q) => `<div class="pb-blk"><div class="pb-it static"><span class="pb-ic">${pbSvg(["sent", "accepted"].includes(q.state) ? "check" : "clock")}</span><span class="pb-rm"><b>${esc(q.recipient)}</b><small>${esc(q.result || `Goes out in their working hours · ${q.timezone}`)}</small></span>${q.state === "queued"
    ? `<button type="button" class="pb-pill" data-act="outlook-cancel" data-queue="${esc(q.id)}" data-busy="…">Cancel</button>` : `<span class="pb-pill${["sent", "accepted"].includes(q.state) ? " on" : ""}">${esc(STATE[q.state] || q.state)}</span>`}</div></div>`).join("");
  const step = !o.connected
    ? `<p class="pb-hint">${o.missing.length ? `Your Microsoft 365 admin has to add the app keys on the server first (${o.missing.length} missing). <a href="/outlook-setup" target="_blank" rel="noopener">Setup steps</a>` : `Sign in as ${esc(o.sender)} and allow this app to send mail. No password is stored here.`}</p>
       <div class="pb-btns one"><button type="button" class="pb-btn pri" data-act="outlook-connect" ${o.missing.length ? "disabled" : ""}>Connect Outlook</button></div>`
    : !o.tested ? `<p class="pb-hint">Send one test email to yourself. Emails to leads start after it arrives.</p><div class="pb-btns"><button type="button" class="pb-btn" data-act="outlook-disconnect">Disconnect</button><button type="button" class="pb-btn pri" data-act="outlook-test" data-busy="Sending…">Send test email</button></div>`
    : `<div class="pb-btns"><button type="button" class="pb-btn" data-act="outlook-disconnect">Disconnect</button><button type="button" class="pb-btn" data-act="outlook-test" data-busy="Sending…">Send test email</button></div>`;
  return pbShell("Outlook", "", `<div class="pb-blk" style="margin-top:8px"><div class="pb-it static"><span class="pb-ic">${pbSvg("said")}</span><span class="pb-rm"><b>${esc(o.sender)}</b><small>Sends your approved emails</small></span><span class="pb-pill${state[1] ? " on" : ""}">${state[0]}</span></div></div>
    ${step}
    <div class="pb-bl"><small>How sending works</small><p>${auto ? "An approved email goes out on its own" : "Approved emails wait for you to press Send"}, inside each recipient's working hours. Change this in Playbook → Rules → Sending. Failed sends are never retried on their own.</p></div>
    ${pxTeam()}
    <div class="pb-revh" style="margin:14px 0 4px"><span>Going out and sent</span><button type="button" class="pb-link" data-act="refresh-jobs">Refresh</button></div>
    ${rows || `<p class="pb-empty">Nothing sent yet.</p>`}`);
}
// The sales team's mailboxes (sir, 28 Nov): each seller connects their own Outlook; a new mailbox warms up, then sends
// 20 a day, 30 in week 2 and its maximum from week 3. Too many bounces pause it on its own.
function pxTeam() {
  const team = S.pb?.sellers || [];
  if (!team.length) return "";
  const o = S.growth.outlook || { missing: [] };
  const row = (s) => {
    const pill = s.state === "ready" ? `<span class="px-pill ok">Sending · ${s.cap_today} a day</span>` : s.state === "paused" ? `<span class="px-pill warn">Paused</span>` : `<span class="px-pill run">Warming up</span>`;
    const r = s.replies_7d || {}, replies = Object.values(r).reduce((a, b) => a + b, 0);
    const btn = !s.connected ? `<button type="button" class="px-btn pri" data-act="seller-connect" data-id="${s.id}" ${o.missing.length ? "disabled" : ""}>Connect ${esc(s.email)}</button>`
      : !s.tested ? `<button type="button" class="px-btn pri" data-act="seller-test" data-id="${s.id}" data-busy="Sending…">Send test email</button>`
      : s.state === "warming" ? `<button type="button" class="px-btn pri" data-act="seller-state" data-id="${s.id}" data-state="ready" data-busy="…">Warm-up done: start sending</button>`
      : s.state === "ready" ? `<button type="button" class="px-btn" data-act="seller-state" data-id="${s.id}" data-state="paused" data-busy="…">Pause sending</button>`
      : `<button type="button" class="px-btn pri" data-act="seller-state" data-id="${s.id}" data-state="ready" data-busy="…">Start sending again</button>`;
    return `<div class="px-card"><div class="px-row px-flat"><span class="px-m"><b>${esc(s.name)}</b><small>${esc(s.email)}${s.title ? " · " + esc(s.title) : ""}</small></span>${pill}</div>
      <span class="px-mini"><span>Plays: ${s.plays.length ? esc(s.plays.join(", ")) : "none yet"}</span></span>
      <span class="px-mini"><span>${s.state === "ready" ? `<b>${s.sent_today}</b> of ${s.cap_today} sent today` : "Not sending yet"}</span><span><b>${s.sent_7d}</b> this week</span><span><b>${replies}</b> ${replies === 1 ? "reply" : "replies"}${r.positive ? ` · ${r.positive} positive` : ""}</span><span><b>${s.bounces_7d}</b> bounced</span></span>
      ${s.note ? `<p class="px-hint">${esc(s.note)}</p>` : s.state === "warming" ? `<p class="px-hint">${s.connected ? "Send 5 to 10 normal emails a day from this mailbox for 2 to 3 weeks, then start sending." : "Connect the mailbox. Sign in as " + esc(s.name.split(" ")[0]) + "; the app sends and reads replies, it never stores the password."}</p>` : ""}
      ${btn}</div>`;
  };
  return `<div class="pbx" style="margin-top:14px"><div class="px-phase">Sales team</div><p class="px-hint">Emails to a lead go from the mailbox of its play's seller, signed in their name. Replies come back here.</p>${team.map(row).join("")}</div>`;
}

// ---------- Sales team (sir, 28 Nov): add people, give them plays, connect their mailbox ----------
// No password box: Microsoft no longer lets apps take a mailbox password. Each person taps Connect mailbox and signs
// in on Microsoft's own page; Growth Engine never sees or stores the password.
const pxInitials = (n) => String(n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
function pxStatePill(s) {
  return s.state === "ready" ? `<span class="px-pill ok">Sending · ${s.cap_today} a day</span>` : s.state === "paused" ? `<span class="px-pill warn">Paused</span>` : `<span class="px-pill run">Warming up</span>`;
}
const pxMailState = (s) => s.connected && s.auth_error ? "Sign-in expired: nothing goes out" : !s.connected ? "Mailbox not connected" : !s.tested ? "Mailbox connected · test needed" : "Mailbox connected";
function pxField(id, label, value, attrs = "", hint = "") {
  return `<label class="px-field" for="${id}"><span>${label}</span><input id="${id}" name="${id.replace(/^tm-/, "")}" value="${esc(value || "")}" autocomplete="off" ${attrs}>${hint ? `<small>${hint}</small>` : ""}</label>`;
}
function pxPersonFields(s = {}) {
  return pxField("tm-name", "Name", s.name, 'maxlength="120" required')
    + (s.id ? "" : pxField("tm-email", "Work email", s.email, 'type="email" maxlength="200" inputmode="email" autocapitalize="off" spellcheck="false" required', "Their own mailbox, for example mirah.s@voxel1.ai. Emails go out from it."))
    + pxField("tm-title", "Title", s.title, 'maxlength="120" placeholder="Business Development"')
    + pxField("tm-phone", "Phone or WhatsApp", s.phone, 'type="tel" maxlength="40" inputmode="tel" placeholder="+91 98480 12345"')
    + pxField("tm-linkedin", "LinkedIn profile", s.linkedin, 'maxlength="300" inputmode="url" autocapitalize="off" spellcheck="false" placeholder="https://www.linkedin.com/in/…"');
}
// Email signatures, in one place (sir, 30 Nov): each one as it reads under an email, and where to change it.
const sigHtml = (text) => text ? esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>") : "<i>Not set</i>";
function signaturesCard(team) {
  const row = (who, text, edit) => `<div class="sig-row"><div class="sig-h"><small>${esc(who)}</small>${edit}</div><p class="sig-prev">${sigHtml(text)}</p></div>`;
  return `<div class="px-card sig-card"><div class="px-phase" style="margin:0">Email signatures</div>
    <p class="px-hint">Under "Kind regards," in every email: the name and company in bold, then the title, what we do and the phone.</p>
    <p class="px-hint">${defaultSender() ? `Plays with no seller, your named accounts and client updates send from <b>${esc(defaultSender())}</b>.` : "Plays with no seller wait until you give them to someone. Nothing goes from your own mailbox."} <button type="button" class="linkish" data-act="pb-rules-open" data-area="Signature">Change</button></p>
    ${defaultSender() ? "" : row("Main mailbox", S.pb?.owner_signature || "", `<button type="button" class="px-em" data-act="pb-rules-open" data-area="Signature">Edit</button>`)}
    ${team.map((s) => row(s.name, s.signature, `<button type="button" class="px-em" data-act="team-person" data-id="${s.id}">Edit</button>`)).join("")}
    <p class="px-hint">The company name and the line under it are shared by everyone: <button type="button" class="linkish" data-act="pb-rules-open" data-area="Signature">change them</button>.</p></div>`;
}
function teamPage() {
  const team = S.pb?.sellers || [], plays = S.pb?.plays || [], owned = S.pb?.play_sellers || {};
  if (S.teamOpen) { const s = team.find((x) => x.id === S.teamOpen); if (s) return pbShell("Sales team", "", personPage(s, plays, owned, team)); S.teamOpen = null; }
  const nobody = plays.filter((p) => p.status !== "paused" && !owned[p.code]).map((p) => p.code);
  const cards = team.map((s) => `<button type="button" class="px-card px-pcard" data-act="team-person" data-id="${s.id}">
      <span class="px-row px-flat"><span class="px-code px-av">${esc(pxInitials(s.name))}</span><span class="px-m"><b>${esc(s.name)}</b><small>${esc(s.email)}${s.title ? " · " + esc(s.title) : ""}</small></span><span class="px-chev">›</span></span>
      <span class="px-mini">${pxStatePill(s)}<span>${esc(pxMailState(s))}</span></span>
      <span class="px-chips">${s.plays.length ? s.plays.map((c) => `<span class="px-chip">${esc(c)}</span>`).join("") : `<span class="px-hint">No plays yet</span>`}</span></button>`).join("");
  const add = S.teamAdd ? `<form class="px-card" id="team-add-form" novalidate><div class="px-phase" style="margin:0">Add a sales person</div>${pxPersonFields()}
      <p class="px-hint px-err" id="team-err" hidden></p>
      <div class="px-btns"><button type="button" class="px-btn" data-act="team-add-cancel">Cancel</button><button type="submit" class="px-btn pri">Add</button></div></form>`
    : `<button type="button" class="px-btn pri" data-act="team-add">Add a sales person</button>`;
  return pbShell("Sales team", "", `<div class="pbx px-scr">
    <h2 class="px-ptitle">Sales team</h2>
    <p class="px-hint">Each person sends from their own mailbox, signed in their name. A lead's emails always go from the person who runs its play.</p>
    ${cards || `<p class="px-hint">Nobody on the team yet.</p>`}
    ${signaturesCard(team)}
    ${nobody.length ? `<p class="px-hint px-warnline">${nobody.length} live ${nobody.length === 1 ? "play has" : "plays have"} nobody: ${esc(nobody.join(", "))}. ${nobody.length === 1 ? "Its" : "Their"} emails ${defaultSender() ? "go from " + esc(defaultSender()) : "wait until you give " + (nobody.length === 1 ? "it" : "them") + " to someone"}.</p>` : ""}
    ${add}</div>`);
}
function personPage(s, plays, owned, team) {
  const o = S.growth.outlook || { missing: [] }, first = s.name.split(" ")[0], names = Object.fromEntries(team.map((x) => [x.id, x.name.split(" ")[0]]));
  const ask = S.teamConfirm;
  const action = s.connected && s.auth_error
    ? `<button type="button" class="px-btn pri" data-act="seller-connect" data-id="${s.id}" ${o.missing.length ? "disabled" : ""}>Sign in again</button>
       <p class="px-hint px-warnline">${esc(first)}'s Outlook sign-in has expired (usually after a password change), so nothing goes out from ${esc(s.email)}. ${esc(first)} signs in once on Microsoft's page; every waiting email then goes out on its own.</p>`
    : !s.connected
    ? `<button type="button" class="px-btn pri" data-act="seller-connect" data-id="${s.id}" ${o.missing.length ? "disabled" : ""}>Connect mailbox</button>
       <p class="px-hint">${o.missing.length ? "Your Microsoft 365 admin has to add the app keys on the server first." : `${esc(first)} signs in on Microsoft's page with ${esc(s.email)} and its password. Growth Engine never sees or stores the password.`}</p>`
    : !s.tested ? `<button type="button" class="px-btn pri" data-act="seller-test" data-id="${s.id}" data-busy="Sending…">Send test email</button><p class="px-hint">One email to ${esc(s.email)} confirms sending works.</p>`
    : s.state === "warming" ? `<button type="button" class="px-btn pri" data-act="seller-state" data-id="${s.id}" data-state="ready" data-busy="…">Warm-up done: start sending</button><p class="px-hint">Send 5 to 10 normal emails a day from this mailbox for 2 to 3 weeks first. Then it sends 10 a day in week 1, 20 in week 2, 30 in week 3 and ${s.daily_max} after that.</p>`
    : s.state === "ready" ? `<button type="button" class="px-btn" data-act="seller-state" data-id="${s.id}" data-state="paused" data-busy="…">Pause sending</button>`
    : `<button type="button" class="px-btn pri" data-act="seller-state" data-id="${s.id}" data-state="ready" data-busy="…">Start sending again</button>`;
  const r = s.replies_7d || {}, replies = Object.values(r).reduce((a, b) => a + b, 0);
  const mailbox = `<div class="px-card"><div class="px-phase" style="margin:0">Mailbox</div>
    <div class="px-row px-flat"><span class="px-m"><b>${esc(s.email)}</b><small>${esc(pxMailState(s))}</small></span>${pxStatePill(s)}</div>
    ${s.connected ? `<span class="px-mini"><span>${s.state === "ready" ? `<b>${s.sent_today}</b> of ${s.cap_today} sent today` : "Not sending yet"}</span><span><b>${s.sent_7d}</b> this week</span><span><b>${replies}</b> ${replies === 1 ? "reply" : "replies"}</span><span><b>${s.bounces_7d}</b> bounced</span></span>` : ""}
    ${s.note ? `<p class="px-hint px-warnline">${esc(s.note)}</p>` : ""}
    ${action}
    ${s.connected ? (ask === "disconnect" ? `<p class="px-hint">Disconnect ${esc(s.email)}? Emails waiting to go from it are cancelled.</p><div class="px-btns"><button type="button" class="px-btn" data-act="team-confirm" data-v="">Keep it</button><button type="button" class="px-btn px-danger" data-act="seller-disconnect" data-id="${s.id}" data-busy="…">Disconnect</button></div>`
      : `<button type="button" class="px-link" data-act="team-confirm" data-v="disconnect">Disconnect mailbox</button>`) : ""}</div>`;
  const rows = plays.map((p) => {
    const mine = owned[p.code] === s.id, other = owned[p.code] && !mine ? names[owned[p.code]] : "";
    return `<button type="button" class="px-row" data-act="team-play" data-code="${esc(p.code)}" data-id="${s.id}" aria-pressed="${mine}" data-busy="…"><span class="px-check${mine ? " on" : ""}" aria-hidden="true">${mine ? "✓" : ""}</span><span class="px-code sm">${esc(p.code)}</span><span class="px-m"><b>${esc(p.name)}</b><small>${mine ? `${esc(first)} runs it` : other ? `Runs now: ${esc(other)} · tap to move it to ${esc(first)}` : "Nobody runs it · tap to give it to " + esc(first)}${p.status === "paused" ? " · paused" : ""}</small></span></button>`;
  }).join("");
  const remove = ask === "remove"
    ? `<div class="px-card"><p class="px-hint">Take ${esc(s.name)} off the team? Their ${s.plays.length} ${s.plays.length === 1 ? "play goes" : "plays go"} back to nobody and their mailbox is disconnected. What they already sent stays in the history.</p>
       <div class="px-btns"><button type="button" class="px-btn" data-act="team-confirm" data-v="">Keep ${esc(first)}</button><button type="button" class="px-btn px-danger" data-act="team-remove" data-id="${s.id}" data-busy="Removing…">Remove</button></div></div>`
    : `<button type="button" class="px-link px-danger-t" data-act="team-confirm" data-v="remove">Remove ${esc(first)} from the team</button>`;
  return `<div class="pbx px-scr">
    <div class="px-row px-flat"><span class="px-code px-av lg">${esc(pxInitials(s.name))}</span><span class="px-m"><h2 class="px-ptitle">${esc(s.name)}</h2><small>${esc(s.title || "Sales")} · ${s.plays.length} ${s.plays.length === 1 ? "play" : "plays"}</small></span></div>
    ${mailbox}
    <div class="px-phase">Plays · ${s.plays.length} of ${plays.length}</div>
    <p class="px-hint">Tap a play to give it to ${esc(first)}. A play has one person; its leads' emails go from their mailbox.</p>
    <div>${rows}</div>
    <form class="px-card" id="team-profile-form" data-id="${s.id}" novalidate><div class="px-phase" style="margin:0">Profile</div>${pxPersonFields(s)}
      <div class="px-kv"><small>Signature under every email</small><p class="px-sig">${esc(s.signature)}</p></div>
      <p class="px-hint px-err" id="team-err" hidden></p>
      <button type="submit" class="px-btn pri">Save</button></form>
    ${remove}</div>`;
}

function approvalsPage() {
  const f = S.af, all = approvalRows();
  const open = all.filter((a) => a.i.state === "pending");
  const list = all.filter((a) => (f.show || a.i.state === "pending") && (f.p === "all" || a.pri === f.p) && (f.s === "all" || a.i.service === f.s) && (f.t === "all" || a.type === f.t));
  const cnt = (fn) => open.filter(fn).length;
  const chips = (key, opts) => opts.map(([v, label, n]) => `<button class="fchip" type="button" data-af="${key}:${v}" aria-pressed="${f[key] === v}">${esc(label)}${n !== undefined ? ` <span class="num">${n}</span>` : ""}</button>`).join("");
  return `<div class="crumb">Growth Engine <span>/</span> Approvals</div>
  <div class="ph"><div class="ph-l"><div><h1>Approvals</h1><p>Drafts waiting for a decision across Training and BIM Services. Approval records your decision. Choose Send with Outlook separately to queue an approved email.</p></div></div></div>
  <section class="kpis four">
    <div class="kpi ${open.length ? "warn" : ""}"><span>Waiting</span><b>${open.length}</b><span>across ${new Set(open.map((a) => a.i.service)).size} services</span></div>
    <div class="kpi"><span>High priority</span><b>${cnt((a) => a.pri === "High")}</b><span>interested leads and proposals</span></div>
    <div class="kpi"><span>Medium</span><b>${cnt((a) => a.pri === "Medium")}</b><span>other messages to leads</span></div>
    <div class="kpi"><span>Low</span><b>${cnt((a) => a.pri === "Low")}</b><span>content drafts</span></div>
  </section>
  <section class="panel">
    <div class="filters">
      <div class="fgroup"><span class="lbl">Priority</span>${chips("p", [["all", "All"], ["High", "High", cnt((a) => a.pri === "High")], ["Medium", "Medium", cnt((a) => a.pri === "Medium")], ["Low", "Low", cnt((a) => a.pri === "Low")]])}</div>
      <div class="fgroup"><span class="lbl">Service</span>${chips("s", [["all", "All"], ...SERVICES.map((s) => [s.id, s.name, cnt((a) => a.i.service === s.id)])])}</div>
      <div class="fgroup"><span class="lbl">Type</span>${chips("t", [["all", "All"], ["Outreach", "Messages", cnt((a) => a.type === "Outreach")], ["Room", "Lead rooms", cnt((a) => a.type === "Room")], ["Brief", "Briefs", cnt((a) => a.type === "Brief")], ["Content", "Content", cnt((a) => a.type === "Content")]])}</div>
      <label class="fshow"><input type="checkbox" id="show-approved" ${f.show ? "checked" : ""}> Show approved</label>
    </div>
    <div class="tw"><table>
      <thead><tr><th>Priority</th><th>Service</th><th>Type</th><th>What to approve</th><th>When</th></tr></thead>
      <tbody>${list.length ? list.map(({ i, l, pri, why, type }) => { const s = svc(i.service);
        return `<tr><td><span class="prio ${pri}">${pri}</span><span class="sub">${esc(why)}</span></td>
          <td><span class="chan"><span class="av sm av-${s.id === "training" ? "train" : s.id}">${s.code}</span>${esc(s.name)}</span></td>
          <td><span class="purpose">${type}</span></td>
          <td><b class="strong">${esc(i.title)}</b><span class="sub">${esc(i.channel)}${l ? ` · ${esc(l.company)}` : ""}</span>${draftText(i)}${itemButtons(i)}${l ? `<div class="actions"><button class="btn" type="button" data-goto="${i.service}:${l.id}">Open lead</button></div>` : ""}</td>
          <td class="t">${esc(fmtWhen(i))}</td></tr>`; }).join("")
        : '<tr><td colspan="5" class="empty-cell">Nothing matches these filters.</td></tr>'}</tbody>
    </table></div>
  </section>`;
}

/* ---------- render ---------- */
function main() {
  if (S.page === "outlook") { $("main").innerHTML = outlookPage(); return; }
  if (S.page === "team") { $("main").innerHTML = teamPage(); return; }
  if (S.page === "addlead") { $("main").innerHTML = addLeadPage(); return; }
  if (S.page === "approvals") { $("main").innerHTML = approvalsPage(); return; }
  const s = svc(S.sel);
  let h = header(s);
  const l = S.lead ? lead(S.lead) : null;
  if (l) { $("main").innerHTML = h + room(s, l); return; }
  if (section() === "overview") { $("main").innerHTML = overviewPage(); return; }
  if (section() === "content") { $("main").innerHTML = contentPage(); return; }
  if (section() === "emails") { $("main").innerHTML = emailsPage(); return; }
  if (section() === "playbook") { $("main").innerHTML = playbookMaster(); return; }
  if (section() === "clients") { $("main").innerHTML = clientsMaster(); return; }
  if (section() === "visibility") { $("main").innerHTML = visibilityMaster(); return; }
  if (section() === "events") { $("main").innerHTML = eventsPage(); return; }
  h += section() === "emails" ? emails(s) : content(s);
  $("main").innerHTML = h;
}

function render() {
  if (!S.growth) return;
  const focus = document.activeElement?.id;
  const caret = focus === "lead-q" ? document.activeElement.selectionStart : null;
  // Keep the reading position when the same post is drawn again (auto-refresh, opening Changes).
  const read = $("rf-scroll") && [S.feedCur, $("rf-scroll").scrollTop];
  // Leads and Named accounts are pages of the Playbook; an open play is on the Plays page.
  if (S.view === "leads" || S.view === "accounts") { S.sub = S.view; S.view = "playbook"; }
  if (S.view === "playbook" && !S.sub && (S.pbPlay || S.pbTab === "wait" || S.review || S.pxNew)) S.sub = "plays";
  topbar(); side(); main(); pbDock();
  if ($("ev-map")) evMapDraw();
  const tbar = document.querySelector(".topbar"); if (tbar?.offsetHeight) document.documentElement.style.setProperty("--tb-h", `${tbar.offsetHeight}px`);
  if (read && read[0] === S.feedCur && $("rf-scroll")) $("rf-scroll").scrollTop = read[1];
  // The Content feed uses the whole screen; tapping V1 shows the app's top bar again.
  document.body.classList.toggle("rf-full", Boolean(document.querySelector(".rf")) && !S.feedNav);
  if (focus === "lead-q" && $("lead-q")) { $("lead-q").focus(); $("lead-q").setSelectionRange(caret, caret); }
}

/* ---------- editor dialog ---------- */
function field(f) {
  const id = `f-${f.name}`;
  const req = f.required ? "required" : "";
  const label = `<span class="flabel">${esc(f.label)}${f.optional ? ' <span class="optional">(optional)</span>' : ""}</span>`;
  if (f.type === "textarea") return `<label class="field ${f.full !== false ? "full" : ""}" for="${id}">${label}<textarea id="${id}" name="${f.name}" rows="${f.rows || 5}" maxlength="${f.max || 10000}" ${f.placeholder ? `placeholder="${esc(f.placeholder)}"` : ""} ${req}>${esc(f.value || "")}</textarea></label>`;
  if (f.type === "select") return `<label class="field ${f.full ? "full" : ""}" for="${id}">${label}<select id="${id}" name="${f.name}" ${req}>${f.options.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(f.value ?? "") ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
  if (f.type === "checks") {
    // Tick boxes for a list (e.g. countries); anything chosen earlier that is not in the list shows in "Other".
    const chosen = new Set((f.value || []).map((x) => x.toLowerCase()));
    const listed = new Set(f.options.map((x) => x.toLowerCase()));
    const other = (f.value || []).filter((x) => !listed.has(x.toLowerCase())).join(", ");
    return `<fieldset class="field full"><legend>${label}</legend><div class="checks">${f.options.map((o) => `<label><input type="checkbox" name="${f.name}" value="${esc(o)}" ${chosen.has(o.toLowerCase()) ? "checked" : ""}> ${esc(o)}</label>`).join("")}</div>
      <input type="text" name="${f.name}_other" maxlength="300" value="${esc(other)}" placeholder="Other (comma separated, e.g. Jordan, Morocco)" aria-label="Other ${esc(f.label)}"></fieldset>`;
  }
  return `<label class="field ${f.full ? "full" : ""}" for="${id}">${label}<input id="${id}" name="${f.name}" type="${f.type || "text"}" value="${esc(f.value ?? "")}" ${f.max ? `maxlength="${f.max}"` : ""} ${f.min !== undefined ? `min="${f.min}"` : ""} ${f.placeholder ? `placeholder="${esc(f.placeholder)}"` : ""} ${req}></label>`;
}

function openEditor({ title, help = "", fields, submitLabel = "Save", submit }) {
  S.editor = { submit, fields };
  $("editor-title").textContent = title;
  $("editor-help").textContent = help;
  $("editor-help").hidden = !help;
  $("editor-fields").innerHTML = fields.map(field).join("");
  $("editor-submit").textContent = submitLabel;
  $("editor-error").hidden = true;
  $("editor").showModal();
  $("editor-fields").querySelector("input,textarea,select")?.focus();
}

function itemEditor(kind, service, existing = null, leadId = null) {
  const c = S.growth.choices;
  const labels = c.labels[kind];
  const leadOptions = [["", "No lead"], ...activeLeads(service).map((l) => [l.id, l.company])];
  const v = existing || { title: "", body: "", owner: kind === "task" ? "You" : "", channel: kind === "task" ? "Internal" : kind === "outreach" ? "Email" : "LinkedIn", label: "", due: today(), due_time: "", lead_id: leadId };
  const name = kind === "brief" ? "internal brief" : kind === "room" ? "room draft" : kind === "task" ? "task" : kind === "content" ? "content draft" : "message draft";
  const fields = [
    { name: "title", label: kind === "task" ? "Activity" : kind === "content" ? "Piece title" : "Subject / purpose", value: v.title, required: true, max: 200, full: true },
  ];
  if (kind === "content") fields.push({ name: "brief", label: "Plan / creative brief (audience, topic and graphic direction)", type: "textarea", rows: 3, max: 3000, value: existing ? contentMeta(existing.id).brief || "" : "", optional: true });
  if (kind !== "task") fields.push({ name: "body", label: kind === "content" ? "Caption (leave blank to generate later)" : "Draft text", type: "textarea", value: v.body, rows: 7, max: 10000 });
  if (kind === "content") {
    const g = contentGraphic(existing);
    fields.push({name:"graphic_layout",label:"Graphic layout",type:"select",options:[["Checklist","Clean checklist"],["Editorial","Editorial composition"],["Blueprint","Architectural blueprint"]],value:g.layout || "Checklist"});
    fields.push({ name: "graphic_headline", label: "Graphic headline (blank uses the piece title)", value: g.headline || "", max: 120, optional: true, full: true },
      { name: "graphic_points", label: "Graphic key points, one per line (up to 3; blank uses the caption's first sentences)", type: "textarea", rows: 3, max: 600, value: (g.points || []).join("\n"), optional: true });
  }
  fields.push(
    { name: "label", label: kind === "task" ? "Type" : "Purpose", type: "select", options: [["", "—"], ...labels.map((x) => [x, x])], value: v.label },
    { name: "channel", label: "Channel", type: "select", options: c.channels.map((x) => [x, x]), value: v.channel },
    { name: "due", label: "Date", type: "date", value: v.due, optional: true },
    { name: "due_time", label: "Time", type: "time", value: v.due_time, optional: true },
    { name: "owner", label: "Owner", value: v.owner, max: 120, placeholder: "e.g. You, Delivery head", optional: true },
    { name: "lead_id", label: "Lead", type: "select", options: leadOptions, value: v.lead_id ?? "" },
  );
  if (kind === "task") fields.push({ name: "body", label: "Notes", type: "textarea", value: v.body, rows: 3, max: 10000, optional: true });
  openEditor({
    title: existing ? `Edit ${name}` : kind === "content" ? "Plan a post" : `New ${name}`,
    help: kind === "task" ? "" : existing && existing.state !== "pending" ? "Saving changes returns this draft to “Needs approval”." : "Save a plan or draft for review. Content rhythm posts use two approvals; scheduled Facebook delivery depends on your connection. Approved email can be queued with Outlook.",
    fields,
    submitLabel: existing ? "Save changes" : `Add ${name}`,
    submit: (values) => {
      const body = { ...values, lead_id: values.lead_id ? Number(values.lead_id) : null };
      return existing
        ? api(`/api/growth/items/${existing.id}`, { method: "PATCH", body: JSON.stringify({ ...body, revision: existing.revision }) })
        : api("/api/growth/items", { method: "POST", body: JSON.stringify({ ...body, service, kind }) });
    },
  });
}

/* ---------- actions ---------- */
// The reviewed card as a 1080 × 1080 PNG, rendered from the server's SVG for this exact revision.
async function cardPng(i) {
  const custom = Boolean(contentRhythmPost(i.id)?.custom_graphic);
  const response = await fetch(`/api/growth/graphics/${i.id}.${custom ? "png" : "svg"}?revision=${i.revision}`);
  if (!response.ok) throw new Error("Could not load the graphic. Refresh and sign in again if necessary.");
  if (custom) return response.blob();
  const source = URL.createObjectURL(await response.blob());
  try {
    const picture = new Image(); picture.src = source; await picture.decode();
    const canvas = document.createElement("canvas"); canvas.width = 1080; canvas.height = 1080;
    canvas.getContext("2d").drawImage(picture, 0, 0, 1080, 1080);
    const png = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!png) throw new Error("PNG export failed. Use Editable SVG instead.");
    return png;
  } finally { URL.revokeObjectURL(source); }
}

// Carousel slide n as a PNG: the AI slide as made, or a 1080 × 1080 render of the server's SVG for this revision.
async function slidePng(i, n) {
  if (n === 1) return cardPng(i);
  const response = await fetch(slideSrc(i, n));
  if (!response.ok) throw new Error("Could not load a carousel slide. Refresh and try again.");
  if (contentRhythmPost(i.id)?.custom_slides) return response.blob();
  const source = URL.createObjectURL(await response.blob());
  try {
    const picture = new Image(); picture.src = source; await picture.decode();
    const canvas = document.createElement("canvas"); canvas.width = 1080; canvas.height = 1080;
    canvas.getContext("2d").drawImage(picture, 0, 0, 1080, 1080);
    const png = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!png) throw new Error("Slide export failed.");
    return png;
  } finally { URL.revokeObjectURL(source); }
}
// Every slide in order, each preceded by its 4-byte length (what the server's approve-final expects for a carousel).
async function slideList(i) {
  const parts = [];
  for (let n = 1; n <= slideCount(i); n++) {
    const bytes = new Uint8Array(await (await slidePng(i, n)).arrayBuffer());
    const head = new Uint8Array(4); new DataView(head.buffer).setUint32(0, bytes.length);
    parts.push(head, bytes);
  }
  return new Blob(parts);
}

// What happens next for a post the person just approved, read from the reloaded schedule.
function approvedText(i) {
  const at = contentMeta(i.id).scheduled_at;
  if (i.channel !== "Facebook") return `Approved. ${i.channel} publishing is not connected yet, so post it yourself.`;
  if (!at) return "Approved. It is in the Approved tab.";
  return S.growth.content_rhythm?.delivery_enabled ? `Approved. It posts to Facebook ${slotText(at)}.` : `Approved for ${slotText(at)}. Auto-publishing is off, so it will not post until that is turned on.`;
}

async function itemAction(action, id, data = {}) {
  const i = item(id);
  if (!i) return;
  if (action === "open-content") { S.page = "service"; S.sel = i.service; S.lead = null; S.view = "content"; render(); return; }
  const workflow = (name, values = {}) => api(`/api/growth/content/${id}`, { method: "PATCH", body: JSON.stringify({ action: name, revision: i.revision, ...values }) });
  if (action === "send-note") {
    const note = document.getElementById(`pv-note-${i.id}`)?.value.trim();
    if (!note) return;
    await run(() => workflow("request-changes", { note }), "Sent. The post is made again with your edit.").catch(() => {});
    return;
  }
  if (action === "feed-send") {
    const samples = S.feedSamples || [];
    const format = feedFormat(i), switched = format !== (isCarousel(i) ? "carousel" : "single");
    const note = $(`rf-note-${i.id}`)?.value.trim() || (samples.length && !switched ? "Follow the style of the attached sample posts." : "");
    if (!note && !switched) { $("rf-note-error").hidden = false; return; }
    const sent = switched ? "set-format" : "request-changes";
    await run(async () => {
      if (samples.length) await api(`/api/growth/content/${i.id}/samples?keep=${S.feedKeep ? 1 : 0}`, { method: "POST", headers: { "Content-Type": "application/x-image-list" }, body: await sizedList(samples.map((x) => x.blob)) });
      return workflow(sent, switched ? { format, note } : { note });
    }, switched && !contentRhythmPost(i.id)?.idea_approved ? `This idea will be a ${format === "carousel" ? "carousel" : "single image"}.` : `Sent to the agent${samples.length ? " with your samples" : ""}. The post comes back here for review.`)
      .then(() => { S.feedOpen = null; S.feedPick = null; S.feedDraft = ""; clearSamples(); render(); }).catch(() => {});
    return;
  }
  if (action === "unapprove") {
    await run(() => workflow("unapprove"), "Taken off the schedule. The post is back in To review.").catch(() => {});
    return;
  }
  if (action === "revise") {
    const idea = !contentRhythmPost(i.id)?.idea_approved;
    openEditor({
      title: idea ? "Change the idea" : "What should change?",
      help: idea ? "Edit the idea in your own words. It stays waiting for your approval." : `The caption and ${isCarousel(i) ? "slides" : "graphic"} are made again with your note, then come back for your approval.${i.state === "approved" ? " It is taken off the schedule until then." : ""}`,
      fields: [{ name: "note", label: idea ? "Idea" : "Your note", type: "textarea", rows: idea ? 5 : 3, max: 2000, required: true, full: true,
        value: idea ? contentMeta(i.id).brief || i.title : "", placeholder: "e.g. Shorter, and mention Riyadh" }],
      submitLabel: idea ? "Save idea" : "Remake it",
      submit: (v) => workflow("request-changes", { note: v.note }),
    });
    return;
  }
  if (action === "set-format") {
    const format = data.format;
    if (!format || format === (contentRhythmPost(i.id)?.format || "single")) return;
    await run(() => workflow("set-format", { format }), format === "carousel" ? "This post will be a carousel." : "This post will be a single image.").catch(() => {});
    return;
  }
  if (action === "retry-publishing") {
    const unsure = ["sending","uncertain"].includes(contentMeta(i.id).publish_state);
    if (!confirm(unsure ? "Check the Facebook Page first. Have you confirmed this post is NOT already published? Confirming allows one new scheduled publishing attempt." : "Retry publishing this approved post to the connected Facebook Page?")) return;
    await run(()=>workflow(action,{confirmed_unposted:unsure}),"A new publishing attempt is queued; the worker must be enabled.").catch(()=>{});
    return;
  }
  if (["approve-idea","approve-final"].includes(action)) {
    await run(async () => action === "approve-final" ? api(`/api/growth/content/${i.id}/approve-final?revision=${i.revision}`, isCarousel(i) ? {method:"POST",headers:{"Content-Type":"application/x-png-list"},body:await slideList(i)} : {method:"POST",headers:{"Content-Type":"image/png"},body:await cardPng(i)}) : workflow(action), action === "approve-idea" ? "Idea approved. The agent is making the caption and graphic; it comes back here for your final approval." : () => approvedText(i))
      .then(() => { S.openPost = waitingPosts(i.service)[0]?.id ?? null; render(); }).catch(() => {});
    return;
  }
  if (action === "generate-content") {
    if (!confirm("Generate a caption and graphic card? This uses one Gemini request within the monthly cap and replaces the current caption. Nothing is published.")) return;
    await run(async () => {
      const output = await api("/api/growth/output-draft", { method: "POST", body: JSON.stringify({ service: i.service, kind: i.channel.toLowerCase(), item_id: i.id, revision: i.revision }) });
      S.contentStep = "review";
      return output;
    }, "Caption and graphic card prepared for review.").catch(() => {});
    return;
  }
  if (action === "review-content" || action === "unschedule-content") {
    await run(() => workflow(action === "review-content" ? "review" : "unschedule"), action === "review-content" ? "Reviewed. The draft is ready for approval." : "Publishing reminder removed.").catch(() => {});
    return;
  }
  if (action === "schedule-content") {
    const m = contentMeta(id);
    const local = m.scheduled_at ? new Date(new Date(m.scheduled_at).getTime() + 330 * 60000).toISOString().slice(0, 16) : "";
    openEditor({ title: "Schedule a publishing reminder", help: "All times are India Standard Time (IST). This saves a reminder only. Publish manually through your company account; no social account is connected.",
      fields: [{ name: "when", label: "Publishing date and time (IST)", type: "datetime-local", value: local, required: true, full: true }],
      submitLabel: "Save reminder", submit: (v) => workflow("schedule", { scheduled_at: v.when + ":00+05:30" }),
    }); return;
  }
  if (action === "record-post" || action === "content-results") {
    const m = contentMeta(id);
    openEditor({ title: action === "record-post" ? "Record a published post" : "Track post results", help: "Record only a post you have actually published. Links and results are entered by your team; platform delivery and analytics are not verified by this app.",
      fields: [
        { name: "posted_url", label: "Published post link", type: "url", value: m.posted_url || "", max: 2000, optional: true, full: true },
        { name: "result_notes", label: "Observed results / notes", type: "textarea", value: m.result_notes || "", rows: 4, max: 3000, optional: true },
      ], submitLabel: action === "record-post" ? "Confirm published and record" : "Save results",
      submit: (v) => workflow(action === "record-post" ? "record-post" : "results", v),
    }); return;
  }
  if (action === "graphic-png") {
    try {
      const target = URL.createObjectURL(await cardPng(i)), link = document.createElement("a");
      link.href = target; link.download = `voxel1-${i.id}-graphic-draft.png`; link.click();
      setTimeout(() => URL.revokeObjectURL(target), 10000);
    } catch (error) { notice(error.message, true); }
    return;
  }
  if (action === "facebook-publish") {
    const m = contentMeta(id), unsure = ["uncertain", "sending"].includes(m.publish_state);
    if (!confirm(`Publish “${i.title}” to the Facebook Page now? The approved caption and graphic will be posted publicly.`)) return;
    if (unsure && !confirm("The last attempt may already be on the Page. Have you checked the Facebook Page and confirmed this post is NOT there?")) return;
    await run(async () => api(`/api/growth/content/${id}/facebook/publish?revision=${i.revision}${unsure ? "&confirm_unposted=1" : ""}`,
      { method: "POST", headers: { "Content-Type": "image/png" }, body: await cardPng(i) }), (r) => r.message).catch(() => {});
    return;
  }
  if (action === "apply-room") {
    if (!confirm("Apply this approved draft to the internal room outline? Review any existing notes first. It will not be shared externally.")) return;
    await run(() => api("/api/growth/apply-room", { method: "POST", body: JSON.stringify({ item_id: i.id, revision: i.revision, room_updated_at: detail(i.lead_id).updated_at || "" }) }), (r) => r.message).catch(() => {});
    return;
  }
  if (action === "outlook-send") {
    const o = S.growth.outlook;
    if (!o?.connected || !o.tested) { S.page = "outlook"; render(); return; }
    const l = lead(i.lead_id) || (pbClientOf(i.id)?.email ? { email: pbClientOf(i.id).email, country: pbClientOf(i.id).country } : null);
    if (!l?.email) { notice("This lead has no business email. Review the contact first.", true); return; }
    const zones = { "Saudi Arabia": "Asia/Riyadh", "UAE": "Asia/Dubai", "India": "Asia/Kolkata", "Singapore": "Asia/Singapore" };
    openEditor({ title: "Send approved email with Outlook", help: `From ${esc(o.sender)} to ${esc(l.email)}. Review the approved text before queuing. The server submits during 09:00–17:00 weekdays in the chosen timezone. An approved draft is sent only when you explicitly queue it here.`,
      fields: [
        { name: "recipient", label: "Confirm recipient email", value: l.email, required: true },
        { name: "timezone", label: "Recipient timezone (e.g. Asia/Riyadh or America/New_York)", value: zones[l.country] || "", required: true, full: true },
        { name: "permission", label: "I have verified permission to contact this recipient", type: "select", options: [["no", "Not confirmed"], ["yes", "Yes, permission verified"]], value: "no", required: true, full: true },
      ], submitLabel: "Queue approved email",
      submit: (v) => api("/api/outlook/queue", { method: "POST", body: JSON.stringify({ item_id: i.id, revision: i.revision, recipient: v.recipient, timezone: v.timezone, permission_confirmed: v.permission === "yes" }) }),
    }); return;
  }
  if (action === "toggle") { S.open[id] = !S.open[id]; render(); return; }
  if (action === "edit") { itemEditor(i.kind, i.service, i); return; }
  if (action === "copy") {
    try { await navigator.clipboard.writeText(i.body); notice("Draft text copied. Paste it into your own email or social account to send it."); }
    catch { S.open[id] = true; render(); notice("Copying is blocked in this browser. The text is shown so you can select and copy it.", true); }
    return;
  }
  if (action === "download") {
    const blob = new Blob([`${i.title}\n\n${i.body}\n`], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${i.title.replace(/[^\w\- ]+/g, "").trim().slice(0, 60) || "draft"}.txt`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return;
  }
  const messages = {
    approve: i.kind === "content" ? "Content approved. Set a publishing reminder or publish manually." : "Draft approved. Choose Send with Outlook or send manually; approval alone sends nothing.",
    reject: i.kind === "task" ? "Task skipped." : i.kind === "content" ? "Rejected. It is in the Rejected tab if you change your mind." : "Draft rejected.",
    complete: i.kind === "task" ? "Task marked done." : `Recorded as ${i.kind === "content" ? "posted" : "sent"} by you.`,
    reopen: i.kind === "content" ? "Back in To review." : "Reopened.",
  };
  if (action === "complete" && i.kind !== "task" && !confirm(`Record “${i.title}” as ${i.kind === "content" ? "posted" : "sent"}? Only do this after you have actually ${i.kind === "content" ? "posted" : "sent"} it yourself.`)) return;
  // An email decided in the Emails review screen: the next one simply appears, no message (sir, 26 Nov).
  const quiet = i.kind === "outreach" && ["approve", "reject"].includes(action) && ["emails", "playbook"].includes(section());
  await run(() => api(`/api/growth/items/${id}`, { method: "PATCH", body: JSON.stringify({ action, revision: i.revision }) }), quiet ? null : messages[action]).catch(() => {});
}

async function openLead(serviceId, leadId) {
  S.page = "service"; S.sel = serviceId; S.lead = leadId;
  render();
  window.scrollTo({ top: 0 });
  try { S.history[leadId] = await api(`/api/services/${serviceId}/leads/${leadId}/history`); }
  catch (error) { S.history[leadId] = []; notice(error.message, true); }
  render();
}

function openIcp() {
  const icp = S.icp[S.sel], form = $("icp-form");
  for (const name of ["name", "notes", "employee_min", "employee_max", "titles", "keywords", "exclusions", "goal"]) form.elements[name].value = icp[name] ?? "";
  form.querySelectorAll('[name="categories"]').forEach((b) => { b.checked = (icp.categories || []).includes(b.value); });
  const fixed = ["USA", "UAE", "Saudi Arabia", "India", "Singapore"];
  form.querySelectorAll('[name="countries"]').forEach((b) => { b.checked = icp.countries.includes(b.value); });
  form.elements.other_countries.value = icp.countries.filter((c) => !fixed.includes(c)).join(", ");
  $("icp-title").textContent = `Edit ICP: ${svc(S.sel).name}`;
  $("icp-updated").textContent = icp.updated_at ? `Last saved ${new Date(icp.updated_at).toLocaleString()}` : "";
  $("icp-error").hidden = true;
  $("icp-dialog").showModal();
}

function icpPayload() {
  const form = $("icp-form");
  const chosen = [...form.querySelectorAll('[name="countries"]:checked')].map((b) => b.value);
  const other = form.elements.other_countries.value.split(",").map((x) => x.trim()).filter(Boolean);
  return {
    name: form.elements.name.value.trim(), notes: form.elements.notes.value.trim(),
    categories: [...form.querySelectorAll('[name="categories"]:checked')].map((b) => b.value),
    countries: [...chosen, ...other], employee_min: form.elements.employee_min.value, employee_max: form.elements.employee_max.value,
    titles: form.elements.titles.value.trim(), keywords: form.elements.keywords.value.trim(), exclusions: form.elements.exclusions.value.trim(), goal: form.elements.goal.value.trim(),
  };
}

async function search() {
  const id = S.sel, icp = S.icp[id];
  let body = {};
  if (icp.search_mode === "Apollo + Brave") {
    S.budget = await api("/api/budget");
    const b = S.budget;
    if (!b.allowed) { render(); notice(`Search not started: ${b.blocked_reasons.join(" ")}`, true); return; }
    const counts = Object.entries({ apollo: "Apollo", brave: "Brave", gemini: "Gemini" }).filter(([k]) => b.estimate[k]).map(([k, n]) => `${n} ${b.estimate[k]}`).join(", ");
    if (!confirm(`Search ${svc(id).name} companies in ${icp.countries.join(", ")}?\n\nThis may send up to: ${counts} provider requests. Providers may charge credits for them.`)) { notice("Search cancelled. No provider requests were sent."); return; }
    body = { confirmed: true, estimate: b.estimate };
  } else if (!confirm(`Search OpenStreetMap city samples for ${svc(id).name}? This uses the free public map service.`)) return;
  notice("Searching companies and checking public website evidence. This can take a few minutes.");
  await run(() => api(`/api/services/${id}/discover`, { method: "POST", body: JSON.stringify(body) }), (r) => {
    const parts = [`${r.source}: found ${r.found} candidate${r.found === 1 ? "" : "s"}, ${r.added} new.`];
    if (r.skipped_reviewed) parts.push(`Skipped ${r.skipped_reviewed} already in your leads.`);
    if (r.warnings?.length) parts.push(`Some checks failed: ${r.warnings.join(" ")}`);
    if (r.usage) parts.push(`Requests sent: ${Object.entries(r.usage.actual).filter(([, n]) => n).map(([k, n]) => `${k} ${n}`).join(", ") || "none"}.`);
    return parts.join(" ");
  }).catch((error) => { if (error.budget) { S.budget = error.budget; render(); } });
}

// Add a lead: one short page, the same from the Playbook + and from Leads. Only the company name is needed.
function addCompany() {
  S.addBack = { page: S.page, view: S.view, sub: S.sub };
  S.page = "addlead"; S.pbAdd = null; S.menu = false; window.scrollTo({ top: 0 }); render(); $("al-company")?.focus();
}
function addLeadPage() {
  const pick = "auto", ap = S.alPlay;
  const f = (name, label, attrs = "", half = false) => `<label${half ? ' class="half"' : ""}><span>${label}</span><input name="${name}" ${attrs} autocomplete="off"></label>`;
  return pbShell("Add a lead", "", `<form class="pb-form pb-leadf" id="al-form" novalidate>
    ${ap ? `<div class="pb-fgrp"><span class="pb-fl">For</span><p class="pb-hint" style="margin:0">Play ${esc(ap.code)}${ap.title ? ` · engaged with “${esc(ap.title)}”` : ap.via === "post" ? " · engaged with a post" : ""}</p></div>` : ""}
    ${f("company", "Company name", 'id="al-company" required maxlength="200" enterkeyhint="next"')}
    ${f("contact_name", "Person's full name", 'required maxlength="200" enterkeyhint="next"')}
    ${f("phone", "Phone or WhatsApp", 'type="tel" maxlength="100" inputmode="tel"')}
    ${f("email", "Email", 'type="email" maxlength="254" inputmode="email" autocapitalize="off" spellcheck="false"')}
    <p class="pb-hint pb-fnote">A lead is a person: the company and their first and last name are needed. Add the phone or email if you have it.</p>
    <details class="pb-more"><summary>More details</summary><div class="pb-form pb-leadf">
    ${ap ? "" : `<div class="pb-fgrp"><span class="pb-fl">For</span><div class="pb-chips" role="radiogroup" aria-label="Offering"><label class="pb-chip"><input type="radio" name="service" value="auto" ${pick === "auto" ? "checked" : ""}><span>Playbook decides</span></label>${SERVICES.map((x) => `<label class="pb-chip"><input type="radio" name="service" value="${x.id}" ${x.id === pick ? "checked" : ""}><span>${esc(x.name)}</span></label>`).join("")}</div></div>`}
    ${f("contact_title", "Role", 'maxlength="200"')}
    ${f("found_by", "Found by", 'maxlength="100" placeholder="e.g. Kunal Arora"')}
    ${f("country", "Country", 'maxlength="100"', true)}${f("city", "City", 'maxlength="100"', true)}
    ${f("website", "Website", 'maxlength="500" inputmode="url" autocapitalize="off" spellcheck="false"')}
    </div></details>
    <p class="pb-hint pb-ferr" id="al-err" hidden></p>
    <div class="pb-btns"><button type="button" class="pb-btn" data-act="al-close">Cancel</button><button type="submit" class="pb-btn pri">Add lead</button></div>
  </form>`);
}

function reviewEditor(l, decision) {
  const reasons = Object.entries(S.icp[l.service].review_reasons).filter(([code]) => decision === "archived" || code !== "no_current_need");
  openEditor({
    title: `${decision === "rejected" ? "Reject" : "Archive"} ${l.company}`,
    help: `${decision === "rejected" ? "Rejected" : "Archived"} leads leave the active list and later searches skip them. Nothing is deleted; you can restore it.`,
    fields: [
      { name: "reason", label: "Reason", type: "select", required: true, options: [["", "Choose a reason"], ...reasons], value: decision === "archived" ? "no_current_need" : "", full: true },
      { name: "notes", label: "Note", type: "textarea", rows: 3, max: 500, optional: true },
    ],
    submitLabel: decision === "rejected" ? "Reject" : "Archive",
    submit: (values) => api(`/api/services/${l.service}/leads/${l.id}/review`, { method: "PATCH", body: JSON.stringify({ decision, ...values }) }),
  });
}

async function act(el) {
  const d = el.dataset;
  if (d.act?.startsWith("ag-") && d.act !== "ag-open") { await agentAct(d); return; }
  if (d.act?.startsWith("own-")) { await ownAct(d); return; }
  const s = svc(S.sel);
  if (el.id === "outlook") { S.page = "outlook"; S.lead = null; render(); return; }
  if (el.id === "approvals") { S.menu = false; S.page = "service"; S.view = "playbook"; S.sub = null; S.pbTab = "wait"; S.lead = null; S.review = false; window.scrollTo({ top: 0 }); render(); return; }
  if (el.id === "theme") {
    const dark = $("theme").textContent === "Dark mode";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    try { localStorage.setItem("voxel1-theme", dark ? "dark" : "light"); } catch { /* preference not saved */ }
    render(); return;
  }
  if (el.id === "pause-all") {
    const on = !settings("global").paused;
    if (on && !confirm("Pause both workspaces? New searches, approvals and task completion are blocked until you resume. A search already running is not cancelled.")) return;
    await run(() => api("/api/growth/settings/global", { method: "PUT", body: JSON.stringify({ paused: on }) }), on ? "Both workspaces paused." : "Workspaces resumed.").catch(() => {});
    return;
  }
  if (d.close) { $(d.close).close(); return; }
  if (d.sel) { S.page = "service"; S.sel = d.sel; S.lead = null; S.q = ""; S.lf = "active"; S.openPost = null; render(); return; }
  if (d.contentStep) { S.contentStep = d.contentStep; render(); return; }
  if (d.view) { S.review = false; S.menu = false; S.page = "service"; S.view = d.view; S.sub = d.sub || null; S.subTab = d.tab || null; S.companyOpen = null; S.evOpen = null; S.teamOpen = null; if (d.lf) S.lf = d.lf; if (d.view === "playbook") { S.pbPlay = null; S.pbTab = "plays"; } S.lead = null; S.leadOpen = null; S.leadTools = false; S.pbOpen = null; S.outOpen = null; window.scrollTo({ top: 0 }); render(); return; }
  if (d.goto) { const [sid, lid] = d.goto.split(":"); openLead(sid, Number(lid)); return; }
  if (d.lead) { openLead(S.sel, Number(d.lead)); return; }
  if (d.lf) { S.lf = d.lf; S.leadPage = 1; render(); return; }
  // Offering filter on the one Leads list; picking one also makes it the offering "Find new companies" searches for.
  if (d.lsvc) { S.lsvc = d.lsvc; if (d.lsvc !== "all") S.sel = d.lsvc; S.leadPage = 1; render(); return; }
  if (d.lpage) { S.leadPage = Number(d.lpage); render(); window.scrollTo({ top: 0 }); return; }
  if (d.lday !== undefined) { S.leadDay = d.lday === "all" ? "" : d.lday; S.leadPage = 1; render(); return; }
  if (d.lopen) {
    S.leadOpen = Number(d.lopen); S.leadMore = null; S.listY = window.scrollY;
    // Opening a new lead clears its green dot for everyone (on the screen at once, then saved).
    const opened = mergedLeads().find((l) => l.id === S.leadOpen);
    if (opened?.new) {
      for (const s of SERVICES) for (const l of allLeads(s.id)) if (l.person === opened.person) l.new = false;
      api("/api/growth/lead-seen", { method: "PUT", body: JSON.stringify({ person: opened.person }) }).catch(() => {});
    }
    render(); window.scrollTo({ top: 0 }); return;
  }
  if (d.email) {
    // "Add to email list": Approve or Reject; tapping the chosen one again takes it back to undecided.
    const l = mergedLeads().find((x) => x.person === d.person), next = l && emailDecision(l) === d.email ? "" : d.email;
    // Deciding inside a profile shows the next lead of the same section at once (sir, 26 Nov: no status message);
    // the decision is saved in the background and only a failure is shown.
    const section = S.lf || "active", inProfile = Boolean(S.leadOpen);
    const queue = inProfile ? reviewQueue(section) : [];
    const after = queue.slice(queue.findIndex((x) => x.person === d.person) + 1).find((x) => x.person !== d.person);
    for (const sv of SERVICES) for (const x of allLeads(sv.id)) if (x.person === d.person) {
      x.email_list = next;
      if (next === "approved" && x.review_reason !== "no_contact") x.review_decision = "active";
      if (next && S.leadStates?.states) S.leadStates.states[x.id] = next;  // shown at once; the server's answer follows
    }
    if (inProfile) {
      S.leadOpen = after ? after.id : null; S.leadMore = null;
      if (after?.new) { for (const sv of SERVICES) for (const x of allLeads(sv.id)) if (x.person === after.person) x.new = false;
        api("/api/growth/lead-seen", { method: "PUT", body: JSON.stringify({ person: after.person }) }).catch(() => {}); }
    }
    render();
    if (inProfile) window.scrollTo({ top: after ? 0 : S.listY || 0 });
    api("/api/growth/lead-email", { method: "PUT", body: JSON.stringify({ person: d.person, decision: next }) })
      .then((out) => { if (out?.lead_states) { S.leadStates = out.lead_states; render(); } })
      .catch(async (error) => { notice(`Couldn't save the decision for ${l?.contact_name || "this lead"}: ${error.message}`, true); await load().catch(() => {}); render(); });
    return;
  }
  if (d.act === "lead-tools") { S.leadTools = true; S.leadOpen = null; render(); window.scrollTo({ top: 0 }); return; }
  if (d.act === "lead-tools-close") { S.leadTools = false; render(); window.scrollTo({ top: 0 }); return; }
  if (d.tsvc) { S.sel = d.tsvc; render(); return; }
  if (d.af) { const [k, v] = d.af.split(":"); S.af[k] = v; render(); return; }
  if (d.item) {
    if (d.next !== undefined) S.pbOpen = d.next || null;
    if (S.review) window.scrollTo({ top: 0 });
    // In the one-post view, a decision that went through moves on to the next post.
    const id = Number(d.id), before = FEED_DECISIONS.includes(d.item) && el.closest(".rf-card") ? item(id) : null;
    const list = before ? feedList() : [], after = list[list.findIndex((i) => i.id === id) + 1];
    await itemAction(d.item, id, d);
    const now = item(id);
    if (before && after && (now?.revision !== before.revision || now?.state !== before.state)) { S.feedCur = after.id; render(); }
    return;
  }
  if (d.stage) {
    const det = detail(S.lead);
    await run(() => api(`/api/growth/leads/${S.lead}`, { method: "PUT", body: JSON.stringify({ service: S.sel, stage: d.stage, owner: det.owner, room_notes: det.room_notes }) }), `Stage set to ${STAGE_NAMES[d.stage]}.`).catch(() => {});
    return;
  }
  switch (d.act) {
    case "review-output": {
      const output = item(Number(d.output));
      if (!output) { notice("Refresh to load this output."); return; }
      S.sel = output.service; S.open[output.id] = true;
      if (output.kind === "brief") { S.page = "approvals"; S.lead = null; S.af = { p: "all", s: output.service, t: "Brief", show: true }; }
      else { S.page = "service"; S.lead = output.lead_id || null; S.view = output.kind === "content" ? "content" : output.kind === "outreach" ? "emails" : "leads"; }
      render(); return;
    }
    case "outlook-connect": {
      try {
        const result = await api("/api/outlook/connect", { method: "POST", body: "{}" });
        window.location.assign(result.url);
      } catch (error) { notice(error.message, true); }
      return;
    }
    case "seller-connect": {
      try {
        const result = await api("/api/outlook/connect", { method: "POST", body: JSON.stringify({ seller: Number(d.id) }) });
        window.location.assign(result.url);
      } catch (error) { notice(error.message, true); }
      return;
    }
    case "seller-test": await run(() => api("/api/outlook/test", { method: "POST", body: JSON.stringify({ seller: Number(d.id) }) }), (r) => r.message).catch(() => {}); return;
    case "team-open": case "team-add": case "team-person":
      S.page = "team"; S.teamOpen = d.act === "team-person" ? Number(d.id) : null; S.teamAdd = d.act === "team-add"; S.teamConfirm = null; S.menu = false;
      window.scrollTo({ top: 0 }); render(); if (S.teamAdd) $("tm-name")?.focus(); return;
    case "team-add-cancel": S.teamAdd = false; render(); return;
    case "team-confirm": S.teamConfirm = d.v || null; render(); return;
    case "team-play": {
      const mine = S.pb?.play_sellers?.[d.code] === Number(d.id);
      await run(() => api(`/api/playbook/plays/${encodeURIComponent(d.code)}/seller`, { method: "POST", body: JSON.stringify({ seller: mine ? "none" : Number(d.id) }) }), null).catch(() => {});
      return;
    }
    case "team-remove":
      await run(async () => { await api(`/api/playbook/sellers/${d.id}/remove`, { method: "POST", body: "{}" }); S.teamOpen = null; S.teamConfirm = null; }, null).catch(() => {});
      return;
    case "seller-disconnect":
      await run(async () => { const r = await api("/api/outlook/disconnect", { method: "POST", body: JSON.stringify({ seller: Number(d.id) }) }); S.teamConfirm = null; return r; }, (r) => r.message).catch(() => {});
      return;
    case "seller-state": await run(() => api(`/api/playbook/sellers/${d.id}`, { method: "POST", body: JSON.stringify({ state: d.state }) }), null).catch(() => {}); return;
    case "px-seller":
      if (S.pb?.play_sellers?.[d.code] === Number(d.id)) return;
      await run(() => api(`/api/playbook/plays/${encodeURIComponent(d.code)}/seller`, { method: "POST", body: JSON.stringify({ seller: Number(d.id) }) }), null).catch(() => {});
      return;
    case "outlook-test":
      if (confirm(`Send a test email from ${S.growth.outlook.sender} to the same address?`)) await run(() => api("/api/outlook/test", { method: "POST", body: "{}" }), (r) => r.message).catch(() => {});
      return;
    case "outlook-disconnect":
      if (confirm("Disconnect Outlook and cancel queued emails? A submission already in flight may finish.")) await run(() => api("/api/outlook/disconnect", { method: "POST", body: "{}" }), (r) => r.message).catch(() => {});
      return;
    case "outlook-cancel":
      await run(() => api("/api/outlook/cancel", { method: "POST", body: JSON.stringify({ id: d.queue }) }), (r) => r.message).catch(() => {});
      return;
    case "back": S.lead = null; S.view = "leads"; render(); return;
    case "dl-toggle": {
      const on = !S.growth.daily_leads.enabled;
      const time = $("dl-time")?.value || S.growth.daily_leads.time;
      await run(() => api("/api/growth/daily-leads", { method: "PUT", body: JSON.stringify({ enabled: on, time }) }),
        on ? `Daily lead search is on: 5 leads a day after ${time}.` : "Daily lead search is off.").catch(() => {});
      return;
    }
    case "dl-run": {
      notice("Searching for today's 5 leads. This can take a few minutes.");
      await run(() => api("/api/growth/daily-leads/run", { method: "POST", body: "{}" }), (r) =>
        r.state === "done" ? `${r.added} new lead${r.added === 1 ? "" : "s"} added. Gemini checks them in the next few minutes.` : r.message).catch(() => {});
      return;
    }
    case "fit-check": {
      notice("Asking Gemini which offerings fit, up to 10 leads. This can take a minute.");
      await run(() => api("/api/growth/lead-fit/check", { method: "POST", body: "{}" }), (r) =>
        `Gemini checked ${r.checked} lead${r.checked === 1 ? "" : "s"}${r.failed ? `, ${r.failed} could not be checked (tried again tomorrow)` : ""}. ${r.left} left.${r.stopped ? " " + r.stopped : ""}`).catch(() => {});
      return;
    }
    case "pause": {
      const on = !settings(s.id).paused;
      await run(() => api(`/api/growth/settings/${s.id}`, { method: "PUT", body: JSON.stringify({ paused: on }) }), on ? `${s.name} paused.` : `${s.name} resumed.`).catch(() => {});
      return;
    }
    case "approvals": S.page = "approvals"; S.lead = null; render(); return;
    case "refresh-jobs": await run(async () => {}, "Results refreshed.").catch(() => {}); return;
    case "retry-draft":
      if (!confirm("Retry this failed draft once? It may use one additional Gemini request. Existing outputs are checked first, daily/monthly caps still apply, and nothing will be sent.")) return;
      await run(() => api("/api/growth/retry-draft", { method: "POST", body: JSON.stringify({ service: d.service, day: d.day, job: d.job, failure_token: d.token, confirmed: true }) }), (r) => r.message).catch(() => {});
      return;
    case "edit-goal":
    case "campaign": {
      const c = S.growth.campaigns.find((c) => c.service === s.id);
      const t = c?.targeting || S.icp[s.id];
      const st = settings(s.id);
      const year = Number(today().slice(0, 4)), month = Number(today().slice(5, 7));
      openEditor({ title: `${s.name}: Sales Goal`, help: "Complete draft rhythm runs the offering's timed research, mapping, room, outreach, partner, follow-up, customer and social workflows. All outputs remain drafts. Each AI attempt and research query uses the existing monthly budgets. Provide real target/partner/customer inputs below; missing inputs are shown instead of invented. Legacy campaigns keep their previous mode until saved. Times are IST.",
        fields: [
          { name: "goal", label: "Quarterly target (won sales)", type: "number", min: 0, value: st.goal, required: true },
          { name: "quarter", label: "Sales quarter (YYYY-Q1 to YYYY-Q4)", value: c?.quarter || `${year}-Q${Math.ceil(month / 3)}`, required: true, max: 7 },
          { name: "strategy", label: "Strategy", type: "textarea", rows: 3, max: 1000, value: st.strategy, full: true },
          { name: "full_rhythm", label: "Complete draft rhythm", type: "select", options: [["no", "Keep current discovery / selected drafting"], ["yes", "Automate all rhythm activities up to review drafts"]], value: c?.full_rhythm ? "yes" : "no", full: true },
          { name: "objective", label: "Service focus and campaign objective", value: c?.objective || t.goal || "", required: true, max: 500, full: true },
          { name: "countries", label: "Target countries", type: "checks", options: TARGET_COUNTRIES, value: t.countries, required: true },
          { name: "industries", label: "Industries (comma separated: architecture, construction, engineering, real_estate, education)", value: t.categories.join(", "), required: true, full: true },
          { name: "service_focus", label: "Required service focus (every outbound draft must name it, e.g. Scan-to-BIM; comma-separate only if all phrases are required)", value: c?.service_focus || "", max: 200, optional: true, full: true },
          { name: "keywords", label: "Optional search keywords (discovery and research only; not a drafting requirement)", value: t.keywords, max: 500 },
          { name: "titles", label: "Decision-maker roles", value: t.titles, max: 500 },
          { name: "employee_min", label: "Minimum company size", type: "number", value: t.employee_min, optional: true },
          { name: "employee_max", label: "Maximum company size", type: "number", value: t.employee_max, optional: true },
          { name: "exclusions", label: "Exclude keywords", value: t.exclusions || "", max: 500, optional: true },
          { name: "target_accounts", label: "Named target accounts (one company per line)", type: "textarea", rows: 3, max: 3000, value: c?.target_accounts || "", optional: true, full: true },
          { name: "partner_enabled", label: "Partner activity (optional)", type: "select", options: [["no", "Disabled — partners not required"], ["yes", "Enable partner drafting"]], value: c?.partner_enabled === false ? "no" : "yes" },
          { name: "partner_accounts", label: "PMC / consultant / academic partners (only if partner activity is enabled)", type: "textarea", rows: 2, max: 3000, value: c?.partner_accounts || "", optional: true, full: true },
          { name: "existing_clients", label: "Actual existing clients (names matching saved leads; Training: VITALS/XIM clients)", type: "textarea", rows: 2, max: 3000, value: c?.existing_clients || "", optional: true, full: true },
          { name: "warm_paths", label: "Known introduction paths supplied by your team", type: "textarea", rows: 2, max: 3000, value: c?.warm_paths || "", optional: true, full: true },
          { name: "approved_proof", label: "Approved project proof / trainee story facts for social content", type: "textarea", rows: 3, max: 3000, value: c?.approved_proof || "", optional: true, full: true },
          { name: "proof_consent", label: "Permission to use the supplied proof/story publicly", type: "select", options: [["no", "Not confirmed — educational alternatives only"], ["yes", "Confirmed for the supplied facts"]], value: c?.proof_consent ? "yes" : "no", full: true },
          { name: "start", label: "Start date (IST)", type: "date", value: c?.start || today(), required: true },
          { name: "end", label: "End date (blank = ongoing)", type: "date", value: c?.end || "", optional: true },
          { name: "search_time", label: "Daily discovery (IST)", type: "time", value: c?.search_time || "06:00", required: true },
          { name: "draft_time", label: "Daily drafts (IST)", type: "time", value: c?.draft_time || (s.id === "bim" ? "09:00" : "10:00"), required: true },
          { name: "auto_rooms", label: "AI lead-room drafts", type: "select", options: [["no", "Manual only"], ["yes", "Prepare automatically for screened leads"]], value: c?.auto_rooms ? "yes" : "no" },
          { name: "auto_linkedin", label: "AI LinkedIn text drafts", type: "select", options: [["no", "Manual only"], ["yes", "Prepare daily target automatically"]], value: c?.auto_linkedin ? "yes" : "no" },
          ...["LinkedIn", "Instagram", "Facebook"].map((channel) => ({ name: `posts_${channel}`, label: `${channel} posts per day (0–10)`, type: "number", min: 0, value: c?.content_targets?.[channel] || 0, required: true })),
        ], submitLabel: "Save Sales Goal and activate",
        submit: (v) => api(`/api/growth/campaign/${s.id}`, { method: "PUT", body: JSON.stringify({ ...v, goal: Number(v.goal), accept_budget: true, auto_rooms: v.auto_rooms === "yes", auto_linkedin: v.auto_linkedin === "yes", full_rhythm: v.full_rhythm === "yes", proof_consent: v.proof_consent === "yes", partner_enabled: v.partner_enabled === "yes",
          content_targets: Object.fromEntries(["LinkedIn", "Instagram", "Facebook"].map((channel) => [channel, Number(v[`posts_${channel}`])])),
          targeting: { ...t, categories: v.industries.split(",").map((x) => x.trim()).filter(Boolean), countries: v.countries.split(",").map((x) => x.trim()).filter(Boolean), keywords: v.keywords, titles: v.titles, exclusions: v.exclusions, employee_min: v.employee_min, employee_max: v.employee_max, goal: v.objective } }) }),
      }); return;
    }
    case "new-task": itemEditor("task", s.id); return;
    case "demo-refresh": refreshDemoIdeas(s.id); render(); return;
    case "demo-expand": { const key = `${d.stageKey}:${d.demo}`; (S.demoOpen ||= {})[key] = !S.demoOpen[key]; render(); return; }
    case "demo-add": demoIdeaEditor(s); return;
    case "demo-approve": case "demo-unapprove": case "demo-edit": case "demo-remove":
    case "demo-final": case "demo-unfinal": case "demo-prompt": case "demo-image":
    case "demo-publish": case "demo-unpublish": case "demo-schedule": {
      const list = demoIdeas(s.id), idea = list.find((i) => String(i.id) === d.demo);
      if (!idea) return;
      if (d.act === "demo-edit") { demoIdeaEditor(s, idea); return; }
      if (d.act === "demo-prompt") { demoPromptEditor(idea); return; }
      if (d.act === "demo-schedule") { demoScheduleEditor(idea); return; }
      if (d.act === "demo-remove") list.splice(list.indexOf(idea), 1);
      else if (d.act === "demo-publish" || d.act === "demo-unpublish") idea.publishedAt = d.act === "demo-publish" ? istNow() : "";
      else if (d.act === "demo-image") { idea.imgSeed = (idea.imgSeed || 0) + 1; idea.finalApproved = false; }
      else if (d.act === "demo-final" || d.act === "demo-unfinal") { idea.finalApproved = d.act === "demo-final"; if (S.demoOpen) S.demoOpen[`graphics:${idea.id}`] = false; }
      else {
        idea.approved = d.act === "demo-approve";
        if (!idea.approved) idea.finalApproved = false;
        if (S.demoOpen) S.demoOpen[`ideas:${idea.id}`] = false;
        // Suggested times follow the late approval; times you typed yourself stay as written.
        if (!idea.manual) { idea.baseTime ||= idea.time; idea.time = idea.approved ? addMin(idea.baseTime, recordDemoShift(s.id)) : idea.baseTime; }
      }
      if (!idea.finalApproved) idea.publishedAt = "";
      saveDemo(); render(); return;
    }
    case "post": { const id = Number(d.post); S.openPost = S.openPost === id ? null : id; render(); return; }
    case "feed-nav": S.feedNav = !S.feedNav; render(); return;
    case "menu": S.menu = !S.menu; render(); return;
    case "em-tab": S.emTab = d.tab; S.emOpen = null; S.emCur = null; window.scrollTo({ top: 0 }); render(); return;
    case "out-ch": S.outCh = d.tab; S.outOpen = null; S.pbOpen = null; window.scrollTo({ top: 0 }); render(); return;
    case "sub-tab": S.subTab = d.tab; S.pbOpen = null; S.outOpen = null; window.scrollTo({ top: 0 }); render(); return;
    case "touch": await run(async () => { S.pb = await api("/api/playbook/touch", { method: "POST", body: JSON.stringify({ lead_id: Number(d.id), channel: d.ch, state: d.state }) }); }, null).catch(() => {}); return;
    case "wa-open": {
      const l = phoneLeads().find((x) => String(x.id) === d.id); if (!l) return;
      const digits = String(l.contact_phone || l.phone).replace(/[^\d]/g, "");
      window.open(`https://wa.me/${digits}?text=${encodeURIComponent(waMessage(l))}`, "_blank", "noopener");
      await run(async () => { S.pb = await api("/api/playbook/touch", { method: "POST", body: JSON.stringify({ lead_id: l.id, channel: "whatsapp", state: "sent" }) }); }, null).catch(() => {});
      return;
    }
    case "out-open": S.outOpen = S.outOpen === Number(d.id) ? null : Number(d.id); render(); return;
    case "em-open": S.emOpen = S.emOpen === Number(d.id) ? null : Number(d.id); render(); return;
    case "leads-earlier": S.leadsEarlier = true; render(); return;
    case "pb-tab": S.pbTab = d.tab; window.scrollTo({ top: 0 }); render(); return;
    case "pb-review": S.review = true; S.revSkip = []; S.revTotal = pbWaiting().filter((w) => !w.c).length; window.scrollTo({ top: 0 }); render(); return;
    case "pb-review-end": S.review = false; S.revSkip = []; S.revTotal = 0; render(); return;
    case "pb-review-skip": S.revSkip = [...(S.revSkip || []), d.key]; window.scrollTo({ top: 0 }); render(); return;
    // Rules (with the quarter's goal) open from the menu (sir, 30 Nov).
    case "pb-rules-open": S.menu = false; S.page = "service"; S.view = "playbook"; S.sub = "plays"; S.pbPlay = null; S.pbTab = "plays"; S.pbRules = true; S.pbAdd = null; S.pbRuleArea = d.area || S.pbRuleArea || null; window.scrollTo({ top: 0 }); render(); return;
    case "pb-rules": S.pbRules = !S.pbRules; S.pbAdd = null; S.pbRuleEdit = null; render(); return;
    case "pb-open": S.pbOpen = S.pbOpen === d.key ? null : d.key; render(); return;
    case "pb-play": S.pbPlay = d.code; S.pbPtab = "results"; window.scrollTo({ top: 0 }); render(); return;
    case "pb-goto": { const [view, sub] = d.gotoView.split(":"); S.page = "service"; S.view = view; S.lead = null; S.subTab = null; S.sub = view === "emails" ? ({ phone: "calls" }[sub] || sub || null) : view === "clients" ? "updates" : null; if (view === "leads") S.lf = "active"; window.scrollTo({ top: 0 }); render(); return; }
    case "pb-form": S.pbForm = d.form; render(); document.querySelector(`[data-pbform="${d.form}"] input, [data-pbform="${d.form}"] textarea`)?.focus(); return;
    case "pb-form-close": S.pbForm = null; render(); return;
    case "ev-list": S.evList = d.tab; S.pbForm = null; render(); return;
    case "ev-month": S.evMonth = d.v; render(); return;
    case "acc-add": S.accAdd = d.code; render(); $(d.code === "named" ? "na-name" : "px-acc-name")?.focus(); return;
    case "idea-remove": await run(async () => { S.pb = await api(`/api/playbook/notes/${d.id}/remove`, { method: "POST", body: "{}" }); }, null).catch(() => {}); return;
    case "idea-add": S.pbChat = true; pbDock(); $("pb-in").value = "Post idea: "; $("pb-in").focus(); return;
    case "ev-open": S.evOpen = Number(d.id); S.evTab = "overview"; S.pbForm = null; window.scrollTo({ top: 0 }); render(); return;
    case "ev-stat-menu": S.evStatMenu = S.evStatMenu === S.evOpen ? null : S.evOpen; render(); return;
    case "ev-go": { const g = (S.pb?.events || []).find((e) => e.id === Number(d.id)); S.page = "service"; S.view = "events"; S.sub = null; S.menu = false; S.evOpen = Number(d.id); S.evTab = g?.status === "booked" ? "prep" : "overview"; } S.pbForm = null; window.scrollTo({ top: 0 }); render(); return;
    case "ev-tab": S.evTab = d.tab; S.pbForm = null; render(); return;
    case "ev-search": await run(async () => { S.pb = await api("/api/playbook/events/search", { method: "POST" }); }, null).catch(() => {}); return;
    case "ev-meet-add": {
      const ev = (S.pb?.events || []).find((e) => e.id === S.evOpen); if (!ev) return;
      await run(async () => { S.pb = await api(`/api/playbook/events/${ev.id}`, { method: "POST", body: JSON.stringify({ meeting: { account: d.company, person: d.person || "", play: d.play || "", when: "" } }) }); S.evTab = "meetings"; }, null).catch(() => {});
      return;
    }
    case "ev-status": case "ev-meet": case "ev-prep": {
      const ev = (S.pb?.events || []).find((e) => e.id === (d.id ? Number(d.id) : S.evOpen)); if (!ev) return;
      if (d.act === "ev-status") { S.evStatMenu = null; if (d.id) { ev.status = d.status; render(); } }
      const states = ["Asked", "Confirmed", "Held", "Followed up", "Cancelled"];
      const body = d.act === "ev-status" ? { status: d.status } : d.act === "ev-prep" ? { prep_done: Number(d.i) } : { meeting_state: [Number(d.i), states[(states.indexOf(ev.meetings[Number(d.i)][4]) + 1) % states.length]] };
      await run(async () => { S.pb = await api(`/api/playbook/events/${ev.id}`, { method: "POST", body: JSON.stringify(body) }); }, null).catch(() => {});
      return;
    }
    case "ph-row": S.phOpen = S.phOpen === d.key ? null : d.key; render(); return;
    case "li-row": S.liOpen = S.liOpen === Number(d.id) ? null : Number(d.id); render(); return;
    case "li-step": try { S.pb = await api(`/api/playbook/linkedin/${d.id}`, { method: "POST", body: JSON.stringify({ stage: d.step }) }); S.liOpen = null; render(); }
      catch (error) { notice(error.message, true); } return;
    case "li-like": { const x = (S.pb?.linkedin?.items || []).find((y) => String(y.lead_id) === d.id), url = safeUrl(x?.contact_linkedin || "");
      if (url) window.open(url.replace(/\/+$/, "") + "/recent-activity/all/", "_blank", "noopener"); return; }
    case "li-open": case "li-msg": {
      const x = (S.pb?.linkedin?.items || []).find((y) => String(y.lead_id) === d.id); if (!x) return;
      const url = safeUrl(x.contact_linkedin || x.company_linkedin || ""); if (url) window.open(url, "_blank", "noopener");
      try { S.pb = await api(`/api/playbook/linkedin/${d.id}`, { method: "POST", body: JSON.stringify({ stage: d.act === "li-open" ? "request_sent" : "talking" }) }); S.liOpen = null; render(); }
      catch (error) { notice(error.message, true); }  // updated in place, no full reload
      return;
    }
    case "cl-send": {
      const i = item(Number(d.id)), c = pbClientOf(Number(d.id)); if (!i || !c) return;
      if (c.channel === "WhatsApp") window.open(`https://wa.me/${String(c.phone).replace(/[^\d]/g, "")}?text=${encodeURIComponent(i.body)}`, "_blank", "noopener");
      else { try { await navigator.clipboard.writeText(i.body); } catch { /* copy by hand */ } const url = safeUrl(c.linkedin); if (url) window.open(url, "_blank", "noopener"); }
      await itemAction("complete", i.id, d);
      return;
    }
    case "cl-tab": S.clTab = d.tab; S.pbForm = null; render(); return;
    case "cl-open": S.clOpen = S.clOpen === Number(d.id) ? null : Number(d.id); S.pbForm = null; S.clStatMenu = null; render(); return;
    case "cl-stat-menu": S.clStatMenu = S.clStatMenu === Number(d.id) ? null : Number(d.id); render(); return;
    case "cl-status": S.clStatMenu = null; await run(async () => { S.pb = await api(`/api/playbook/clients/${d.id}`, { method: "POST", body: JSON.stringify({ status: d.status }) }); }, null).catch(() => {}); return;
    case "cl-contact-del": await run(async () => { S.pb = await api(`/api/playbook/clients/${d.id}`, { method: "POST", body: JSON.stringify({ remove_contact: d.email }) }); }, null).catch(() => {}); return;
    case "vis-tab": S.visTab = d.tab; S.pbForm = null; render(); return;
    case "vq-open": S.vqOpen = S.vqOpen === Number(d.id) ? null : Number(d.id); render(); return;
    case "ap-open": S.apOpen = S.apOpen === Number(d.id) ? null : Number(d.id); S.apEdit = null; render(); return;
    case "ap-edit": S.apEdit = Number(d.id); render(); return;
    case "ap-cancel": S.apEdit = null; render(); return;
    case "ap-act": await run(async () => { S.pb = await api(`/api/playbook/pages/${d.id}`, { method: "POST", body: JSON.stringify({ action: d.op }) }); }, d.op === "approve" ? null : "It is written again in a few minutes.").catch(() => {}); return;
    case "ap-copy": { const x = (S.pb?.pages || []).find((y) => y.id === Number(d.id)); try { await navigator.clipboard.writeText(`${x.title}

${x.body}`); notice("Page copied."); } catch { /* select by hand */ } return; }
    case "vq-check": await run(async () => { S.pb = await api(`/api/playbook/questions/${d.id}/check`, { method: "POST" }); S.vqOpen = Number(d.id); }, null).catch(() => {}); return;
    case "perf-plat": S.perfPlat = d.v; render(); return;
    case "perf-days": S.perfDays = Number(d.v); S.perfMenu = false; render(); return;
    case "perf-days-menu": S.perfMenu = !S.perfMenu; render(); return;
    case "perf-sort": S.perfSort = d.v; render(); return;
    case "perf-post": { const p = (S.growth.own_posts || []).find((x) => x.id === d.id); if (!p) return; S.view = "content"; S.sub = "posts"; S.feedTab = ownTab(p); S.feedTarget = "all"; S.ownCur = p.id; window.scrollTo({ top: 0 }); render(); return; }
    case "px-retired": S.pxRetired = !S.pxRetired; render(); return;
    case "px-fold": S[d.k] = !S[d.k]; render(); return;
    case "px-jump": document.getElementById(d.to)?.scrollIntoView({ behavior: "smooth", block: "start" }); return;
    case "px-card-edit": S.pxCardEdit = S.pbPlay; S.pxCardOff = null; render(); $("px-c-who")?.focus(); return;
    case "px-card-cancel": S.pxCardEdit = null; render(); return;
    case "px-new": S.pxNew = true; S.pxCardOff = null; render(); $("px-c-name")?.focus(); return;
    case "px-new-cancel": S.pxNew = false; render(); return;
    case "px-sched": await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(d.code)}/edit`, { method: "POST", body: JSON.stringify({ [d.k]: Number(d.v) }) }); }, null).catch(() => {}); return;
    case "px-card-off": S.pxCardOff = d.v; document.querySelectorAll('[data-act="px-card-off"]').forEach((b) => { const on = b.dataset.v === d.v; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }); return;
    case "px-status": await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(d.code)}/status`, { method: "POST", body: JSON.stringify({ status: d.status }) }); }, null).catch(() => {}); return;
    case "px-retire": S.pxRetire = d.code || null; render(); return;
    case "px-retire-into": await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(d.code)}/status`, { method: "POST", body: JSON.stringify({ status: "retired", into: d.into }) }); S.pxRetire = null; }, null).catch(() => {}); return;
    case "px-acc": await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(d.code)}/accounts`, { method: "POST", body: JSON.stringify({ [d.op]: d.name }) }); }, null).catch(() => {}); return;
    case "na-open": S.companyOpen = d.name; window.scrollTo({ top: 0 }); render(); return;
    case "pb-ptab": S.pbPtab = d.tab; S.pbBriefEdit = null; render(); return;
    case "ln-sugg": await run(() => api(`/api/playbook/suggestions/${d.id}`, { method: "POST", body: JSON.stringify({ op: d.op }) }), null).catch(() => {}); return;
    case "pb-open-play": S.page = "playbook"; S.view = "playbook"; S.pbTab = "plays"; S.pbPlay = d.code; S.pbPtab = d.ptab || "results"; window.scrollTo({ top: 0 }); render(); return;
    case "px-brief-edit": { const b = pxBrief(S.pbPlay); S.briefDraft = JSON.parse(JSON.stringify(b)); S.pbBriefEdit = S.pbPlay; render(); return; }
    case "px-lead": S.page = "service"; S.view = "leads"; S.sub = null; S.sel = d.svc || S.sel; S.lead = null; S.lf = "active"; S.listY = 0; S.leadOpen = Number(d.id); S.leadMore = null; window.scrollTo({ top: 0 }); render(); return;
    case "px-brief-cancel": S.pbBriefEdit = null; render(); return;
    case "px-chip-del": pxKeepSize(); S.briefDraft[d.k].splice(Number(d.i), 1); render(); $(`px-in-${d.k}`)?.focus(); return;
    case "px-search": {
      S.pxSearching = d.code; render();
      await run(async () => { const out = await api(`/api/playbook/plays/${encodeURIComponent(d.code)}/search`, { method: "POST", body: "{}" }); S.pbPtab = "search"; return out.search; },
        (r) => r ? `${r.play}: ${r.found} found${r.found ? `, ${r.with_email} with email` : ""}.` : "").catch(() => {});
      S.pxSearching = null; render(); return;
    }
    case "px-engaged": {
      const posts = pxPosts(d.code).filter((x) => x.state === "done");
      S.alPlay = { code: d.code, via: "post", post: posts[0]?.id || "", title: posts[0]?.title || "" };
      addCompany(); return;
    }
    case "pb-say": pbSay(d.text); return;
    case "pb-voice": { const on = !pbVoiceOn(); try { localStorage.setItem("pbVoice", on ? "1" : "0"); } catch {} if (!on) window.speechSynthesis?.cancel(); pbDock(); return; }
    case "pb-file-x": S.pbFiles = (S.pbFiles || []).filter((_, i) => i !== Number(d.i)); pbFilesBar(); return;
    case "pb-prefill": S.pbChat = true; pbDock(); $("pb-in").value = d.text; $("pb-in").focus(); return;
    case "pb-rule-edit": S.pbRuleEdit = S.pbRuleEdit === d.key ? null : d.key; S.pbRuleOpen = null; render(); $("pb-rulein")?.focus(); return;
    case "pb-rule-area": S.pbRuleArea = S.pbRuleArea === d.area ? null : d.area; S.pbRuleOpen = null; S.pbRuleEdit = null; render(); return;
    case "pb-rule-open": case "pb-rule-why": S.pbRuleOpen = S.pbRuleOpen === d.key ? null : d.key; S.pbRuleEdit = null; render(); return;
    case "pb-rule-on": await run(async () => { S.pb = await api("/api/playbook/rules", { method: "POST", body: JSON.stringify({ key: d.key, on: d.on === "1" }) }); }, null).catch(() => {}); return;
    case "pb-rule-cancel": S.pbRuleEdit = null; render(); return;
    case "pb-add": S.pbAdd = S.pbAdd ? null : "pick"; S.pbRules = false; window.scrollTo({ top: 0 }); render(); return;
    case "al-close": { S.alPlay = null; const b = S.addBack || {}; S.page = b.page && b.page !== "addlead" ? b.page : "service"; S.view = b.view || S.view; S.sub = b.sub || null; window.scrollTo({ top: 0 }); render(); return; }
    case "pb-add-pick":
      if (d.kind === "heard") { S.pbAdd = "heard"; render(); $("pb-addin")?.focus(); return; }
      S.pbAdd = null; render();
      if (d.kind === "play") { S.pbChat = true; pbDock(); $("pb-in").value = "Go after "; $("pb-in").focus(); }
      else if (d.kind === "company") addCompany();
      else if (["event", "client", "question"].includes(d.kind)) {
        const view = { event: "events", client: "clients", question: "visibility" }[d.kind];
        S.view = view; S.sub = { event: "upcoming", client: "list", question: "answers" }[d.kind]; S.page = "service"; S.pbForm = d.kind; S.clTab = "clients"; S.visTab = "questions"; S.evOpen = null; S.evList = "up";
        window.scrollTo({ top: 0 }); render(); document.querySelector(`[data-pbform="${d.kind}"] input`)?.focus();
      }
      else $("own-files").click();
      return;
    case "pb-mic-help-x": S.pbMicHelp = null; pbDock(); return;
    case "pb-mic-retry": S.pbMicHelp = null; pbDock(); pbListen(); return;
    case "pb-mic-keyboard": S.pbMicHelp = null; pbDock(); $("pb-in").focus(); return;
    case "pb-chat": S.pbChat = !S.pbChat; pbDock(); if (S.pbChat) $("pb-in").focus(); return;
    case "pb-post-approve": case "pb-post-reject": {
      const post = ownPost(d.id); if (!post) return;
      S.pbOpen = d.next || null;
      await run(() => api(`/api/growth/own-posts/${post.id}/${d.act === "pb-post-approve" ? "approve" : "reject"}`, { method: "POST", body: JSON.stringify({ revision: post.revision, note: "" }) }), null).catch(() => {});
      return;
    }
    case "lf-open": S.lfOpen = !S.lfOpen; render(); return;
    case "lead-stage": {
      const det = S.growth.lead_details.find((x) => x.lead_id === Number(d.id)) || { owner: "", room_notes: "" };
      await run(() => api(`/api/growth/leads/${d.id}`, { method: "PUT", body: JSON.stringify({ service: d.svc, stage: d.stage, owner: det.owner || "", room_notes: det.room_notes || "" }) }), null).catch(() => {});
      return;
    }
    case "lead-move-open": S.moveOpen = S.moveOpen === Number(d.id) ? null : Number(d.id); render(); return;
    case "lead-move": S.moveOpen = null; await run(() => api(`/api/playbook/leads/${d.id}/play`, { method: "POST", body: JSON.stringify({ play: d.code }) }), null).catch(() => {}); return;
    case "lf-clear": S.lcountry = ""; S.lsize = ""; S.lphone = false; render(); return;
    case "lf-country": S.lcountry = d.v || ""; render(); return;
    case "lf-size": S.lsize = d.v || ""; render(); return;
    case "lf-phone": S.lphone = d.v === "1"; render(); return;
    case "tb-add": {
      // The + on every page: add posts (Content), add a company by hand (Leads), write an email (Emails).
      S.menu = false;
      const sec = section();
      if (sec === "content" && subOf() === "ideas") { S.pbChat = true; pbDock(); $("pb-in").value = "Post idea: "; $("pb-in").focus(); return; }
      if (sec === "content" && subOf() !== "ads") { $("own-files").click(); return; }
      if (["clients", "visibility", "events"].includes(sec)) {
        S.pbForm = { clients: "client", visibility: subOf() === "pages" ? "page" : "question", events: "event" }[sec];
        if (sec === "clients") { S.sub = "list"; } if (sec === "visibility") { S.sub = subOf() === "pages" ? "pages" : "answers"; } if (sec === "events") { S.evOpen = null; S.evList = "up"; S.sub = "upcoming"; }
        window.scrollTo({ top: 0 }); render(); document.querySelector(`[data-pbform="${S.pbForm}"] input`)?.focus(); return;
      }
      if (sec === "playbook" && subOf() === "leads") { addCompany(); return; }
      if (sec === "playbook" && subOf() === "accounts") { S.accAdd = "named"; render(); $("na-name")?.scrollIntoView({ block: "center" }); $("na-name")?.focus(); return; }
      if (sec === "playbook") { S.sub = "plays"; S.pbAdd = S.pbAdd ? null : "pick"; S.pbRules = false; window.scrollTo({ top: 0 }); render(); return; }
      if (sec === "content") $("own-files").click();
      else itemEditor("outreach", S.sel || SERVICES[0].id);
      return;
    }
    case "open-outlook": S.review = false; S.menu = false; S.page = "outlook"; S.lead = null; S.agentPage = null; S.agentDraft = null; window.scrollTo({ top: 0 }); render(); return;
    case "ag-open":
      // Agent settings is drawn on Content > Social posts, so go there first (from any other screen it only closed the menu).
      S.review = false; S.menu = false; S.page = "service"; S.view = "content"; S.sub = "posts"; S.subTab = null; S.lead = null; S.leadOpen = null; S.leadTools = false; S.pbOpen = null; S.outOpen = null;
      openAgent(S.feedTarget && S.feedTarget !== "all" ? S.feedTarget : SERVICES[0].id); return;
    case "feed-tab": S.feedTab = d.tab; S.feedOpen = null; S.feedCur = null; S.feedIdx = 0; render(); return;
    case "feed-changes": S.feedOpen = Number(d.post); S.feedPick = null; S.feedDraft = ""; clearSamples(); render(); $(`rf-note-${d.post}`)?.focus(); return;
    case "feed-cancel": S.feedOpen = null; S.feedPick = null; S.feedDraft = ""; clearSamples(); render(); return;
    case "feed-sample-remove": S.feedDraft = $(`rf-note-${S.feedOpen}`)?.value || ""; URL.revokeObjectURL(S.feedSamples[Number(d.n)].url); S.feedSamples.splice(Number(d.n), 1); render(); return;
    case "feed-clear-style": {
      if (!confirm(`Stop using the saved style samples for new ${svc(d.service).name} posts?`)) return;
      await run(() => api(`/api/growth/content/style-samples/${d.service}`, { method: "POST" }), "Saved style samples cleared.").catch(() => {});
      return;
    }
    case "feed-format": S.feedDraft = $(`rf-note-${S.feedOpen}`)?.value || ""; S.feedPick = d.format; render(); return;
    case "feed-move": {
      const list = feedList(), next = list[list.findIndex((i) => i.id === S.feedCur) + Number(d.step)];
      if (next) { S.feedCur = next.id; S.feedOpen = null; S.feedPick = null; clearSamples(); render(); }
      return;
    }
    case "feed-resume": {
      const name = d.service === "global" ? "all offerings" : svc(d.service).name;
      if (!confirm(`Resume ${name}? The worker starts preparing posts again (using AI requests within the monthly allowance), and approved Facebook posts that are due will publish.`)) return;
      await run(() => api(`/api/growth/settings/${d.service}`, { method: "PUT", body: JSON.stringify({ paused: false }) }), `${name[0].toUpperCase() + name.slice(1)} resumed.`).catch(() => {});
      return;
    }
    case "feed-retry":
      await run(() => api("/api/growth/content/rhythm", { method: "POST", body: JSON.stringify({ service: d.service, retry: true }) }),
        (r) => r.failed?.length ? `${r.created} ideas prepared; ${r.failed.length} day(s) could not be prepared.` : r.created ? `${r.created} ideas prepared for the week.` : "Every posting day already has a post. Reject one, or add posting days in Agent settings.").catch(() => {});
      return;
    case "approve-all-ideas": {
      const ideas = waitingPosts(s.id).filter((i) => postStatus(i).step === 1);
      if (!confirm(`Approve all ${ideas.length} ideas? Each one then uses AI requests for its caption and graphic, within the monthly allowance. You still approve every finished post.`)) return;
      await run(async () => { for (const i of ideas) await api(`/api/growth/content/${i.id}`, { method: "PATCH", body: JSON.stringify({ action: "approve-idea", revision: i.revision }) }); },
        `${ideas.length} ideas approved. Their captions and graphics are being prepared.`).then(() => { S.openPost = null; render(); }).catch(() => {});
      return;
    }
    case "generate-content-rhythm": {
      const failed = S.growth.content_rhythm?.days?.some((v)=>v.service === s.id && v.state === "failed");
      await run(()=>api("/api/growth/content/rhythm",{method:"POST",body:JSON.stringify({service:s.id,retry:failed})}),(r) => r.failed?.length ? `${r.created} ideas prepared; ${r.failed.length} day(s) could not be prepared.` : `${r.created} ideas prepared for the week.`).catch(()=>{});
      return;
    }
    case "edit-content-rhythm": {
      const c = contentRhythmConfig(s.id);
      openEditor({title:"Edit content rhythm",help:"All times IST. This guides future AI proposals. Existing posts keep their saved times and approvals.",fields:[
        {name:"ideas",label:"Ideas and first approval",type:"time",value:c.ideas,required:true},
        {name:"graphics",label:"Caption and graphic approval",type:"time",value:c.graphics,required:true},
        {name:"publish",label:"Preferred publishing time",type:"time",value:c.publish,required:true},
        {name:"results",label:"Results review",type:"time",value:c.results,required:true},
        {name:"graphic_style",label:"AI graphic style",type:"select",options:[["Architectural diagram","Architectural diagram"],["Editorial illustration","Editorial illustration"],["Photorealistic concept","Photorealistic concept"]],value:c.graphic_style || "Architectural diagram"},
        {name:"image_quality",label:"Image resolution",type:"select",options:[["1K","1K"],["2K","2K — higher image cost"]],value:c.image_quality || "1K"},
        {name:"graphic_direction",label:"Visual direction and quality requirements",type:"textarea",max:1000,rows:3,value:c.graphic_direction || "",optional:true}
      ],submitLabel:"Save rhythm",submit:(v)=>api(`/api/growth/content/rhythm-settings/${s.id}`,{method:"PUT",body:JSON.stringify({...v,revision:c.revision})})});
      return;
    }
    case "ai-social": {
      openEditor({ title: "Prepare a social draft", help: "Uses one Gemini request within the monthly cap. Instagram and Facebook include an editable graphic-card layout. Nothing is published.",
        fields: [{ name: "kind", label: "Channel", type: "select", options: [["linkedin", "LinkedIn text"], ["instagram", "Instagram caption + graphic card"], ["facebook", "Facebook caption + graphic card"]], value: "linkedin" }],
        submitLabel: "Prepare draft",
        submit: (v) => api("/api/growth/output-draft", { method: "POST", body: JSON.stringify({ service: s.id, kind: v.kind }) }).then((output) => { S.open[output.id] = true; return output; }),
      }); return;
    }
    case "ai-room":
    case "ai-linkedin": {
      const kind = d.act === "ai-room" ? "room" : "linkedin";
      if (!confirm(`Prepare a ${kind === "room" ? "lead-room" : "LinkedIn post"} draft with AI? This uses one Gemini request within the monthly cap. Nothing is shared or published.`)) return;
      await run(async () => {
        const output = await api("/api/growth/output-draft", { method: "POST", body: JSON.stringify({ service: s.id, kind, lead_id: kind === "room" ? S.lead : null }) });
        S.open[output.id] = true;
        if (kind === "linkedin") { S.lead = null; S.view = "content"; }
        return output;
      }, "Draft prepared for review.").catch(() => {});
      return;
    }
    case "new-content": itemEditor("content", s.id); return;
    case "facebook-check":
      await run(() => api("/api/growth/facebook/check", { method: "POST" }), (r) => `Facebook connected to the Page “${r.page_name}”. Nothing was posted.`).catch(() => {});
      return;
    case "plan-week": {
      const next = new Date(); next.setDate(next.getDate() + ((8 - next.getDay()) % 7 || 7)); // Next Monday.
      const days = [["0,2,4", "Mon, Wed, Fri"], ["0,1,2,3,4", "Mon to Fri"], ["1,3", "Tue, Thu"], ["0,1,2,3,4,5", "Mon to Sat"], ["0", "Monday only"]];
      openEditor({ title: "Plan a week of posts", help: "Creates one plan per posting day, in order, with the brief below. No Gemini request is made here; generate captions in the next step. Nothing is published.",
        fields: [
          { name: "week_start", label: "Week starting (Monday)", type: "date", value: `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}-${String(next.getDate()).padStart(2, "0")}`, required: true },
          { name: "days", label: "Posting days", type: "select", options: days, value: "0,2,4" },
          { name: "due_time", label: "Posting time (IST)", type: "time", value: "10:00", required: true },
          { name: "channel", label: "Channel", type: "select", options: SOCIAL.map((x) => [x, x]), value: "Instagram" },
          { name: "label", label: "Purpose", type: "select", options: [["", "—"], ...S.growth.choices.labels.content.map((x) => [x, x])], value: "Education" },
          { name: "owner", label: "Owner", max: 120, placeholder: "e.g. You", optional: true },
          { name: "brief", label: "Brief for the week (audience, theme and graphic direction)", type: "textarea", rows: 3, max: 3000, optional: true },
          { name: "topics", label: "Topics, one per line, in posting-day order", type: "textarea", rows: 5, max: 3000, required: true },
        ], submitLabel: "Create week plan",
        submit: (v) => api("/api/growth/content/week", { method: "POST", body: JSON.stringify({ ...v, service: s.id, days: v.days.split(",").map(Number),
          topics: v.topics.split("\n").map((t) => t.trim()).filter(Boolean) }) }).then((r) => { S.contentStep = "plan"; return r; }),
      }); return;
    }
    case "generate-all": {
      const plans = items(s.id, "content").filter((i) => contentStage(i) === "plan" && SOCIAL.includes(i.channel)).sort(byDue);
      if (!plans.length || !confirm(`Generate captions and cards for ${plans.length} planned ${plans.length === 1 ? "post" : "posts"}? This uses ${plans.length} Gemini ${plans.length === 1 ? "request" : "requests"} within the monthly cap and stops at the first error. Nothing is published.`)) return;
      let done = 0;
      await run(async () => {
        for (const p of plans) {
          await api("/api/growth/output-draft", { method: "POST", body: JSON.stringify({ service: s.id, kind: p.channel.toLowerCase(), item_id: p.id, revision: p.revision }) });
          done++;
        }
        S.contentStep = "review";
      }, () => `${done} ${done === 1 ? "post" : "posts"} prepared for review.`).catch(() => { if (done) notice(`${done} of ${plans.length} prepared before the error; the rest are still in Plan.`, true); });
      return;
    }
    case "approve-all": {
      const ready = items(s.id, "content").filter((i) => contentStage(i) === "approve");
      if (!ready.length || !confirm(`Approve ${ready.length} reviewed ${ready.length === 1 ? "post" : "posts"}? Each gets a publishing reminder at its planned date and time (IST). Reminders do not publish anything.`)) return;
      await run(() => api("/api/growth/content/approve-batch", { method: "POST", body: JSON.stringify({ items: ready.map((i) => ({ id: i.id, revision: i.revision })) }) }),
        (r) => `${r.approved} approved; ${r.scheduled} reminders set from planned times.`).catch(() => {});
      return;
    }
    case "lead-task": itemEditor("task", s.id, null, S.lead); return;
    case "lead-draft": itemEditor("outreach", s.id, null, S.lead); return;
    case "ai-draft": {
      const leadId = S.lead, sent = S.growth.items.some((i) => i.lead_id === leadId && i.kind === "outreach" && ["approved", "done"].includes(i.state));
      openEditor({
        title: "Write draft with AI",
        help: "If a pending or approved first-contact email already exists, it opens for review without another request. Otherwise Gemini writes one email using the stored facts and one request from the monthly allowance. Edit the existing draft to change it. Nothing is sent.",
        fields: [{ name: "purpose", label: "Purpose", type: "select", options: [["First contact", "First contact"], ...(sent ? [["Follow-up", "Follow-up"]] : [])], value: sent ? "Follow-up" : "First contact", full: true },
          { name: "guidance", label: "Guidance for the AI", type: "textarea", rows: 3, max: 500, optional: true, value: "" }],
        submitLabel: "Write draft",
        submit: (v) => api(`/api/services/${s.id}/leads/${leadId}/ai-draft`, { method: "POST", body: JSON.stringify(v) }).then((item) => { S.open[item.id] = true; return item; }),
      });
      return;
    }
    case "auto-rhythm": {
      const schedule = S.growth.rhythm_settings.find((r) => r.service === s.id);
      await run(() => api(`/api/growth/rhythm/${s.id}`, { method: "PUT", body: JSON.stringify({ enabled: !schedule.enabled }) }), "Daily planning updated.").catch(() => {});
      return;
    }
    case "routine": {
      await run(() => api(`/api/growth/rhythm/${s.id}`, { method: "POST", body: "{}" }), (result) => `${result.created} tasks added to today’s plan (IST).`).catch(() => {});
      return;
    }
    case "icp": openIcp(); return;
    case "search": await search(); return;
    case "add-company": addCompany(); return;
    case "review": reviewEditor(lead(S.lead), d.decision); return;
    case "restore": {
      const l = lead(S.lead);
      await run(() => api(`/api/services/${l.service}/leads/${l.id}/review`, { method: "PATCH", body: JSON.stringify({ decision: "active" }) }), `${l.company} restored to active leads.`).catch(() => {});
      return;
    }
    default:
  }
}

// Show at once that a tap registered: the button says what it is doing and its neighbours wait.
// A re-render replaces the buttons on success; the returned function restores them otherwise.
function busyButton(el) {
  const group = [...(el.closest(".rf-card, .rf-line, .rf-banner")?.querySelectorAll("button:not(:disabled)") || [el])];
  const label = el.innerHTML;
  group.forEach((b) => { b.disabled = true; });
  el.classList.add("is-busy"); el.setAttribute("aria-busy", "true");
  el.innerHTML = `<span class="rf-spin" aria-hidden="true"></span>${esc(el.dataset.busy)}`;
  return () => {
    if (!el.isConnected) return;
    el.innerHTML = label; el.classList.remove("is-busy"); el.removeAttribute("aria-busy");
    group.forEach((b) => { b.disabled = false; });
  };
}

document.addEventListener("click", (e) => {
  const el = e.target.closest("button, tr.click, .lead-card");
  if (!el || el.disabled || el.closest("form") && el.type === "submit") return;
  if (el.matches("tr.click, .lead-card") && e.target.closest("a, button, select, input, label, details")) return;
  if (Date.now() - (el._clickedAt || 0) < 1500) return;  // a double tap is one action
  el._clickedAt = Date.now();
  const done = el.dataset.busy ? busyButton(el) : () => {};
  act(el).catch((error) => notice(error.message, true)).finally(done);
});
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.("tr.click, .lead-card")) { e.preventDefault(); act(e.target); }
});
document.addEventListener("change", async (e) => {
  if (e.target.id === "show-approved") { S.af.show = e.target.checked; render(); }
  if (e.target.id === "show-done-tasks") { S.showDoneTasks = e.target.checked; render(); }
  if (e.target.id === "lead-day") { S.leadDay = e.target.value || ""; S.leadPage = 1; render(); return; }
  if (e.target.id === "lf-country") { S.lcountry = e.target.value; render(); return; }
  if (e.target.id === "lf-size") { S.lsize = e.target.value; render(); return; }
  if (e.target.id === "lead-svc") {
    // Offering dropdown on the Leads list; the chosen offering is also the one Team tools searches for.
    S.lsvc = e.target.value; if (S.lsvc !== "all") S.sel = S.lsvc; S.leadPage = 1; render(); return;
  }
  if (e.target.dataset?.fit) {
    // Yes / No for one offering on a lead: your choice is saved and Gemini never changes it.
    const { fit: offering, person } = e.target.dataset, yes = e.target.value === "yes";
    await run(() => api("/api/growth/lead-fit", { method: "PUT", body: JSON.stringify({ person, offering, fit: yes }) }),
      `${svc(offering).name}: ${yes ? "Yes" : "No"} saved.`).catch(() => {});
  }
  if (e.target.id === "feed-target") { S.feedTarget = e.target.value; S.feedOpen = null; S.feedCur = null; S.feedIdx = 0; render(); }
  if (e.target.id === "interest") {
    const l = lead(S.lead), status = e.target.value;
    const note = status === "new" ? "" : prompt("Optional: a short note about the actual response.", l.notes || "");
    if (note === null) { render(); return; }
    await run(() => api(`/api/services/${l.service}/leads/${l.id}/status`, { method: "PATCH", body: JSON.stringify({ status, notes: note }) }), "Interest saved.").catch(() => {});
  }
});
document.addEventListener("input", (e) => { if (e.target.id === "lead-q") { S.q = e.target.value; S.leadPage = 1; render(); } });
// A lead card's "Show more" stays open when the screen redraws.
document.addEventListener("toggle", (e) => { if (e.target.dataset?.more) S.leadMore = e.target.open ? Number(e.target.dataset.more) : (S.leadMore === Number(e.target.dataset.more) ? null : S.leadMore); }, true);
// The upload box: picking the images makes the post.
document.addEventListener("change", (e) => { if (e.target.id === "own-files" && e.target.files.length) { S.menu = false; ownCreate([...e.target.files]).finally(() => { e.target.value = ""; }); } });
// Sample screenshots for the agent: shrunk to 1024 px JPEGs in the browser before they are sent.
async function sampleJpeg(file) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1024 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
}
// Each blob preceded by its 4-byte length, as the server's list uploads expect.
async function sizedList(blobs) {
  const parts = [];
  for (const blob of blobs) {
    const head = new Uint8Array(4); new DataView(head.buffer).setUint32(0, blob.size);
    parts.push(head, blob);
  }
  return new Blob(parts);
}
function clearSamples() {
  (S.feedSamples || []).forEach((x) => URL.revokeObjectURL(x.url));
  S.feedSamples = []; S.feedKeep = false;
}
document.addEventListener("change", async (e) => {
  if (e.target.id === "rf-keep") { S.feedKeep = e.target.checked; return; }
  if (e.target.id !== "rf-sample-input") return;
  S.feedDraft = $(`rf-note-${S.feedOpen}`)?.value || "";
  S.feedSamples ||= [];
  const files = [...e.target.files].slice(0, 3 - S.feedSamples.length);
  S.feedPreparing = files.length; render();  // show the chip at once; shrinking a phone photo takes a moment
  for (const file of files) {
    try {
      const blob = await sampleJpeg(file);
      S.feedSamples.push({ name: file.name, blob, url: URL.createObjectURL(blob) });
    } catch { notice(`${file.name} could not be read. Attach a PNG, JPEG or WebP screenshot.`, true); }
  }
  S.feedPreparing = 0; render();
});
// Carousel dots follow the slide swiped into view.
document.addEventListener("scroll", (e) => {
  const row = e.target.matches?.(".rf-slides") && e.target;
  if (!row) return;
  const at = Math.round(row.scrollLeft / row.clientWidth);
  row.parentElement.querySelectorAll(".rf-dots i").forEach((dot, n) => dot.classList.toggle("on", n === at));
}, true);
// Remember which rhythm activities are expanded so re-renders keep them open.
document.addEventListener("toggle", (e) => { if (e.target.matches?.(".rhythm-activity[data-stage]")) (S.rhythmOpen ||= {})[e.target.dataset.stage] = e.target.open; }, true);

$("editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  if (!form.reportValidity()) return;
  const values = {};
  for (const f of S.editor.fields) {
    if (f.type !== "checks") { values[f.name] = form.elements[f.name].value.trim(); continue; }
    // Ticked boxes plus anything typed under "Other", as one comma-separated list.
    const picked = [...form.querySelectorAll(`input[type=checkbox][name="${f.name}"]:checked`)].map((b) => b.value);
    const typed = form.elements[`${f.name}_other`].value.split(",").map((x) => x.trim()).filter(Boolean);
    const all = [...new Set([...picked, ...typed])];
    if (f.required && !all.length) { $("editor-error").textContent = `Choose at least one: ${f.label}.`; $("editor-error").hidden = false; return; }
    values[f.name] = all.join(", ");
  }
  try {
    await run(() => S.editor.submit(values), "Saved.");
    $("editor").close();
  } catch (error) {
    $("editor-error").textContent = error.message;
    $("editor-error").hidden = false;
  }
});
document.addEventListener("submit", async (e) => {
  if (e.target.id === "pb-rulef") {
    e.preventDefault();
    const value = $("pb-rulein").value.trim();
    const optional = ["pauses", "default_sender", "owner_name", "owner_title", "owner_phone"].includes(e.target.dataset.key);  // may be emptied
    if (!value && !optional) return;
    await run(async () => { S.pb = await api("/api/playbook/rules", { method: "POST", body: JSON.stringify({ key: e.target.dataset.key, value }) }); S.pbRuleEdit = null; }, null).catch(() => {});
    return;
  }
  if (e.target.dataset?.pbform) {
    e.preventDefault();
    const id = e.target.dataset.pbform, f = Object.fromEntries(new FormData(e.target).entries()), [kind, ref] = id.split(":");
    const call = {
      event: () => api("/api/playbook/events", { method: "POST", body: JSON.stringify(f) }),
      client: () => api("/api/playbook/clients", { method: "POST", body: JSON.stringify(f) }),
      question: () => api("/api/playbook/questions", { method: "POST", body: JSON.stringify(f) }),
      page: () => api("/api/playbook/pages", { method: "POST", body: JSON.stringify(f) }),
      meeting: () => api(`/api/playbook/events/${ref}`, { method: "POST", body: JSON.stringify({ meeting: f }) }),
      prep: () => api(`/api/playbook/events/${ref}`, { method: "POST", body: JSON.stringify({ prep: f }) }),
      contact: () => api(`/api/playbook/clients/${ref}`, { method: "POST", body: JSON.stringify(f) }),
      ccontact: () => api(`/api/playbook/clients/${ref}`, { method: "POST", body: JSON.stringify({ add_contact: f }) }),
      liemail: () => api(`/api/playbook/linkedin/${ref}`, { method: "POST", body: JSON.stringify({ stage: "email", email: f.email }) }),
      update: () => api(`/api/playbook/clients/${ref}/update`, { method: "POST", body: JSON.stringify({ stats: [[f.v1, f.l1], [f.v2, f.l2], [f.v3, f.l3]].filter(([v, l]) => (v || "").trim() && (l || "").trim()), note: f.note || "" }) }),
    }[kind];
    if (!call) return;
    await run(async () => {
      S.pb = await call(); S.pbForm = null;
      if (kind === "update") { S.clTab = "week"; S.pbOpen = `e${S.pb.new_item}`; }
    }, null).catch(() => {});
    return;
  }
  if (e.target.id === "team-add-form" || e.target.id === "team-profile-form") {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target).entries()), err = $("team-err"), add = e.target.id === "team-add-form";
    Object.keys(f).forEach((k) => { f[k] = String(f[k] || "").trim(); });
    if (f.linkedin && !/^https?:\/\//i.test(f.linkedin)) f.linkedin = "https://" + f.linkedin.replace(/^\/+/, "");
    const bad = !f.name ? ["name", "Add their name."] : add && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email || "") ? ["email", "Add their work email, like mirah.s@voxel1.ai."]
      : f.phone && !/^\+?[\d\s()-]{7,20}$/.test(f.phone) ? ["phone", "Write the phone with its country code, like +91 98480 12345."]
      : f.linkedin && !/^https:\/\/([a-z]{2,3}\.)?linkedin\.com\/\S+$/i.test(f.linkedin) ? ["linkedin", "Paste their LinkedIn profile link."] : null;
    if (bad) { err.textContent = bad[1]; err.hidden = false; e.target.querySelector(`[name="${bad[0]}"]`)?.focus(); return; }
    err.hidden = true;
    const url = add ? "/api/playbook/sellers" : `/api/playbook/sellers/${e.target.dataset.id}`;
    try {
      await run(async () => { await api(url, { method: "POST", body: JSON.stringify(f) }); }, add ? null : "Saved.");
      if (add) { const s = (S.pb?.sellers || []).find((x) => x.email === String(f.email).toLowerCase()); S.teamAdd = false; S.teamOpen = s ? s.id : null; window.scrollTo({ top: 0 }); render(); }
    } catch (error) { const el = $("team-err"); if (el) { el.textContent = error.message; el.hidden = false; } }
    return;
  }
  if (e.target.id === "al-form") {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target).entries()), err = $("al-err");
    Object.keys(f).forEach((k) => { f[k] = String(f[k] || "").trim(); });
    const bad = !f.company ? ["company", "Add the company name."] : f.contact_name.split(/\s+/).filter(Boolean).length < 2 ? ["contact_name", "Add the person's first and last name."] : f.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email) ? ["email", "That email doesn't look right."] : null;
    if (bad) { err.textContent = bad[1]; err.hidden = false; e.target.querySelector(`[name="${bad[0]}"]`).focus(); return; }
    if (f.website && !/^https?:\/\//i.test(f.website)) f.website = "https://" + f.website;
    Object.keys(f).forEach((k) => { if (!f[k]) delete f[k]; });
    if (S.alPlay) Object.assign(f, { play: S.alPlay.code, via: S.alPlay.via, post_id: S.alPlay.post || undefined });
    await run(async () => {
      const lead = await api("/api/growth/companies", { method: "POST", body: JSON.stringify(f) });
      S.alPlay = null; S.page = "service"; S.view = "leads"; S.sub = null; S.sel = lead?.service || S.sel; S.lead = null; S.lf = "active"; S.listY = 0; S.leadOpen = lead?.id || null; S.leadMore = null; window.scrollTo({ top: 0 });
    }, null).catch(() => {});
    return;
  }
  if (e.target.id === "px-briefform") {
    e.preventDefault();
    pxKeepSize(); pxTakeChips();
    const d = S.briefDraft, err = $("px-brief-err");
    const bad = !d.countries.length ? "Add at least one country." : !d.words.length ? "Add at least one company word." : d.size_min && d.size_max && d.size_min > d.size_max ? "The smallest size must be below the largest." : "";
    if (bad) { err.textContent = bad; err.hidden = false; return; }
    await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(S.pbBriefEdit)}/brief`, { method: "POST", body: JSON.stringify(d) }); S.pbBriefEdit = null; }, null).catch(() => {});
    return;
  }
  if (e.target.id === "px-newform") {
    e.preventDefault();
    const v = (k) => ($(`px-c-${k}`)?.value || "").trim(), err = $("px-card-err");
    const body = { name: v("name"), who: v("who"), trigger: v("trigger"), offer: v("offer"), proof: v("proof"), channels: v("channels"), offering: S.pxCardOff };
    if (!body.name || !body.offering || !body.offer) { err.textContent = !body.name ? "Give the play a name." : !body.offering ? "Choose what it sells." : "Write what we offer."; err.hidden = false; return; }
    await run(async () => { const out = await api("/api/playbook/plays", { method: "POST", body: JSON.stringify(body) }); S.pb = out; S.pxNew = false; S.pxCardOff = null; S.pbPlay = out.created; S.pbPtab = "setup"; window.scrollTo({ top: 0 }); }, null).catch(() => {});
    return;
  }
  if (e.target.id === "px-cardform") {
    e.preventDefault();
    const v = (k) => ($(`px-c-${k}`)?.value || "").trim(), err = $("px-card-err");
    const body = { name: v("name"), who: v("who"), trigger: v("trigger"), offer: v("offer"), proof: v("proof"), channels: v("channels") };
    if (S.pxCardOff) body.offering = S.pxCardOff;
    if (!body.name || !body.offer) { err.textContent = !body.name ? "The play needs a name." : "Write what we offer."; err.hidden = false; return; }
    await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(S.pxCardEdit)}/edit`, { method: "POST", body: JSON.stringify(body) }); S.pxCardEdit = null; S.pxCardOff = null; }, null).catch(() => {});
    return;
  }
  if (e.target.id === "na-form") {
    e.preventDefault();
    const name = $("na-name").value.trim(), city = $("na-city").value.trim();
    if (!name) { $("na-name").focus(); return; }
    await run(async () => { S.pb = await api("/api/playbook/accounts", { method: "POST", body: JSON.stringify({ add: name, city }) }); }, null).catch(() => {});
    return;
  }
  if (e.target.id === "ap-form" || e.target.id === "ap-live") {
    e.preventDefault();
    const id = e.target.dataset.id, live = e.target.id === "ap-live";
    const payload = live ? { action: "live", url: $("ap-url").value } : { action: "save", title: $("ap-title").value, body: $("ap-body").value };
    try { await run(async () => { S.pb = await api(`/api/playbook/pages/${id}`, { method: "POST", body: JSON.stringify(payload) }); }, null); S.apEdit = null; render(); }
    catch (error) { const err = $("ap-err"); if (err) { err.textContent = error.message; err.hidden = false; } }
    return;
  }
  if (e.target.id === "px-accform") {
    e.preventDefault();
    const name = $("px-acc-name").value.trim(), city = $("px-acc-city").value.trim();
    if (!name) { $("px-acc-name").focus(); return; }
    await run(async () => { S.pb = await api(`/api/playbook/plays/${encodeURIComponent(e.target.dataset.code)}/accounts`, { method: "POST", body: JSON.stringify({ add: name, city }) }); }, null).catch(() => {});
    return;
  }
  if (e.target.id === "pb-addf") {
    e.preventDefault();
    const text = $("pb-addin").value.trim(); if (!text) return;
    await run(async () => { S.pb = await api("/api/playbook/notes", { method: "POST", body: JSON.stringify({ kind: "heard", text }) }); S.pbAdd = null; }, null).catch(() => {});
  }
});
document.addEventListener("submit", (e) => {
  if (e.target.id !== "pb-chatf") return;
  e.preventDefault();
  if (pbStopRecording(true)) return;  // recording: send what was said (with anything typed)
  const v = $("pb-in").value; $("pb-in").value = ""; pbSay(v);
});
$("pb-in")?.addEventListener("focus", () => { if (!S.pbChat) { S.pbChat = true; pbDock(); } });
document.addEventListener("submit", async (e) => {
  if (e.target.id !== "room-form") return;
  e.preventDefault();
  const f = e.target.elements;
  await run(() => api(`/api/growth/leads/${S.lead}`, { method: "PUT", body: JSON.stringify({ service: S.sel, stage: f.stage.value, owner: f.owner.value.trim(), room_notes: f.room_notes.value }) }), "Lead room saved.").catch(() => {});
});
$("icp-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await run(() => api(`/api/services/${S.sel}/icp`, { method: "PUT", body: JSON.stringify(icpPayload()) }), "ICP saved. No search was run.");
    $("icp-dialog").close();
  } catch (error) { $("icp-error").textContent = error.message; $("icp-error").hidden = false; }
});

matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => render());

// Refresh read-only dashboard data without replacing an open form or lead edits.
let refreshingDashboard = false;
function canRefreshDashboard() {
  return Boolean(S.growth && !S.busy && !runsWaiting && !document.hidden && S.page === "service" && !S.lead
    && !document.querySelector("dialog[open]")
    && !document.activeElement?.matches("input, textarea, select, [contenteditable=true]"));
}
async function refreshDashboard() {
  if (refreshingDashboard || !canRefreshDashboard()) return;
  refreshingDashboard = true;
  try {
    await load();
    if (canRefreshDashboard()) render();
  } catch { /* Keep the saved display; manual refresh still reports errors. */ }
  finally { refreshingDashboard = false; }
}
setInterval(refreshDashboard, 60000);

(async () => {
  try { await load(); render(); }
  catch (error) { $("main").innerHTML = `<section class="panel"><div class="panel-b"><h2>Could not load the workspace</h2><p class="note">${esc(error.message)}</p><button class="btn" type="button" onclick="location.reload()">Try again</button></div></section>`; }
})();
// Escape closes the menu.
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.menu) { S.menu = false; render(); } });
// Tap a post's image to see it full screen; tap again or press Escape to close.
function ownLightbox(src, alt) {
  const box = document.createElement("div");
  box.className = "lightbox";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Image, full screen");
  box.innerHTML = `<img src="${src}" alt="${esc(alt || "")}"><button type="button" class="lightbox-x" aria-label="Close">✕</button>`;
  const close = () => { box.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  box.addEventListener("click", close);
  document.addEventListener("keydown", onKey);
  document.body.append(box);
}
document.addEventListener("click", (e) => {
  const img = e.target.closest(".own-pics img");
  if (img && !e.target.closest("button")) ownLightbox(img.src, img.alt);
});

// Chat attachments: the paperclip, or paste a screenshot straight into the message box.
document.addEventListener("change", (e) => { if (e.target.id === "pb-file" && e.target.files.length) { pbAddFiles([...e.target.files]); e.target.value = ""; } });
document.addEventListener("paste", (e) => {
  if (e.target.id !== "pb-in") return;
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); pbAddFiles(files); }
});
document.addEventListener("click", (e) => { if (e.target.closest("#pb-mic")) { e.preventDefault(); pbListen(); } });
// The status list closes on a tap anywhere else.
document.addEventListener("click", (e) => { if ((S.evStatMenu || S.perfMenu || S.clStatMenu) && !e.target.closest(".ev-stat-w")) { S.evStatMenu = null; S.perfMenu = false; S.clStatMenu = null; render(); } });
