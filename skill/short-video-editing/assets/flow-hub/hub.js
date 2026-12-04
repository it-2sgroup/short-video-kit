// SVK Workflow Hub — client.
// Model: campaigns hold videos; every video runs an 8-stage flow that the agent reports into live (update/log/flag);
// any UI action that needs intelligence becomes an agent task (sent straight to an Antigravity agent, or queued for
// any chat agent). One render path per region, event delegation, URL-addressable state, live updates that never
// interrupt typing or playback.
(() => {
  "use strict";

  // ------------------------------------------------------------------ utilities
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (v) =>
    String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  const store = {
    get(k, d) {
      try {
        const v = localStorage.getItem(k);
        return v == null ? d : JSON.parse(v);
      } catch {
        return d;
      }
    },
    set(k, v) {
      try {
        localStorage.setItem(k, JSON.stringify(v));
      } catch {}
    },
    del(k) {
      try {
        localStorage.removeItem(k);
      } catch {}
    },
  };

  const ICONS = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.2 8.2 20 20M8.2 15.8 20 4"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    play: '<path d="M8 5.5v13l11-6.5z"/>',
    image: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m21 16-5-5-9 8"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    chevronRight: '<path d="m9 6 6 6-6 6"/>',
    external: '<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    download: '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
    activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    arrowLeft: '<path d="M19 12H5"/><path d="m11 6-6 6 6 6"/>',
    home: '<path d="M4 11 12 4l8 7"/><path d="M6 10v10h12V10"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    film: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
    agent: '<rect x="4" y="7" width="16" height="12" rx="3"/><path d="M12 7V4M9 12h.01M15 12h.01M9 16h6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    send: '<path d="M4 12 20 4l-4 16-4-6z"/><path d="m12 14 8-10"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    alert: '<path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  };
  const ic = (n, s = 16) =>
    `<svg class="ic" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ""}</svg>`;

  const STATUS = {
    running: ["Đang chạy", "info"],
    waiting_approval: ["Chờ duyệt", "warn"],
    changes_requested: ["Cần chỉnh sửa", "warn"],
    approved: ["Đã duyệt", "ok"],
    done: ["Hoàn tất", "ok"],
    error: ["Lỗi", "bad"],
    idle: ["Chờ thực hiện", "idle"],
    skipped: ["Bỏ qua", "idle"],
  };
  const TASK_STATUS = {
    queued: ["Đang chờ", "warn"],
    dispatched: ["Đã giao", "info"],
    running: ["Agent đang làm", "info"],
    review: ["Cần xem lại", "warn"],
    done: ["Hoàn tất", "ok"],
    failed: ["Thất bại", "bad"],
    cancelled: ["Đã hủy", "idle"],
  };
  const STAGE_TXT = {
    done: "Xong",
    approved: "Đã duyệt",
    running: "Đang chạy",
    waiting_approval: "Chờ duyệt",
    changes_requested: "Cần sửa",
    error: "Lỗi",
    idle: "Chưa bắt đầu",
    skipped: "Bỏ qua",
  };
  const TAB_IDS = ["storyboard", "layers", "plan", "source", "audio", "output"];
  const STAGE_TAB = { research: "source", concept: "plan", footage: "source", audio: "audio", plan: "plan", compile: "plan", storyboard: "storyboard", render: "output" };
  const FILTERS = {
    all: () => true,
    running: (j) => j.status === "running",
    review: (j) => j.status === "waiting_approval" || j.status === "changes_requested",
    done: (j) => j.status === "done" || j.status === "approved",
  };
  const MODELS = [["pro", "Pro — chất lượng cao"], ["flash", "Flash — nhanh"], ["flash_lite", "Flash Lite — rất nhanh"]];

  const tone = (st) => (STATUS[st] || STATUS.idle)[1];
  const statusLabel = (st) => (STATUS[st] || [st || "—"])[0];
  const statusPill = (st) => `<span class="status"><span class="dot tone-${tone(st)}"></span>${esc(statusLabel(st))}</span>`;
  const taskPill = (st) => {
    const [l, t] = TASK_STATUS[st] || [st, "idle"];
    return `<span class="status"><span class="dot tone-${t}"></span>${esc(l)}</span>`;
  };
  const stageName = (s) => String(s?.short || s?.label || s?.id || "").replace(/^\d+\.\s*/, "");
  const num = (v, d = 2) => (Number.isFinite(Number(v)) ? Number(v).toFixed(d) : "—");
  const tc = (s) => {
    s = Math.max(0, Number(s) || 0);
    const m = Math.floor(s / 60);
    return `${String(m).padStart(2, "0")}:${(s - m * 60).toFixed(2).padStart(5, "0")}`;
  };
  function rel(iso) {
    if (!iso) return "—";
    const t = new Date(iso).getTime();
    if (Number.isNaN(t)) return String(iso);
    const s = Math.round((Date.now() - t) / 1000);
    if (s < 45) return "vừa xong";
    if (s < 3600) return `${Math.max(1, Math.round(s / 60))} phút trước`;
    if (s < 86400) return `${Math.round(s / 3600)} giờ trước`;
    if (s < 86400 * 7) return `${Math.round(s / 86400)} ngày trước`;
    return new Date(t).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });
  }
  const ageSec = (iso) => {
    const t = new Date(iso || 0).getTime();
    return Number.isNaN(t) ? Infinity : (Date.now() - t) / 1000;
  };
  const absTime = (iso) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? "" : d.toLocaleString("vi-VN");
  };
  const timeEl = (iso) => `<time data-time="${esc(iso || "")}" title="${esc(absTime(iso))}">${esc(rel(iso))}</time>`;

  // ------------------------------------------------------------------ state
  const state = {
    route: { view: "home" },
    meta: { stages: [], stage_meta: {}, loops: [], task_kinds: {}, bridge: {} },
    jobs: [],
    campaigns: [],
    tasks: [],
    bridge: {},
    stages: [],
    snapSig: "",
    detail: null,
    detailSig: "",
    detailError: "",
    rough: null,
    roughSig: "",
    roughStep: "",
    roughNote: "",
    roughClips: null,
    rcGroup: "",
    filter: store.get("svk.filter", "all"),
    taskFilter: store.get("svk.taskFilter", "active"),
    search: "",
    selIndex: 0,
    collapsed: store.get("svk.collapsed", {}),
    sbView: store.get("svk.sbView", "grid"),
    density: store.get("svk.density", "m"),
    onlyNotes: false,
    flowStep: "",
    capcut: Object.assign({ source: "proxy", graphics: "alpha" }, store.get("svk.capcut", {})),
    agentPrefs: Object.assign({ model: "pro", mode: "antigravity" }, store.get("svk.agentPrefs", {})),
    ccMenu: false,
    activityOpen: store.get("svk.activity", true),
    notes: {},
    generalNote: "",
    notesKey: "",
    notesDirty: false,
    doc: null,
    lb: { items: [], idx: 0, cards: [] },
    sheet: null,
    dialog: null,
    pendingRender: false,
  };
  const jobBy = (slug) => state.jobs.find((j) => j.slug === slug);
  const campBy = (slug) => state.campaigns.find((c) => c.slug === slug);
  const activeTasks = () => state.tasks.filter((t) => ["queued", "dispatched", "running"].includes(t.status));
  const stagesMeta = () => state.meta.stage_meta || {};

  // ------------------------------------------------------------------ api
  async function api(path, opts) {
    const res = await fetch(path, Object.assign({ cache: "no-store" }, opts || {}));
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) {
      const e = new Error((data && data.error) || `HTTP ${res.status}`);
      e.status = res.status;
      e.data = data || {};
      throw e;
    }
    return data;
  }
  const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

  // ------------------------------------------------------------------ routing
  function parseHash() {
    const raw = location.hash.replace(/^#\/?/, "");
    const [path, qs] = raw.split("?");
    const parts = (path || "").split("/").filter(Boolean).map((p) => {
      try {
        return decodeURIComponent(p);
      } catch {
        return p;
      }
    });
    const q = new URLSearchParams(qs || "");
    if (parts[0] === "job" && parts[1]) return { view: "job", slug: parts[1], tab: TAB_IDS.includes(parts[2]) ? parts[2] : "storyboard", ver: q.get("v") || "" };
    if (parts[0] === "campaign" && parts[1]) return { view: "campaign", slug: parts[1] };
    if (parts[0] === "agent") return { view: "agent" };
    return { view: "home" };
  }
  function hashFor(r) {
    if (r.view === "job") {
      let h = `#/job/${encodeURIComponent(r.slug)}/${r.tab || "storyboard"}`;
      if (r.ver) h += `?v=${encodeURIComponent(r.ver)}`;
      return h;
    }
    if (r.view === "campaign") return `#/campaign/${encodeURIComponent(r.slug)}`;
    if (r.view === "agent") return "#/agent";
    return "#/";
  }
  function navigate(r) {
    const h = hashFor(r);
    if (location.hash === h) onRoute();
    else location.hash = h;
  }
  const openJob = (slug, tab) => navigate({ view: "job", slug, tab: tab || "storyboard", ver: "" });

  async function onRoute() {
    const r = parseHash();
    const prev = state.route;
    state.route = r;
    closePopover();
    if (r.view === "job") {
      const slugChanged = !state.detail || state.detail.slug !== r.slug;
      const verChanged = !!r.ver && state.detail && r.ver !== state.detail.active_version;
      if (slugChanged) {
        state.detail = null;
        state.detailSig = "";
        state.detailError = "";
        state.doc = null;
        state.flowStep = "";
      }
      if (prev.view === "job" && prev.slug === r.slug && prev.tab !== r.tab) {
        render(false);
        alignTabs();
      } else render(prev.view !== r.view || prev.slug !== r.slug);
      if (slugChanged || verChanged) await refreshDetail(true);
    } else {
      if (r.view === "campaign" && (!state.rough || state.rough.slug !== r.slug)) {
        state.rough = null;
        state.roughSig = "";
        state.roughStep = "";
        state.roughNote = "";
        state.roughClips = null;
        state.rcGroup = "";
      }
      render(prev.view !== r.view || prev.slug !== r.slug);
      if (r.view === "campaign") refreshRough(true);
    }
    renderSidebar();
  }

  // ------------------------------------------------------------------ data
  async function refreshSnapshot() {
    const s = await api("/api/state");
    const sig = JSON.stringify([s.jobs, s.campaigns, s.tasks, s.bridge]);
    if (sig === state.snapSig) return false;
    state.snapSig = sig;
    state.jobs = s.jobs || [];
    state.campaigns = s.campaigns || [];
    state.tasks = s.tasks || [];
    state.bridge = s.bridge || {};
    state.stages = s.stages || state.stages;
    renderSidebar();
    if (state.route.view !== "job") scheduleRender();
    if (state.sheet?.type === "taskview") renderSheet();
    return true;
  }
  async function refreshDetail(force) {
    const r = state.route;
    if (r.view !== "job") return;
    const q = r.ver ? `?version=${encodeURIComponent(r.ver)}` : "";
    let d;
    try {
      d = await api(`/api/jobs/${encodeURIComponent(r.slug)}${q}`);
    } catch (e) {
      if (state.route.slug === r.slug) {
        state.detailError = e.message;
        scheduleRender();
      }
      return;
    }
    if (state.route.view !== "job" || state.route.slug !== d.slug) return;
    const sig = JSON.stringify(d);
    if (!force && sig === state.detailSig) return;
    const switched = !state.detail || state.detail.slug !== d.slug || state.detail.active_version !== d.active_version;
    state.detail = d;
    state.detailSig = sig;
    state.detailError = "";
    if (switched || state.reloadNotes) {
      state.reloadNotes = false;
      loadNotes();
    }
    scheduleRender();
    renderSidebar();
  }
  async function refreshRough(force) {
    const r = state.route;
    if (r.view !== "campaign") return;
    let d, k;
    try {
      const q = encodeURIComponent(r.slug);
      [d, k] = await Promise.all([api(`/api/campaigns/${q}/rough`), api(`/api/campaigns/${q}/rough/clips`).catch(() => null)]);
    } catch {
      return;
    }
    if (state.route.view !== "campaign" || state.route.slug !== r.slug) return;
    const sig = JSON.stringify([d, k]);
    if (!force && state.rough && state.rough.slug === r.slug && sig === state.roughSig) return;
    state.rough = d;
    state.roughClips = k;
    state.roughSig = sig;
    scheduleRender();
  }
  async function refreshAll(force) {
    try {
      await refreshSnapshot();
      if (state.route.view === "job") await refreshDetail(force);
      else if (state.route.view === "campaign") await refreshRough(force);
    } catch {}
  }

  // ------------------------------------------------------------------ notes (local draft until submitted)
  function loadNotes() {
    const d = state.detail;
    if (!d) return;
    state.notesKey = `svk.notes.${d.slug}.${d.active_version}`;
    const draft = store.get(state.notesKey, null);
    if (draft) {
      state.notes = draft.notes || {};
      state.generalNote = draft.general || "";
      state.notesDirty = true;
    } else {
      state.notes = Object.assign({}, d.approval?.scene_notes || {});
      state.generalNote = d.approval?.general_note || "";
      state.notesDirty = false;
    }
  }
  const noteCount = () => Object.values(state.notes).filter((v) => String(v || "").trim()).length;
  const noteCountText = () => `${noteCount()} ghi chú cảnh${state.notesDirty ? " · chưa gửi" : ""}`;
  let draftTimer = 0;
  function saveDraft() {
    state.notesDirty = true;
    clearTimeout(draftTimer);
    draftTimer = setTimeout(() => store.set(state.notesKey, { notes: state.notes, general: state.generalNote, at: Date.now() }), 250);
    const el = $("#noteCount");
    if (el) el.textContent = noteCountText();
  }
  async function submitDecision(decision) {
    const d = state.detail;
    if (!d) return;
    const clean = {};
    for (const [k, v] of Object.entries(state.notes)) if (String(v || "").trim()) clean[k] = String(v).trim();
    try {
      await post(`/api/jobs/${encodeURIComponent(d.slug)}/approve`, { decision, version: d.active_version, general_note: state.generalNote, scene_notes: clean, reviewer: "user-ui" });
      store.del(state.notesKey);
      state.notesDirty = false;
      state.reloadNotes = true;
      await refreshAll(true);
      if (decision === "changes_requested") {
        toast("Đã gửi yêu cầu chỉnh sửa.");
        openTaskForm({ job: d.slug, kind: "apply_notes" });
      } else toast(decision === "approved" ? "Đã duyệt Storyboard. Có thể giao agent render." : "Đã lưu ghi chú.");
    } catch (e) {
      toast(e.message, "bad");
    }
  }

  // ------------------------------------------------------------------ render orchestration
  function isBusy() {
    const a = document.activeElement;
    if (a && $("#main").contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return true;
    if (state.ccMenu) return true;
    if ($$("#main video, #main audio").some((v) => !v.paused && !v.ended)) return true;
    return false;
  }
  function scheduleRender() {
    if (isBusy()) {
      state.pendingRender = true;
      return;
    }
    render(false);
  }
  setInterval(() => {
    if (state.pendingRender && !isBusy()) render(false);
  }, 700);

  function render(resetScroll) {
    state.pendingRender = false;
    const sc = $("#mainScroll");
    const top = sc.scrollTop;
    const strips = {};
    $$(".rc-scroll").forEach((el) => (strips[el.dataset.key] = el.scrollLeft));
    const v = state.route.view;
    $("#main").innerHTML = v === "job" ? viewJob() : v === "campaign" ? viewCampaign() : v === "agent" ? viewAgent() : viewHome();
    $$(".rc-scroll").forEach((el) => {
      if (strips[el.dataset.key]) el.scrollLeft = strips[el.dataset.key];
    });
    sc.scrollTop = resetScroll ? 0 : top;
    sc.scrollLeft = 0;
    $$("img.fade").forEach((i) => {
      if (loadedImages.has(i.getAttribute("src")) || (i.complete && i.naturalWidth)) i.classList.add("is-loaded");
    });
    $$("textarea.note").forEach(autoGrow);
    renderActivity();
  }
  function alignTabs() {
    const tabs = $(".tabs");
    const sc = $("#mainScroll");
    if (tabs && sc.scrollTop > tabs.offsetTop) sc.scrollTop = tabs.offsetTop;
  }
  function autoGrow(t) {
    t.style.height = "auto";
    t.style.height = `${Math.min(220, t.scrollHeight + 2)}px`;
  }

  // ------------------------------------------------------------------ sidebar
  const matchJob = (j, q) => !q || [j.slug, j.title, j.playbook, j.message].some((x) => String(x || "").toLowerCase().includes(q));
  const matchCamp = (c, q) => !q || [c.slug, c.title, c.product, c.brief].some((x) => String(x || "").toLowerCase().includes(q));
  function jobItem(j, cur, child) {
    const live = j.status === "running" && j.activity && ageSec(j.activity.time) < 900;
    return `
      <button class="job-item ${child ? "child" : ""} ${j.slug === cur ? "on" : ""}" data-action="open-job" data-slug="${esc(j.slug)}" title="${esc(j.activity?.message || j.message || "")}">
        <span class="dot tone-${tone(j.status)}"></span>
        <span class="job-item-main">
          <span class="job-item-title">${esc(j.title || j.slug)}</span>
          <span class="job-item-sub">${esc(live ? j.activity.message : statusLabel(j.status))}</span>
        </span>
        ${j.tasks_active ? `<span class="badge-mini" title="Nhiệm vụ agent đang mở">${j.tasks_active}</span>` : `<span class="job-item-pct">${Number(j.progress) || 0}%</span>`}
      </button>`;
  }
  function renderSidebar() {
    const q = state.search.trim().toLowerCase();
    const r = state.route;
    const curJob = r.view === "job" ? r.slug : "";
    const curCamp = r.view === "campaign" ? r.slug : r.view === "job" ? jobBy(r.slug)?.campaign || "" : "";
    $("#navHome").classList.toggle("on", r.view === "home");
    $("#navAgent").classList.toggle("on", r.view === "agent");
    const act = activeTasks();
    const running = act.filter((t) => t.status !== "queued").length;
    $("#navAgentCount").textContent = act.length ? String(act.length) : "";
    $("#navAgentCount").classList.toggle("live", running > 0);

    const grouped = new Set();
    const camps = state.campaigns
      .map((c) => {
        const vids = (c.videos || []).map(jobBy).filter(Boolean);
        vids.forEach((v) => grouped.add(v.slug));
        const shown = vids.filter((v) => matchJob(v, q));
        if (q && !matchCamp(c, q) && !shown.length) return "";
        const open = !state.collapsed[c.slug] || !!q;
        return `
          <div class="camp-group">
            <div class="camp-item ${r.view === "campaign" && r.slug === c.slug ? "on" : ""} ${curCamp === c.slug ? "has-cur" : ""}">
              <button class="camp-toggle" data-action="toggle-camp" data-slug="${esc(c.slug)}" title="${open ? "Thu gọn" : "Mở rộng"}">${ic(open ? "chevron" : "chevronRight", 12)}</button>
              <button class="camp-name" data-action="open-campaign" data-slug="${esc(c.slug)}">
                <span class="trunc">${esc(c.title)}</span>
                ${c.running || ["running", "waiting_approval"].includes(c.rough?.status) ? `<span class="dot tone-${c.rough?.status === "waiting_approval" ? "warn" : "info"}"></span>` : ""}
                <span class="job-item-pct">${c.video_count}</span>
              </button>
            </div>
            ${open ? `<div class="camp-children">${(q ? shown : vids).map((v) => jobItem(v, curJob, true)).join("") || `<div class="empty-sm child">Chưa có video</div>`}</div>` : ""}
          </div>`;
      })
      .join("");
    const loose = state.jobs.filter((j) => !grouped.has(j.slug) && !j.campaign && matchJob(j, q));
    $("#campList").innerHTML = camps || `<div class="empty-sm">${state.campaigns.length ? "Không có chiến dịch phù hợp" : "Chưa có chiến dịch"}</div>`;
    $("#looseLabel").style.display = loose.length ? "" : "none";
    $("#jobList").innerHTML = loose.map((j) => jobItem(j, curJob, false)).join("");
    const on = $("#sideScroll .job-item.on") || $("#sideScroll .camp-item.on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }
  function setConn(live) {
    const el = $("#conn");
    el.classList.toggle("live", live);
    el.querySelector("span").textContent = live ? "Trực tiếp" : "Đang kết nối lại";
  }

  // ------------------------------------------------------------------ shared components
  const seg = (action, opts, cur) =>
    `<div class="seg">${opts.map(([v, l]) => `<button class="${v === cur ? "on" : ""}" data-action="${action}" data-v="${esc(v)}">${esc(l)}</button>`).join("")}</div>`;
  const empty = (title, text, extra) => `<div class="empty"><b>${esc(title)}</b>${esc(text || "")}${extra || ""}</div>`;

  function miniFlow(stages, current, opts) {
    const st = stages || [];
    return `<div class="mflow ${opts?.lg ? "lg" : ""}">${st
      .map((s, i) => {
        const node = `<i class="mf-n st-${esc(s.status)} ${s.id === current ? "cur" : ""}" title="${i + 1}. ${esc(stageName(s))}: ${esc(STAGE_TXT[s.status] || s.status)}"></i>`;
        const done = ["done", "approved"].includes(s.status);
        return i < st.length - 1 ? `${node}<b class="${done ? "on" : ""}"></b>` : node;
      })
      .join("")}</div>`;
  }

  function activityLine(j, cls) {
    const a = j.activity;
    if (!a || !a.message) return `<div class="act-line ${cls || ""} muted">${esc(j.message || "Chưa có hoạt động")}</div>`;
    const stage = (j.stages || []).find((s) => s.id === a.step);
    const live = j.status === "running" && ageSec(a.time) < 900;
    return `<div class="act-line ${cls || ""} ${live ? "live" : ""}">
      ${live ? `<span class="pulse-dot"></span>` : `<span class="dot tone-${a.level === "error" ? "bad" : a.level === "warn" ? "warn" : "idle"}"></span>`}
      <span class="act-step">${esc(stageName(stage) || a.step || "")}</span>
      <span class="act-msg trunc">${esc(a.message)}</span>
      ${a.progress != null ? `<span class="act-pct">${a.progress}%</span>` : ""}
      <span class="act-time">${timeEl(a.time)}</span>
    </div>`;
  }

  function hintsBlock(hints, ctx) {
    if (!hints || !hints.length) return "";
    const kinds = state.meta.task_kinds || {};
    return `<div class="hints">${hints
      .map(
        (h) => `<div class="hint-row sev-${esc(h.severity)}">
          <span class="dot tone-${h.severity === "error" ? "bad" : h.severity === "warn" ? "warn" : "info"}"></span>
          <div class="hint-main"><b>${esc(h.title)}</b>${h.scene ? ` <span class="chip">cảnh ${esc(h.scene)}</span>` : ""}<div class="s">${esc(h.text)}</div></div>
          <div class="hint-actions">
            ${h.step === "storyboard" && !h.action && ctx?.job ? `<button class="btn sm" data-action="tab" data-tab="storyboard">Mở Storyboard</button>` : ""}
            ${h.action && ctx?.job ? `<button class="btn sm" data-action="task-form" data-kind="${esc(h.action)}" data-job="${esc(ctx.job)}" data-step="${esc(h.step || "")}" data-scene="${esc(h.scene || "")}" data-instruction="${esc(h.flag_id ? h.text : "")}">${ic("send", 12)} ${esc(kinds[h.action]?.label || "Giao agent")}</button>` : ""}
            ${h.flag_id && ctx?.job ? `<button class="btn ghost sm" data-action="clear-flag" data-job="${esc(ctx.job)}" data-id="${esc(h.flag_id)}" title="Đã xử lý / bỏ qua">Bỏ qua</button>` : ""}
          </div>
        </div>`
      )
      .join("")}</div>`;
  }

  function liveStrip(items) {
    if (!items.length) return `<div class="live-strip empty-strip"><span class="dot tone-idle"></span> Không có agent nào đang chạy. Giao việc từ một video hoặc chiến dịch để bắt đầu.</div>`;
    return `<div class="live-strip">${items.join("")}</div>`;
  }
  function liveItems() {
    const out = [];
    state.campaigns
      .filter((c) => c.rough?.configured && !c.rough.skipped && (["running", "waiting_approval", "changes_requested", "error"].includes(c.rough.status) || (c.rough.updated_at && ageSec(c.rough.updated_at) < 600)))
      .slice(0, 4)
      .forEach((c) => {
        const ro = c.rough;
        const ph = (ro.phases || []).find((p) => p.id === ro.current) || {};
        out.push(`<button class="live-card rough" data-action="open-campaign" data-slug="${esc(c.slug)}">
          <div class="lc-top">${ic("film", 13)}<span class="trunc t">Cắt thô · ${esc(c.title)}</span></div>
          <div class="lc-step">${esc(stageName(ph) || "")} · ${esc(STAGE_TXT[ro.status] || ro.status)}</div>
          <div class="lc-msg">${esc(ph.message || "")}</div>
          <div class="lc-bar"><i style="width:${ph.status === "running" && ph.progress != null ? ph.progress : ro.progress || 0}%"></i></div>
          <div class="lc-foot s">${timeEl(ro.updated_at)}</div>
        </button>`);
      });
    state.jobs
      .filter((j) => j.status === "running" || (j.activity && ageSec(j.activity.time) < 600))
      .sort((a, b) => ageSec(a.activity?.time || a.updated_at) - ageSec(b.activity?.time || b.updated_at))
      .slice(0, 6)
      .forEach((j) => {
        const st = (j.stages || []).find((s) => s.id === (j.activity?.step || j.current_step));
        const p = j.activity?.progress;
        out.push(`<button class="live-card" data-action="open-job" data-slug="${esc(j.slug)}">
          <div class="lc-top"><span class="pulse-dot ${j.status === "running" ? "" : "off"}"></span><span class="trunc t">${esc(j.title || j.slug)}</span></div>
          <div class="lc-step">${esc(stageName(st) || "")}</div>
          <div class="lc-msg">${esc(j.activity?.message || j.message || "")}</div>
          <div class="lc-bar"><i style="width:${p != null ? p : j.progress || 0}%"></i></div>
          <div class="lc-foot s">${timeEl(j.activity?.time || j.updated_at)}</div>
        </button>`);
      });
    activeTasks()
      .slice(0, 6)
      .forEach((t) => {
        const scope = t.job ? jobBy(t.job)?.title || t.job : campBy(t.campaign)?.title || t.campaign;
        out.push(`<button class="live-card task" data-action="task-view" data-id="${esc(t.id)}">
          <div class="lc-top">${ic("agent", 13)}<span class="trunc t">${esc(t.label)}</span></div>
          <div class="lc-step">${esc(scope || "")}</div>
          <div class="lc-msg">${esc(t.message || "")}</div>
          <div class="lc-foot">${taskPill(t.status)}<span class="s">${timeEl(t.updated_at)}</span></div>
        </button>`);
      });
    return out;
  }

  // ------------------------------------------------------------------ view: home
  function videoRows(list) {
    return list
      .map((j, i) => {
        const camp = j.campaign ? campBy(j.campaign) : null;
        const warn = (j.hints || []).filter((h) => h.severity !== "info").length;
        return `<tr class="row ${i === state.selIndex ? "is-sel" : ""}" data-action="open-job" data-slug="${esc(j.slug)}" data-i="${i}">
          <td>
            <div class="name-cell">
              <div class="thumb">${j.cover_url ? `<img class="fade" src="${esc(j.cover_url)}" loading="lazy" alt="" />` : ""}</div>
              <div style="min-width:0">
                <div class="t trunc">${esc(j.title || j.slug)}</div>
                <div class="s trunc">${camp ? esc(camp.title) : `<span class="mono">${esc(j.slug)}</span>`}</div>
              </div>
            </div>
          </td>
          <td>${miniFlow(j.stages, j.current_step)}<div class="s" style="margin-top:5px">${esc(stageName((j.stages || []).find((s) => s.id === j.current_step)) || "—")} · ${Number(j.progress) || 0}%</div></td>
          <td class="status-cell">${statusPill(j.status)}${activityLine(j, "compact")}</td>
          <td class="num">${warn ? `<span class="chip warn">${warn}</span>` : `<span class="muted">—</span>`}</td>
          <td class="num s">${timeEl(j.activity?.time || j.updated_at)}</td>
        </tr>`;
      })
      .join("");
  }
  const videoTable = (list) => `<div class="box table-box"><table class="table jobs-table">
      <colgroup><col /><col style="width:210px" /><col style="width:300px" /><col style="width:84px" /><col style="width:118px" /></colgroup>
      <thead><tr><th>Video</th><th>Luồng</th><th>Trạng thái hiện tại</th><th class="num">Cần chú ý</th><th class="num">Cập nhật</th></tr></thead>
      <tbody>${videoRows(list)}</tbody></table></div>`;

  function viewHome() {
    const q = state.search.trim().toLowerCase();
    const f = FILTERS[state.filter] || FILTERS.all;
    const jobs = state.jobs;
    const c = { running: jobs.filter(FILTERS.running).length, review: jobs.filter(FILTERS.review).length, done: jobs.filter(FILTERS.done).length };
    const camps = state.campaigns.filter((x) => matchCamp(x, q));
    const grouped = new Set(state.campaigns.flatMap((x) => x.videos || []));
    const loose = jobs.filter((j) => !grouped.has(j.slug) && !j.campaign && f(j) && matchJob(j, q));
    state.selIndex = Math.min(state.selIndex, Math.max(0, loose.length - 1));
    const at = activeTasks().length;

    return `<div class="page">
      <header class="page-head">
        <div>
          <h1>Tổng quan</h1>
          <p class="page-sub">${state.campaigns.length} chiến dịch · ${jobs.length} video · ${c.running} đang chạy · ${c.review} chờ duyệt · ${c.done} hoàn tất${at ? ` · ${at} nhiệm vụ agent đang mở` : ""}</p>
        </div>
        <div class="page-actions">
          <button class="btn" data-action="video-form">${ic("plus", 14)} Video mới</button>
          <button class="btn primary" data-action="campaign-form">${ic("plus", 14)} Chiến dịch mới</button>
        </div>
      </header>

      <section class="section">
        <div class="section-head"><h2>Đang diễn ra</h2><a class="link-btn" data-action="go-agent">Hàng đợi agent ${ic("chevronRight", 12)}</a></div>
        ${liveStrip(liveItems())}
      </section>

      <section class="section">
        <div class="section-head"><h2>Chiến dịch</h2><span class="s">${camps.length}</span></div>
        ${
          camps.length
            ? `<div class="camp-grid">${camps.map(campCard).join("")}</div>`
            : empty("Chưa có chiến dịch", "Một chiến dịch gom nhiều video cùng sản phẩm, cùng brief.", `<div style="margin-top:12px"><button class="btn primary" data-action="campaign-form">${ic("plus", 14)} Tạo chiến dịch đầu tiên</button></div>`)
        }
      </section>

      <section class="section">
        <div class="section-head">
          <div><h2>Video lẻ</h2><div class="hint">Video chưa thuộc chiến dịch nào. Mở video và chọn chiến dịch ở đầu trang để gom lại.</div></div>
          ${seg("filter", [["all", "Tất cả"], ["running", "Đang chạy"], ["review", "Chờ duyệt"], ["done", "Hoàn tất"]], state.filter)}
        </div>
        ${loose.length ? videoTable(loose) : empty("Không có video lẻ phù hợp", "")}
      </section>
      <p class="s" style="margin:0 2px 32px">Phím tắt: <kbd>/</kbd> tìm, <kbd>J</kbd> <kbd>K</kbd> chọn, <kbd>Enter</kbd> mở, <kbd>N</kbd> video mới, <kbd>?</kbd> tất cả.</p>
    </div>`;
  }

  function campCard(c) {
    const vids = (c.videos || []).map(jobBy).filter(Boolean);
    const la = c.latest_activity;
    return `<button class="camp-card" data-action="open-campaign" data-slug="${esc(c.slug)}">
      <div class="cc-head">
        <div class="cc-title trunc">${esc(c.title)}</div>
        ${c.origin === "rough-chat" ? `<span class="chip" title="Phiên cắt thô bắt đầu từ chat">Từ chat</span>` : ""}
        ${c.running ? `<span class="status"><span class="dot tone-info"></span>Đang chạy</span>` : c.review ? `<span class="status"><span class="dot tone-warn"></span>Chờ duyệt</span>` : ""}
      </div>
      <div class="s trunc">${esc(c.product || c.brief || "Chưa có mô tả")}</div>
      ${
        c.rough?.configured && !c.rough.skipped
          ? `<div class="cc-rough st-${esc(c.rough.status)}"><span class="s">${ic("film", 11)} Cắt thô · ${esc(stageName((c.rough.phases || []).find((p) => p.id === c.rough.current)) || "")} · ${esc(STAGE_TXT[c.rough.status] || c.rough.status)}</span><div class="cc-bar"><i style="width:${c.rough.progress || 0}%"></i></div></div>`
          : ""
      }
      <div class="cc-bar"><i style="width:${c.progress || 0}%"></i></div>
      <div class="cc-stats">
        <span><b>${c.video_count}</b> video</span>
        <span><b>${c.running}</b> đang chạy</span>
        <span><b>${c.review}</b> chờ duyệt</span>
        <span><b>${c.done}</b> xong</span>
        ${c.attention ? `<span class="warn-text"><b>${c.attention}</b> cần chú ý</span>` : ""}
      </div>
      <div class="cc-videos">${vids
        .slice(0, 4)
        .map((v) => `<div class="cc-v"><span class="trunc">${esc(v.title || v.slug)}</span>${miniFlow(v.stages, v.current_step)}</div>`)
        .join("")}${vids.length > 4 ? `<div class="s">+${vids.length - 4} video khác</div>` : ""}${vids.length ? "" : `<div class="s">Chưa có video</div>`}</div>
      ${la ? `<div class="cc-foot s trunc">${esc(la.message)} · ${timeEl(la.time)}</div>` : `<div class="cc-foot s">Cập nhật ${timeEl(c.updated_at)}</div>`}
    </button>`;
  }

  // ------------------------------------------------------------------ view: campaign
  function viewCampaign() {
    const c = campBy(state.route.slug);
    if (!c) {
      return `<div class="page">${empty("Không tìm thấy chiến dịch", state.route.slug, `<div style="margin-top:14px"><button class="btn" data-action="go-home">${ic("arrowLeft", 14)} Về tổng quan</button></div>`)}</div>`;
    }
    const vids = (c.videos || []).map(jobBy).filter(Boolean);
    const ctasks = state.tasks.filter((t) => t.campaign === c.slug).slice(0, 12);
    return `<div class="page">
      <div class="crumbs"><a data-action="go-home">Tổng quan</a><span>/</span><span>Chiến dịch</span></div>
      <div class="job-head">
        <div style="min-width:0">
          <div class="title-row"><h1>${esc(c.title)}</h1>${c.running ? statusPill("running") : c.review ? statusPill("waiting_approval") : ""}${c.origin === "rough-chat" ? `<span class="chip" title="Phiên cắt thô bắt đầu từ yêu cầu trong chat">Từ chat</span>` : ""}</div>
          <div class="job-meta">
            ${c.product ? `<span>Sản phẩm <b>${esc(c.product)}</b></span>` : ""}
            ${(c.platforms || []).length ? `<span>Nền tảng <b>${esc(c.platforms.join(", "))}</b></span>` : ""}
            <span><b>${c.video_count}</b> video</span>
            <span>Cập nhật ${timeEl(c.updated_at)}</span>
          </div>
        </div>
        <div class="job-actions">
          <button class="btn" data-action="campaign-form" data-slug="${esc(c.slug)}">${ic("edit", 14)} Sửa</button>
          <button class="btn" data-action="video-form" data-campaign="${esc(c.slug)}">${ic("plus", 14)} Thêm video</button>
          <button class="btn primary" data-action="task-form" data-campaign="${esc(c.slug)}" data-kind="${vids.length ? "build_campaign" : "plan_campaign"}">${ic("send", 14)} Giao việc cho agent</button>
        </div>
      </div>

      ${macroFlow(c, roughOf(c))}

      ${c.brief || c.goal ? `<div class="brief-box">${c.goal ? `<div><span class="muted">Mục tiêu:</span> ${esc(c.goal)}</div>` : ""}${c.brief ? `<div class="brief-text">${esc(c.brief)}</div>` : ""}</div>` : ""}

      <div class="box stats" style="margin:18px 0 24px">
        <div class="stat"><div class="stat-v">${c.video_count}</div><div class="stat-l">Video</div></div>
        <div class="stat"><div class="stat-v">${c.running}</div><div class="stat-l">Đang chạy</div></div>
        <div class="stat"><div class="stat-v">${c.review}</div><div class="stat-l">Chờ duyệt</div></div>
        <div class="stat"><div class="stat-v">${c.done}</div><div class="stat-l">Hoàn tất</div></div>
        <div class="stat"><div class="stat-v">${c.attention}</div><div class="stat-l">Cần chú ý</div></div>
        <div class="stat"><div class="stat-v">${c.progress}%</div><div class="stat-l">Tiến độ trung bình</div></div>
      </div>

      ${roughSection(c)}

      <section class="section" id="campVideos">
        <div class="section-head"><h2><span class="sec-n">3</span>Dạng video và luồng dựng của từng video</h2><span class="s">${videosSourceNote(c)}</span></div>
        ${
          vids.length
            ? `<div class="vflow-list">${vids.map(videoFlowRow).join("")}</div>`
            : empty("Chiến dịch chưa có video", "Thêm video thủ công, hoặc giao agent lên kế hoạch danh sách video từ brief.", `<div style="margin-top:12px;display:flex;gap:8px;justify-content:center"><button class="btn" data-action="video-form" data-campaign="${esc(c.slug)}">${ic("plus", 14)} Thêm video</button><button class="btn primary" data-action="task-form" data-campaign="${esc(c.slug)}" data-kind="plan_campaign">${ic("send", 14)} Giao agent lên kế hoạch</button></div>`)
        }
      </section>

      <section class="section">
        <div class="section-head"><h2>Nhiệm vụ agent của chiến dịch</h2><span class="s">${ctasks.length}</span></div>
        ${ctasks.length ? taskTable(ctasks, true) : empty("Chưa có nhiệm vụ", "")}
      </section>
    </div>`;
  }

  function videoFlowRow(j) {
    const warn = (j.hints || []).filter((h) => h.severity !== "info");
    return `<button class="vflow" data-action="open-job" data-slug="${esc(j.slug)}">
      <div class="vf-thumb thumb">${j.cover_url ? `<img class="fade" src="${esc(j.cover_url)}" loading="lazy" alt="" />` : ""}</div>
      <div class="vf-main">
        <div class="vf-head"><span class="t trunc">${esc(j.title || j.slug)}</span>${statusPill(j.status)}${j.tasks_active ? `<span class="chip">${ic("agent", 11)} ${j.tasks_active}</span>` : ""}${warn.length ? `<span class="chip warn">${warn.length} cần chú ý</span>` : ""}<span class="vf-pct">${Number(j.progress) || 0}%</span></div>
        ${miniFlow(j.stages, j.current_step, { lg: true })}
        <div class="vf-labels">${(j.stages || []).map((s) => `<span class="${s.id === j.current_step ? "cur" : ""}">${esc(stageName(s))}</span>`).join("")}</div>
        ${activityLine(j)}
      </div>
    </button>`;
  }

  // ---------------------------------------------------------------- campaign flow: 1 create campaign -> 2 rough cut of the source -> 3 videos
  const roughOf = (c) => (state.rough && state.rough.slug === c.slug ? state.rough : c.rough) || null;

  function macroFlow(c, ro) {
    const vids = (c.videos || []).map(jobBy).filter(Boolean);
    const cfg = !!ro?.configured;
    const partial = cfg && !ro.skipped && ro.status === "idle" && (ro.progress || 0) > 0;
    const rst = ro?.skipped ? "skipped" : cfg ? ro.status : "idle";
    const cur = (ro?.phases || []).find((p) => p.id === ro.current);
    const vst = !vids.length ? "idle" : vids.every((v) => ["done", "approved"].includes(v.status)) ? "done" : vids.some((v) => v.status === "running") ? "running" : vids.some((v) => ["waiting_approval", "changes_requested"].includes(v.status)) ? "waiting_approval" : "idle";
    const steps = [
      { n: 1, t: "Tạo chiến dịch", st: "done", l: esc(c.title), s: `Tạo ${timeEl(c.created_at)}`, go: "" },
      {
        n: 2,
        t: "Cắt thô source",
        st: rst,
        l: ro?.skipped ? "Bỏ qua: footage đã chọn sẵn" : cfg ? `${ro.source?.videos ?? 0} clip thô · ${ro.progress || 0}%` : "Chưa chọn thư mục source",
        s: ro?.skipped ? esc(ro.source_dir || "") : cfg && cur ? `Giai đoạn: ${esc(stageName(cur))}` : "Bấm để cấu hình",
        go: "rough-flow",
      },
      { n: 3, t: "Dạng video & luồng dựng", st: vst, l: `${vids.length} video`, s: ro?.effective_source ? "Dùng source đã cắt" : cfg && !ro.skipped ? "Chờ có source đã cắt" : "Thêm video để dựng", go: "campVideos" },
    ];
    return `<div class="macro">${steps
      .map((x, i) => `<button class="macro-step st-${esc(x.st)}" data-action="macro-go" data-go="${x.go}" ${x.go ? "" : "disabled"}>
          <span class="fn-top"><span class="fn-idx">${x.n}</span><span class="fn-state">${esc(x.n === 2 && partial ? "Đang dang dở" : STAGE_TXT[x.st] || x.st)}</span></span>
          <span class="macro-title">${esc(x.t)}</span>
          <span class="macro-line trunc">${x.l}</span>
          <span class="macro-sub trunc">${x.s}</span>
        </button>${i < steps.length - 1 ? `<span class="macro-edge ${["done", "approved", "skipped"].includes(x.st) ? "on" : ""}"></span>` : ""}`)
      .join("")}</div>`;
  }

  function videosSourceNote(c) {
    const ro = roughOf(c);
    if (ro?.effective_source) return `Footage: ${esc(ro.effective_source)}`;
    if (ro?.configured && !ro.skipped) return "Footage dùng thư mục source sau khi cắt xong";
    return "Bấm vào một video để xem chi tiết từng bước";
  }

  const cmdLine = (cmd) => `<div class="cmd"><div class="code-line">${esc(cmd)}</div><button class="btn ghost sm" data-action="copy-text" data-text="${esc(cmd)}" title="Sao chép lệnh">${ic("copy", 12)}</button></div>`;
  const pathLine = (p) => (p ? `<span class="mono">${esc(p)}</span> <button class="link-btn" data-action="copy-text" data-text="${esc(p)}">sao chép</button>` : "—");

  function roughSection(c) {
    const ro = roughOf(c);
    if (!ro) return "";
    const det = ro.detail || null;
    const phases = ro.phases || [];
    const sel = phases.some((p) => p.id === state.roughStep) ? state.roughStep : ro.current || phases[0]?.id;
    const src = ro.source || {};
    const pill = ro.skipped ? statusPill("skipped") : ro.configured ? (ro.status === "idle" && (ro.progress || 0) > 0 ? `<span class="status"><span class="dot tone-warn"></span>Đang dang dở</span>` : statusPill(ro.status)) : "";
    const head = `<div class="section-head" id="roughFlow">
        <h2><span class="sec-n">2</span>Cắt thô source video ${pill}</h2>
        <div class="fd-actions">
          <button class="btn sm" data-action="rough-config">${ic("edit", 12)} ${ro.configured ? "Cấu hình" : "Chọn thư mục source"}</button>
          ${ro.configured && !ro.skipped ? `<button class="btn primary sm" data-action="task-form" data-campaign="${esc(c.slug)}" data-kind="rough_cut">${ic("send", 12)} Giao agent cắt thô</button>` : ""}
          ${ro.configured ? `<button class="btn ghost sm" data-action="rough-skip" data-skipped="${ro.skipped ? "0" : "1"}">${ro.skipped ? "Cắt thô lại" : "Bỏ qua cắt thô"}</button>` : ""}
        </div>
      </div>`;
    if (!ro.configured) {
      return `<section class="section">${head}${empty("Chưa chọn thư mục source thô", "Chọn thư mục video thô của bạn. Hub theo dõi từng giai đoạn của skill cattho (kiểm kê, đo, kế hoạch, duyệt review, xuất) và cập nhật đường dẫn source sau khi cắt để các video dựng từ đó. Footage đã chọn sẵn thì bấm “Bỏ qua cắt thô”.", `<div style="margin-top:12px"><button class="btn primary" data-action="rough-config">${ic("folder", 14)} Chọn thư mục source</button></div>`)}</section>`;
    }
    const grp = (src.groups || []).map((g) => `${esc(g.name)} (${g.clips})`).join(", ");
    const kv = [
      ["Source thô (bạn cung cấp)", `${pathLine(ro.source_dir)}<div class="s">${src.exists ? `${src.videos} clip${src.archives ? ` · ${src.archives} file nén` : ""}${src.truncated ? " (đếm dở)" : ""}${grp ? ` · nhóm: ${grp}` : ""}` : "Không thấy thư mục này trên máy"}</div>`],
      ["Loại footage", ro.kind === "silent" ? "Không ai nói (silent): bỏ Whisper" : "Có người nói trước ống kính (auto)"],
      ["Thư mục kết quả", pathLine(ro.out_dir)],
      ["Thư mục làm việc", pathLine(ro.work_dir)],
      ["Source dùng để dựng video", ro.effective_source ? `${pathLine(ro.effective_source)}<div class="s">${ro.skipped ? "Footage đã chọn sẵn, dùng thẳng thư mục source" : "Đã cập nhật sau khi export; mọi video của chiến dịch dùng thư mục này"}</div>` : `<span class="muted">Chưa có: tự cập nhật khi giai đoạn Xuất xong</span>`],
    ];
    if (ro.skipped) {
      return `<section class="section">${head}<dl class="kv box">${kv.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl></section>`;
    }
    return `<section class="section">${head}
      <dl class="kv box">${kv.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl>
      ${roughLive(ro)}
      ${roughFlow(ro, sel)}
      ${roughStoryboard(ro)}
      ${roughDetail(ro, sel, det)}
    </section>`;
  }


  // ---------------------------------------------------------------- what the rough cut is doing right now
  function roughLive(ro) {
    const cur = (ro.phases || []).find((p) => p.status === "running") || (ro.phases || []).find((p) => ["waiting_approval", "changes_requested", "error"].includes(p.status));
    if (!cur) return "";
    const run = cur.status === "running";
    return `<div class="fd-live on rough-live" style="margin:14px 0 0">${run ? `<span class="pulse-dot"></span>` : `<span class="dot tone-${tone(cur.status)}"></span>`}<div style="flex:1;min-width:0"><b>${esc(stageName(cur))}</b> · ${esc(STAGE_TXT[cur.status] || cur.status)}${cur.message ? `: ${esc(cur.message)}` : ""}${run && cur.progress != null ? `<div class="lc-bar" style="margin-top:6px"><i style="width:${cur.progress}%"></i></div>` : ""}</div>${cur.updated_at ? `<span class="s">${timeEl(cur.updated_at)}</span>` : ""}</div>`;
  }

  // ---------------------------------------------------------------- storyboard of the raw footage: frames + what was measured, said and kept
  const tcode = (t) => {
    const v = Math.max(0, Number(t) || 0);
    const m = Math.floor(v / 60);
    return `${m}:${(v - m * 60).toFixed(1).padStart(4, "0")}`;
  };
  const SEG_LABEL = { usable: "Dùng được", speech: "Có lời", drop: "Bị loại", pick: "Đoạn chọn", alt: "Take phụ", broll: "B-roll / cảnh không lời" };

  function roughStoryboard(ro) {
    const k = state.roughClips;
    const head = (extra) => `<div class="rc-board" id="roughBoard"><div class="fd-label" style="margin:16px 0 8px">${ic("film", 13)} Storyboard footage thô: khung hình từng clip, phần dùng được, lời nói và đoạn đã chọn ${extra || ""}</div>`;
    if (!k || (!k.clips && !(k.pending || []).length)) {
      return `${head()}<div class="empty-sm">Chưa có khung hình. Khi chạy <span class="mono">rough_cut.py look</span>, mỗi clip được chụp thành một dải khung hình và hiện ở đây ngay khi đo xong.</div></div>`;
    }
    const groups = k.groups || [];
    const grp = groups.some((g) => g.name === state.rcGroup) ? state.rcGroup : "";
    const shown = groups.filter((g) => !grp || g.name === grp);
    const legend = `<div class="rc-legend">${[["usable", "Dùng được"], ["bad", "Hỏng (tối, mờ, rung…)"], ["speech", "Có lời"], ["drop", "Bị loại"], ["pick", "Đoạn chọn"], ["alt", "Take phụ"], ["broll", "B-roll"]].map(([c, l]) => `<span><i class="seg-sw ${c}"></i>${l}</span>`).join("")}</div>`;
    const tabs = groups.length > 1 ? seg("rc-group", [["", `Tất cả (${k.clips})`], ...groups.map((g) => [g.name, `${g.name} (${g.clips.length})`])], grp) : "";
    const pend = (k.pending || []).length;
    return `${head(`<span class="muted">· ${k.clips} clip · ${k.frames} khung hình${pend ? ` · ${pend} clip chờ đo` : ""}</span>`)}
      <div class="rc-bar">${tabs}${legend}</div>
      ${shown.map((g) => `<div class="rc-group">${groups.length > 1 ? `<div class="rc-gname mono">${esc(g.name)}</div>` : ""}${g.clips.map((c) => rcClip(c, k.legend || {})).join("")}</div>`).join("")}
      ${pend ? `<div class="rc-pending"><span class="s">Chờ đo hình:</span> ${(k.pending || []).slice(0, 40).map((x) => `<span class="chip mono" title="${esc(x.group)}">${esc(x.name)}</span>`).join("")}${pend > 40 ? `<span class="s">+${pend - 40}</span>` : ""}</div>` : ""}
    </div>`;
  }

  function rcClip(c, legend) {
    const key = `${c.group}/${c.name}`;
    const n = c.frames.length;
    const total = n && c.step ? Math.max(n * c.step, c.duration) : c.duration || 1;
    const pct = (t) => Math.max(0, Math.min(100, (t / total) * 100));
    const bar = (a, b, cls, title) => `<i class="rs ${cls}" style="left:${pct(a).toFixed(2)}%;width:${Math.max(0.4, pct(b) - pct(a)).toFixed(2)}%" title="${esc(title)}"></i>`;
    const lk = c.look;
    const pl = c.plan;
    const rowPicture = lk ? [...(lk.usable || []).map(([a, b]) => bar(a, b, "usable", `Dùng được ${tcode(a)}–${tcode(b)}`)), ...(lk.bad || []).map((x) => bar(x.a, x.b, `bad c-${x.code}`, `${legend[x.code] || x.code} ${tcode(x.a)}–${tcode(x.b)}`))].join("") : "";
    const rowSpeech = [...(c.speech || []).map((x) => bar(x.s, x.e, "speech", `${tcode(x.s)}  ${x.text}`)), ...((pl && pl.dropped) || []).map((x) => bar(x.s, x.e, "drop", `Loại (${x.status}) ${tcode(x.s)}  ${x.text}`))].join("");
    const rowCut = pl
      ? [...pl.picks.flatMap((x) => x.ranges.map(([a, b]) => bar(a, b, "pick", `Đoạn chọn ${tcode(a)}–${tcode(b)}${x.text ? `  ${x.text}` : ""}${x.voice_only ? " (chỉ lấy tiếng)" : ""}`))),
         ...pl.alts.flatMap((x) => x.ranges.map(([a, b]) => bar(a, b, "alt", `Take phụ ${tcode(a)}–${tcode(b)}${x.text ? `  ${x.text}` : ""}`))),
         ...(pl.broll || []).map(([a, b]) => bar(a, b, "broll", `B-roll ${tcode(a)}–${tcode(b)}`))].join("")
      : "";
    const chips = [
      lk ? `<span class="chip ok" title="Phần hình dùng được">dùng được ${num(lk.usable_s, 1)} s</span>` : "",
      ...Object.entries((lk && lk.why) || {}).map(([w, s]) => `<span class="chip warn" title="Giây bị loại vì ${esc(w)}">${esc(w)} ${num(s, 1)} s</span>`),
      pl ? `<span class="chip">chọn ${pl.picks.length}${pl.alts.length ? ` · phụ ${pl.alts.length}` : ""}${(pl.broll || []).length ? ` · b-roll ${pl.broll.length}` : ""}</span><span class="chip info">giữ ${num(pl.kept_s, 1)} s</span>` : "",
    ].join("");
    const says = (c.speech || []).length || (pl && pl.dropped.length)
      ? `<details class="rc-says"><summary>Lời nói và đoạn bị loại (${(c.speech || []).length} câu${pl && pl.dropped.length ? ` · ${pl.dropped.length} loại` : ""})</summary>${(c.speech || []).map((x) => `<div class="rc-line"><span class="mono">${tcode(x.s)}</span>${esc(x.text)}</div>`).join("")}${pl && pl.dropped.length ? `<div class="rc-line drop-h">Bị loại</div>${pl.dropped.map((x) => `<div class="rc-line"><span class="mono">${tcode(x.s)}</span><span class="tag">${esc(x.status)}</span>${esc(x.text)}</div>`).join("")}` : ""}${pl && pl.note ? `<div class="rc-line"><span class="tag">ghi chú</span>${esc(pl.note)}</div>` : ""}</details>`
      : "";
    return `<article class="rc-clip">
      <header><span class="mono rc-name trunc">${esc(c.name)}</span><span class="s">${c.duration ? `${num(c.duration, 1)} s` : ""}</span><span class="rc-chips">${chips}</span></header>
      <div class="rc-scroll" data-key="${esc(key)}"><div class="rc-inner" style="--n:${Math.max(1, n)}">
        ${n ? `<div class="rc-strip">${c.frames.map((f, i) => `<button class="rc-frame" data-action="lb-frame" data-clip="${esc(key)}" data-i="${i}" title="${tcode(f.t)}"><img src="${esc(f.url)}" loading="lazy" alt="" /><span class="rc-t">${tcode(f.t)}</span></button>`).join("")}</div>` : `<div class="rc-strip none">Chưa có khung hình cho clip này (chạy look không có --no-frames)</div>`}
        <div class="rc-row" data-l="Hình">${rowPicture}</div>
        <div class="rc-row" data-l="Lời">${rowSpeech}</div>
        <div class="rc-row" data-l="Cắt">${rowCut}</div>
      </div></div>
      ${says}
    </article>`;
  }

  function roughFlow(ro, sel) {
    const phases = ro.phases || [];
    const n = phases.length || 9;
    const cx = (id) => ((phases.findIndex((p) => p.id === id) + 0.5) / n) * 1000;
    const loops = (ro.loops || []).map((lp) => {
      const from = phases.find((p) => p.id === lp.from);
      const active = from && from.status === lp.when;
      const x1 = cx(lp.from);
      const x2 = cx(lp.to);
      if (x1 < 0 || x2 < 0) return { svg: "", label: "" };
      return {
        svg: `<path class="${active ? "active" : ""}" d="M ${x1} 2 C ${x1} 44, ${x2} 44, ${x2} 2" vector-effect="non-scaling-stroke"><title>${esc(lp.label)}</title></path>`,
        label: active ? `<span class="loop-label active" style="left:${((x1 + x2) / 2 / 10).toFixed(2)}%">${esc(lp.label)}</span>` : "",
      };
    });
    return `<div class="flow-wrap"><div class="flow rough-flow">
        <div class="flow-row">${phases
          .map((p, i) => {
            const node = `<button class="fnode st-${esc(p.status)} ${p.id === ro.current ? "cur" : ""} ${p.id === sel ? "sel" : ""}" data-action="rough-node" data-phase="${esc(p.id)}" title="${esc(p.hint)}">
                <span class="fn-top"><span class="fn-idx">${i}</span><span class="fn-state">${esc(STAGE_TXT[p.status] || p.status)}</span></span>
                <span class="fn-title">${esc(stageName(p))}</span>
                <span class="fn-sub">${esc(p.tools)}</span>
                ${p.status === "running" ? `<span class="fn-bar ${p.progress == null ? "indet" : ""}"><i style="width:${p.progress == null ? 35 : p.progress}%"></i></span>` : ""}
              </button>`;
            if (i === phases.length - 1) return node;
            const done = ["done", "approved", "skipped"].includes(p.status);
            return `${node}<span class="fedge ${done ? "on" : ""} ${done && phases[i + 1].status === "running" ? "live" : ""}"></span>`;
          })
          .join("")}</div>
        <div class="flow-loops"><svg viewBox="0 0 1000 46" preserveAspectRatio="none" aria-hidden="true">${loops.map((l) => l.svg).join("")}</svg>${loops.map((l) => l.label).join("")}</div>
      </div></div>`;
  }

  function roughDetail(ro, id, det) {
    const phases = ro.phases || [];
    const p = phases.find((x) => x.id === id);
    if (!p) return "";
    const idx = phases.indexOf(p);
    const logs = (det?.log || []).filter((e) => e.phase === id).slice(-14).reverse();
    const cmds = det?.commands?.[id] || [];
    const art = det?.artifacts || {};
    const live = p.message ? `<div class="fd-live ${p.status === "running" ? "on" : ""}">${p.status === "running" ? `<span class="pulse-dot"></span>` : `<span class="dot tone-${tone(p.status)}"></span>`}<div style="flex:1;min-width:0">${esc(p.message)}${p.progress != null && p.status === "running" ? `<div class="lc-bar" style="margin-top:6px"><i style="width:${p.progress}%"></i></div>` : ""}</div>${p.updated_at ? `<span class="s">${timeEl(p.updated_at)}</span>` : ""}</div>` : "";
    const rows = [];
    let body = "";
    const sheets = det?.sheets || [];
    const sheetGrid = (list) => (list.length ? `<div class="media-grid sm">${list.map((sh) => `<div class="media media-contact"><img class="fade" src="${esc(sh.url)}?v=${sh.mtime}" loading="lazy" alt="" data-action="lb-rough" data-name="${esc(sh.name)}" /><div class="media-foot"><span class="trunc">${esc(sh.name)}</span></div></div>`).join("")}</div>` : "");
    if (id === "inventory") {
      rows.push(["Clip thô", `${ro.source?.videos || 0}`], ["File nén", `${ro.source?.archives || 0}`], ["analysis.json", art.analysis ? "có" : "chưa có"]);
      body = sheetGrid(sheets.filter((x) => x.name.startsWith("clips")));
    } else if (id === "kind") {
      rows.push(["Loại đã chọn", ro.kind === "silent" ? "silent (không ai nói)" : "auto (có người nói)"]);
    } else if (id === "measure") {
      rows.push(["Clip đã đo hình", `${art.look || 0}`], ["Clip đã phiên âm", ro.kind === "silent" ? "bỏ qua (silent)" : `${art.transcripts || 0}`]);
    } else if (id === "plan") {
      const gs = det?.groups || [];
      rows.push(["plan.json", art.plan ? "có" : "chưa có"], ["Nhóm", `${gs.length}`]);
      if (gs.length) {
        body = `<div class="box table-box" style="margin-top:12px"><table class="table"><thead><tr><th>Nhóm</th><th class="num">Clip</th><th class="num">Đoạn chọn</th><th class="num">Take phụ</th><th class="num">B-roll</th><th class="num">Chỉ tiếng</th><th class="num">Giữ lại</th></tr></thead><tbody>${gs
          .map((g) => `<tr><td class="mono">${esc(g.name)}</td><td class="num">${g.clips}</td><td class="num">${g.picks}</td><td class="num">${g.alternates}</td><td class="num">${g.broll}</td><td class="num">${g.voice_only}</td><td class="num">${num(g.kept_s, 1)} s</td></tr>`)
          .join("")}</tbody></table></div>`;
      }
    } else if (id === "review") {
      const dec = ro.review || {};
      rows.push(["review.md", art.review ? "đã có" : "chưa có"], ["edits.json", art.edits ? "có (quyết định của bạn)" : "chưa có"], ["Quyết định", dec.decision === "approved" ? "Đã duyệt: được export" : dec.decision === "changes_requested" ? "Yêu cầu sửa lại" : "Chưa có"]);
      const canDecide = art.review && ["waiting_approval", "approved", "changes_requested"].includes(p.status);
      body = `${det?.review_md ? `<div class="fd-label" style="margin-top:12px">review.md (đọc hết trước khi duyệt)</div><div class="box"><pre class="pre" style="max-height:300px;overflow:auto">${esc(det.review_md)}</pre></div>` : ""}
        ${sheetGrid(sheets.filter((x) => x.name.startsWith("review_")))}
        ${
          canDecide
            ? `<div class="gate"><div class="gate-t">${ic("check", 14)} Cổng duyệt: xem review.md và các sheet rồi quyết định</div>
                <div class="s">Chưa duyệt thì agent không được export. Yêu cầu sửa: agent đọc ghi chú, sửa edits.json rồi chạy lại plan, refine, review.</div>
                <textarea class="textarea" id="roughNote" rows="3" placeholder="Ghi chú khi yêu cầu sửa: take nào sai, cảnh nào bỏ, ai ngồi ngoài khung...">${esc(state.roughNote || dec.note || "")}</textarea>
                <div class="gate-actions"><button class="btn" data-action="rough-decide" data-decision="changes_requested">Yêu cầu sửa lại</button><button class="btn primary" data-action="rough-decide" data-decision="approved">${ic("check", 14)} Duyệt: cho phép export</button></div>
                ${dec.note ? `<div class="s">Ghi chú gần nhất: ${esc(dec.note)}</div>` : ""}</div>`
            : ""
        }`;
    } else if (id === "export") {
      rows.push(["Nhật ký cắt", art.export_log ? "_log/cut-log.md" : "chưa có"], ["Source sau khi cắt", ro.cut_source_dir || "chưa cập nhật"]);
      const outs = det?.outputs || [];
      body = `${outs.length ? `<div class="fd-label" style="margin-top:12px">Bản ghép</div>${outs.map((o) => `<div class="s mono">${esc(o.name)} · ${o.size_mb} MB</div>`).join("")}` : ""}
        <div class="gate"><div class="gate-t">${ic("folder", 14)} Source sau khi cắt</div><div class="s">Hub tự cập nhật khi Xuất xong. Nếu kết quả nằm ở thư mục khác, đặt lại ở “Cấu hình”.</div><div style="margin-top:6px">${pathLine(ro.cut_source_dir)}</div></div>`;
    } else if (id === "report") {
      rows.push(["DOC-TRUOC.md", art.doc ? "đã có" : "chưa có"]);
      body = det?.doc_md ? `<div class="box" style="margin-top:12px"><pre class="pre" style="max-height:300px;overflow:auto">${esc(det.doc_md)}</pre></div>` : "";
    }
    return `<div class="fdetail">
      <div class="fd-head"><div>
        <div class="fd-title"><span class="fn-idx">${idx}</span>${esc(p.label)} ${statusPill(p.status)}</div>
        <div class="s">${esc(p.hint)}${p.started_at ? ` · bắt đầu ${timeEl(p.started_at)}` : ""}</div></div></div>
      ${live}
      <div class="fd-grid">
        <div>
          <div class="fd-label">Nhật ký giai đoạn này</div>
          ${logs.length ? `<div class="fd-log">${logs.map((e) => `<div class="ev tone-${e.level === "error" ? "bad" : tone(e.status)}"><div class="ev-top"><span class="ev-step">${esc(STAGE_TXT[e.status] || e.status)}${e.agent ? ` · ${esc(e.agent)}` : ""}</span>${timeEl(e.time)}</div><div class="ev-msg">${esc(e.message)}${e.progress != null ? ` <span class="muted">(${e.progress}%)</span>` : ""}</div></div>`).join("")}</div>` : `<div class="empty-sm">Chưa có báo cáo cho giai đoạn này.</div>`}
        </div>
        <div>
          <div class="fd-label">Kết quả của giai đoạn</div>
          <dl class="kv compact">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
        </div>
      </div>
      ${body}
      ${cmds.length ? `<div class="fd-label" style="margin-top:14px">Lệnh của giai đoạn này (agent chạy; bạn có thể chạy tay)</div>${cmds.map(cmdLine).join("")}` : ""}
    </div>`;
  }

  document.addEventListener("input", (e) => {
    if (e.target && e.target.id === "roughNote") state.roughNote = e.target.value;
  });

  // ----- rough-cut config form
  function sheetRough(status) {
    const sh = state.sheet;
    const c = campBy(sh.campaign) || {};
    const ro = roughOf(c) || {};
    const bridge = !!state.bridge.antigravity;
    return `${sheetHead("Cắt thô source video", "Chọn thư mục video thô của bạn; Hub theo dõi từng giai đoạn của skill cattho")}
      <div class="sheet-body"><form class="form" id="rcForm" autocomplete="off">
        <div class="field"><label>Thư mục source thô (trên máy này)</label><input type="text" name="source_dir" value="${esc(ro.source_dir || "")}" data-autofocus placeholder="VD: D:\\footage\\saiza-thang-12" /><div class="hint">Mỗi thư mục con là một nhóm (người nói / chủ đề / ngày quay); clip để rời là một nhóm. File nén được giải nén vào chính thư mục này.</div></div>
        <div class="field"><label>Thư mục kết quả</label><input type="text" name="out_dir" value="${esc(ro.out_dir || "")}" placeholder="Để trống: <cha của source>/<tên source>-cattho" /></div>
        <div class="row-2">
          <div class="field"><label>Loại footage</label><select class="select" name="kind"><option value="auto" ${ro.kind !== "silent" ? "selected" : ""}>Có người nói trước ống kính (auto)</option><option value="silent" ${ro.kind === "silent" ? "selected" : ""}>Không ai nói: sản phẩm, đồ ăn, sự kiện (silent)</option></select></div>
          <div class="field"><label>Tên thư mục kết quả</label><select class="select" name="names"><option value="vi" ${ro.names !== "en" ? "selected" : ""}>Tiếng Việt</option><option value="en" ${ro.names === "en" ? "selected" : ""}>English</option></select></div>
        </div>
        <div class="field"><label>Source sau khi cắt (các video dựng từ đây)</label><input type="text" name="cut_source_dir" value="${esc(ro.cut_source_dir || "")}" placeholder="Tự cập nhật khi giai đoạn Xuất xong; chỉ điền khi kết quả nằm nơi khác" /></div>
        <label class="check"><input type="checkbox" name="skipped" ${ro.skipped ? "checked" : ""} /> Bỏ qua cắt thô: footage đã chọn sẵn, dùng thẳng thư mục source này</label>
        <div class="form-sep">Agent</div>
        <label class="check"><input type="checkbox" name="run_with_agent" ${ro.configured ? "" : "checked"} /> Giao agent cắt thô ngay sau khi lưu</label>
        <div class="hint">${bridge ? "Agent Antigravity sẽ chạy theo skill cattho và dừng ở cổng duyệt review." : "Chưa kết nối Antigravity: nhiệm vụ sẽ vào hàng đợi cho agent trong chat."}</div>
      </form></div>
      ${sheetFoot(status, "Lưu")}`;
  }
  async function submitRough() {
    const sh = state.sheet;
    const f = $("#rcForm");
    const slug = sh.campaign;
    const ro = roughOf(campBy(slug) || {}) || {};
    const skipped = !!f.skipped.checked;
    const source_dir = f.source_dir.value.trim();
    if (!source_dir) return setSheetStatus("Hãy nhập thư mục source.", "bad");
    sh.saving = true;
    $("#sheetSubmit").disabled = true;
    setSheetStatus("Đang lưu…");
    try {
      await post(`/api/campaigns/${encodeURIComponent(slug)}/rough`, { action: "config", source_dir, out_dir: f.out_dir.value.trim(), kind: f.kind.value, names: f.names.value, skipped });
      const cut = f.cut_source_dir.value.trim();
      if (cut !== (ro.cut_source_dir || "")) await post(`/api/campaigns/${encodeURIComponent(slug)}/rough`, { action: "source", path: cut });
      let task = null;
      if (f.run_with_agent.checked && !skipped) task = (await post("/api/tasks", { kind: "rough_cut", campaign: slug, mode: state.bridge.antigravity ? state.agentPrefs.mode : "queue", model: state.agentPrefs.model })).task;
      sh.saving = false;
      closeSheet();
      state.rough = null;
      await refreshAll(true);
      toast(task ? "Đã lưu và giao agent cắt thô." : "Đã lưu cấu hình cắt thô.");
    } catch (e) {
      sh.saving = false;
      if ($("#sheetSubmit")) $("#sheetSubmit").disabled = false;
      setSheetStatus(esc(e.message), "bad");
    }
  }
  async function roughPost(body, okMsg) {
    try {
      await post(`/api/campaigns/${encodeURIComponent(state.route.slug)}/rough`, body);
      state.rough = null;
      await refreshAll(true);
      if (okMsg) toast(okMsg);
    } catch (e) {
      toast(e.message, "bad");
    }
  }

  // ------------------------------------------------------------------ view: agent
  function taskTable(list, compact) {
    const bridge = !!state.bridge.antigravity;
    return `<div class="box table-box"><table class="table tasks-table">
      <colgroup><col style="width:110px" /><col /><col style="width:${compact ? 170 : 220}px" /><col style="width:150px" /><col style="width:${compact ? 150 : 210}px" /></colgroup>
      <thead><tr><th>Tạo lúc</th><th>Nhiệm vụ</th><th>Phạm vi</th><th>Trạng thái</th><th class="num"></th></tr></thead>
      <tbody>${list
        .map((t) => {
          const scope = t.job ? jobBy(t.job)?.title || t.job : t.campaign ? campBy(t.campaign)?.title || t.campaign : "—";
          const canDispatch = bridge && ["queued", "failed", "review", "cancelled"].includes(t.status);
          const canCancel = ["queued", "dispatched", "running"].includes(t.status);
          return `<tr class="row" data-action="task-view" data-id="${esc(t.id)}">
            <td class="s">${timeEl(t.created_at)}</td>
            <td><div class="t trunc">${esc(t.label)}</div><div class="s trunc">${esc(t.message || t.instruction || "")}</div></td>
            <td class="s trunc">${esc(scope)}</td>
            <td>${taskPill(t.status)}</td>
            <td class="num" style="white-space:nowrap">
              ${canDispatch ? `<button class="btn sm" data-action="task-dispatch" data-id="${esc(t.id)}" title="Gửi tới agent Antigravity">${ic("send", 12)} Giao</button>` : ""}
              <button class="btn ghost sm" data-action="task-copy" data-id="${esc(t.id)}" title="Sao chép nội dung giao việc để dán vào chat agent">${ic("copy", 12)}</button>
              ${canCancel ? `<button class="btn ghost sm" data-action="task-cancel" data-id="${esc(t.id)}">Hủy</button>` : ""}
            </td>
          </tr>`;
        })
        .join("")}</tbody></table></div>`;
  }

  function bridgeCard() {
    const b = state.bridge || {};
    return `<div class="bridge ${b.antigravity ? "ok" : ""}">
      <div class="bridge-diagram">
        <div class="bd-node">Workflow Hub<span>giao diện này</span></div>
        <div class="bd-edge ${b.antigravity ? "on" : ""}"></div>
        <div class="bd-node ${b.antigravity ? "on" : ""}">${ic("agent", 14)} Agent Antigravity<span>${b.antigravity ? "đã kết nối" : "chưa kết nối"}</span></div>
        <div class="bd-edge on"></div>
        <div class="bd-node">Bộ công cụ kit<span>flow_hub · remotion · ffmpeg</span></div>
      </div>
      <div class="bridge-text">
        ${
          b.antigravity
            ? `<b>Agent đã kết nối.</b> Mỗi nhiệm vụ bạn giao sẽ mở một cuộc trò chuyện agent mới trong Antigravity và tự chạy; trạng thái cập nhật trực tiếp ở đây.${b.last_error ? `<div class="s" style="color:var(--bad)">Lỗi gần nhất: ${esc(b.last_error)}</div>` : ""}`
            : `<b>Chưa kết nối agent Antigravity.</b> Nhiệm vụ vẫn được lưu vào hàng đợi. Cách xử lý:
               <ol>
                 <li>Nhắn agent trong chat: <span class="code-inline">làm nhiệm vụ trong Workflow Hub</span> — agent sẽ chạy <span class="code-inline">flow_hub.py task next</span> để nhận việc.</li>
                 <li>Hoặc để giao việc tự động: nhắn agent <span class="code-inline">kết nối Workflow Hub</span> (agent chạy <span class="code-inline">flow_hub.py bridge connect</span>).</li>
                 <li>Hoặc bấm nút sao chép ở từng nhiệm vụ và dán vào bất kỳ chat agent nào.</li>
               </ol>`
        }
      </div>
    </div>`;
  }

  function viewAgent() {
    const groups = {
      active: (t) => ["queued", "dispatched", "running"].includes(t.status),
      review: (t) => t.status === "review" || t.status === "failed",
      done: (t) => t.status === "done" || t.status === "cancelled",
      all: () => true,
    };
    const list = state.tasks.filter(groups[state.taskFilter] || groups.all);
    const n = (k) => state.tasks.filter(groups[k]).length;
    return `<div class="page">
      <header class="page-head">
        <div><h1>Agent</h1><p class="page-sub">Mọi việc giao từ giao diện đi qua hàng đợi này. Agent báo trạng thái về đây theo thời gian thực.</p></div>
        <div class="page-actions"><button class="btn primary" data-action="task-form">${ic("send", 14)} Giao việc mới</button></div>
      </header>
      ${bridgeCard()}
      <section class="section">
        <div class="section-head">
          <h2>Nhiệm vụ</h2>
          ${seg("task-filter", [["active", `Đang mở (${n("active")})`], ["review", `Cần xem lại (${n("review")})`], ["done", `Đã xong (${n("done")})`], ["all", "Tất cả"]], state.taskFilter)}
        </div>
        ${list.length ? taskTable(list, false) : empty("Không có nhiệm vụ", "Giao việc từ trang video, chiến dịch, hoặc nút “Giao việc mới”.")}
      </section>
    </div>`;
  }

  // ------------------------------------------------------------------ view: job
  function viewJob() {
    const d = state.detail;
    if (state.detailError && !d) {
      return `<div class="page">${empty("Không mở được video", state.detailError, `<div style="margin-top:14px"><button class="btn" data-action="go-home">${ic("arrowLeft", 14)} Về tổng quan</button></div>`)}</div>`;
    }
    if (!d) {
      return `<div class="page">
        <div class="skel" style="width:180px;height:12px;margin-bottom:12px"></div>
        <div class="skel" style="width:420px;height:22px;margin-bottom:10px"></div>
        <div class="skel" style="width:320px;height:12px;margin-bottom:28px"></div>
        <div class="skel" style="height:96px;margin-bottom:24px"></div>
        <div class="grid d-m">${'<div class="skel" style="aspect-ratio:9/14"></div>'.repeat(6)}</div>
      </div>`;
    }
    const tab = state.route.tab || "storyboard";
    const body = tab === "layers" ? tabLayers(d) : tab === "plan" ? tabPlan(d) : tab === "source" ? tabSource(d) : tab === "audio" ? tabAudio(d) : tab === "output" ? tabOutput(d) : tabStoryboard(d);
    return `<div class="page">${jobHeader(d)}${flowGraph(d)}${flowDetail(d)}${hintsBlock(d.hints, { job: d.slug })}${tabsBar(d, tab)}<section class="tab-body">${body}</section></div>`;
  }

  function jobHeader(d) {
    const meta = [];
    if (d.playbook) meta.push(`<span>Playbook <b>${esc(d.playbook)}</b></span>`);
    if (d.grade) meta.push(`<span>Màu <b>${esc(d.grade)}</b></span>`);
    if (d.duration > 0) meta.push(`<span><b>${num(d.duration)}</b> s</span>`);
    if (d.scene_count) meta.push(`<span><b>${d.scene_count}</b> cảnh</span>`);
    if (d.overlay_count) meta.push(`<span><b>${d.overlay_count}</b> lớp chữ</span>`);
    meta.push(`<span>Cập nhật ${timeEl(d.updated_at)}</span>`);
    const versions = d.versions && d.versions.length ? d.versions : [d.active_version || "v1"];
    const cc = state.capcut;
    const opt = (k, v, t, desc) =>
      `<label class="opt"><input type="radio" name="cc-${k}" value="${v}" data-action="cc-opt" data-k="${k}" ${cc[k] === v ? "checked" : ""} /><span><span class="opt-t">${t}</span>${desc ? `<span class="opt-d" style="display:block">${desc}</span>` : ""}</span></label>`;
    const camp = d.campaign ? campBy(d.campaign) : null;
    return `
      <div class="crumbs">
        <a data-action="go-home">Tổng quan</a><span>/</span>
        ${camp ? `<a data-action="open-campaign" data-slug="${esc(camp.slug)}">${esc(camp.title)}</a><span>/</span>` : ""}
        <span class="mono">${esc(d.slug)}</span>
        <select class="select xs" data-action="move-campaign" title="Chuyển video sang chiến dịch khác">
          <option value="">${camp ? "Bỏ khỏi chiến dịch" : "Chưa thuộc chiến dịch"}</option>
          ${state.campaigns.map((c) => `<option value="${esc(c.slug)}" ${c.slug === d.campaign ? "selected" : ""}>${esc(c.title)}</option>`).join("")}
        </select>
      </div>
      <div class="job-head">
        <div style="min-width:0">
          <div class="title-row"><h1>${esc(d.title || d.slug)}</h1>${statusPill(d.status)}</div>
          <div class="job-meta">${meta.join("")}</div>
        </div>
        <div class="job-actions">
          <select class="select" data-action="version" title="Phiên bản" ${versions.length < 2 ? "disabled" : ""}>
            ${versions.map((v) => `<option value="${esc(v)}" ${v === d.active_version ? "selected" : ""}>Phiên bản ${esc(String(v).toUpperCase())}</option>`).join("")}
          </select>
          <button class="btn icon-only ${state.activityOpen ? "on" : ""}" data-action="toggle-activity" title="Hoạt động (A)">${ic("activity", 15)}</button>
          <button class="btn" data-action="task-form" data-job="${esc(d.slug)}">${ic("send", 14)} Giao việc cho agent</button>
          ${
            d.can_open_capcut
              ? `<div class="split">
                  <button class="btn primary" data-action="capcut-export">${ic("scissors", 14)} Mở trong CapCut</button>
                  <button class="btn primary split-toggle" data-action="capcut-menu" title="Tùy chọn xuất">${ic("chevron", 14)}</button>
                  <div class="popover ${state.ccMenu ? "open" : ""}" id="ccPopover">
                    <div class="pop-label">Nguồn video</div>
                    ${opt("source", "proxy", "Proxy 9:16 đã chỉnh màu", "Nhẹ, đúng màu như bản dựng")}
                    ${opt("source", "raw", "File gốc", "Độ phân giải đầy đủ từ máy quay")}
                    <div class="pop-sep"></div>
                    <div class="pop-label">Chữ và đồ họa</div>
                    ${opt("graphics", "alpha", "Đồ họa gốc", "Giống video 100%. Sửa nội dung ở tab Lớp chữ")}
                    ${opt("graphics", "both", "Đồ họa gốc + chữ CapCut ẩn", "Có sẵn hộp chữ để thay thế khi cần")}
                    ${opt("graphics", "text", "Chữ CapCut", "Sửa trực tiếp trong CapCut, kiểu chữ đơn giản")}
                  </div>
                </div>`
              : ""
          }
        </div>
      </div>`;
  }

  // Flow graph: 8 stage nodes, edges, and the loop-backs an edit can take. Every node is clickable.
  function flowGraph(d) {
    const stages = d.stages || [];
    const meta = stagesMeta();
    const sel = state.flowStep || d.activity?.step || d.current_step;
    const n = stages.length || 8;
    const cx = (id) => ((stages.findIndex((s) => s.id === id) + 0.5) / n) * 1000;
    const loops = (state.meta.loops || [])
      .map((lp) => {
        const from = stages.find((s) => s.id === lp.from);
        const active = from && from.status === lp.when;
        const x1 = cx(lp.from);
        const x2 = cx(lp.to);
        if (x1 < 0 || x2 < 0) return { svg: "", label: "" };
        // only the loop the edit is actually taking gets a label; the others keep a tooltip, so labels never collide
        return {
          svg: `<path class="${active ? "active" : ""}" d="M ${x1} 2 C ${x1} 44, ${x2} 44, ${x2} 2" vector-effect="non-scaling-stroke"><title>${esc(lp.label)}</title></path>`,
          label: active ? `<span class="loop-label active" style="left:${((x1 + x2) / 2 / 10).toFixed(2)}%">${esc(lp.label)}</span>` : "",
        };
      });
    return `<div class="flow-wrap">
      <div class="flow">
        <div class="flow-row">
          ${stages
            .map((s, i) => {
              const isCur = s.id === d.current_step;
              const p = s.progress != null ? s.progress : null;
              const node = `<button class="fnode st-${esc(s.status)} ${isCur ? "cur" : ""} ${s.id === sel ? "sel" : ""}" data-action="flow-node" data-stage="${esc(s.id)}" title="${esc(meta[s.id]?.hint || s.label)}">
                <span class="fn-top"><span class="fn-idx">${i + 1}</span><span class="fn-state">${esc(STAGE_TXT[s.status] || s.status)}</span></span>
                <span class="fn-title">${esc(stageName(s))}</span>
                <span class="fn-sub">${esc(meta[s.id]?.tools || "")}</span>
                ${s.status === "running" ? `<span class="fn-bar ${p == null ? "indet" : ""}"><i style="width:${p == null ? 35 : p}%"></i></span>` : ""}
              </button>`;
              if (i === stages.length - 1) return node;
              const done = ["done", "approved"].includes(s.status);
              const next = stages[i + 1];
              const live = done && next && next.status === "running";
              return `${node}<span class="fedge ${done ? "on" : ""} ${live ? "live" : ""}"></span>`;
            })
            .join("")}
        </div>
        <div class="flow-loops">
          <svg viewBox="0 0 1000 46" preserveAspectRatio="none" aria-hidden="true">${loops.map((l) => l.svg).join("")}</svg>
          ${loops.map((l) => l.label).join("")}
        </div>
      </div>
    </div>`;
  }

  function stageArtifacts(d, id) {
    const det = d.details || {};
    const rows = [];
    const link = (tab, label) => `<button class="link-btn" data-action="tab" data-tab="${tab}">${label} ${ic("chevronRight", 11)}</button>`;
    if (id === "research") {
      rows.push(["Footage gốc", `${d.raw_count || 0} file`]);
      rows.push(["Clip đã đo", `${(det.research?.clips || []).length}`]);
      rows.push(["Tài liệu nghiên cứu", `${(det.research?.docs || []).length}`]);
      rows.push(["Bảng soi khung hình", `${(det.sheets || []).length}`]);
      return { rows, link: link("source", "Xem nguồn") };
    }
    if (id === "concept") {
      const c = det.concept || {};
      rows.push(["Playbook", d.playbook || "—"]);
      rows.push(["Màu", d.grade || "—"]);
      rows.push(["Cảm xúc", Array.isArray(c.feeling) ? c.feeling.join(", ") : c.feeling || "—"]);
      rows.push(["Điểm nhấn", c.signature?.kind || "—"]);
      return { rows, link: link("plan", "Xem ý tưởng") };
    }
    if (id === "footage") {
      rows.push(["Proxy 9:16", `${d.proxy_count || 0}`]);
      const corr = det.research?.corrections ? Object.keys(det.research.corrections).length : 0;
      rows.push(["Clip đã chỉnh", `${corr}`]);
      return { rows, link: link("source", "Xem footage") };
    }
    if (id === "audio") {
      const au = det.audio || {};
      rows.push(["Tệp âm thanh", `${(au.files || []).length}`]);
      rows.push(["Số từ", `${au.word_count || 0}`]);
      rows.push(["Tốc độ đọc", au.wpm ? `${au.wpm} từ/phút` : "—"]);
      rows.push(["Phụ đề SRT", au.srt ? "có" : "chưa có"]);
      return { rows, link: link("audio", "Nghe âm thanh") };
    }
    if (id === "plan") {
      const lines = (det.plan_markdown || "").split("\n").filter((l) => l.trim().startsWith("|")).length;
      rows.push(["edit-plan.md", det.plan_markdown ? `${lines} dòng bảng` : "chưa có"]);
      rows.push(["Kịch bản", det.audio?.script ? "có" : "chưa có"]);
      return { rows, link: link("plan", "Đọc kịch bản") };
    }
    if (id === "compile") {
      const ps = det.project_stats || {};
      rows.push(["Project", ps.file || "chưa có"]);
      rows.push(["Cảnh", `${d.scene_count || 0}`]);
      rows.push(["Lớp chữ", `${d.overlay_count || 0}`]);
      rows.push(["Hiệu ứng âm thanh", `${ps.sfx_count || 0}`]);
      return { rows, link: link("layers", "Xem lớp chữ") };
    }
    if (id === "storyboard") {
      rows.push(["Thẻ cảnh", `${(det.storyboard?.cards || []).length}`]);
      rows.push(["Duyệt", statusLabel(d.approval?.status) || "—"]);
      rows.push(["Ghi chú cảnh", `${Object.keys(d.approval?.scene_notes || {}).length}`]);
      return { rows, link: link("storyboard", "Mở Storyboard") };
    }
    const vids = (det.finals || []).filter((f) => f.kind === "video");
    rows.push(["Video đã xuất", `${vids.length}`]);
    rows.push(["Báo cáo kỹ thuật", det.mix_report ? "có" : "chưa có"]);
    return { rows, link: link("output", "Xem thành phẩm") };
  }

  function flowDetail(d) {
    const stages = d.stages || [];
    const id = state.flowStep || d.activity?.step || d.current_step;
    const s = stages.find((x) => x.id === id) || stages[0];
    if (!s) return "";
    const idx = stages.indexOf(s);
    const meta = stagesMeta()[s.id] || {};
    const evs = (d.details?.events || []).filter((e) => e.step === s.id).slice(0, 14);
    const act = d.activity && d.activity.step === s.id ? d.activity : null;
    const art = stageArtifacts(d, s.id);
    const hints = (d.hints || []).filter((h) => h.step === s.id);
    const canRedo = !["idle"].includes(s.status) || idx <= stages.findIndex((x) => x.id === d.current_step);
    return `<div class="fdetail">
      <div class="fd-head">
        <div>
          <div class="fd-title"><span class="fn-idx">${idx + 1}</span>${esc(s.label)} ${statusPill(s.status === "approved" ? "approved" : s.status)}</div>
          <div class="s">${esc(meta.hint || "")}${s.started_at ? ` · bắt đầu ${timeEl(s.started_at)}` : ""}${s.updated_at ? ` · cập nhật ${timeEl(s.updated_at)}` : ""}</div>
        </div>
        <div class="fd-actions">
          ${art.link}
          ${canRedo ? `<button class="btn sm" data-action="task-form" data-job="${esc(d.slug)}" data-kind="redo_step" data-step="${esc(s.id)}">${ic("refresh", 12)} Giao agent làm lại bước này</button>` : ""}
        </div>
      </div>
      ${
        act
          ? `<div class="fd-live ${d.status === "running" ? "on" : ""}">
              ${d.status === "running" ? `<span class="pulse-dot"></span>` : `<span class="dot tone-idle"></span>`}
              <div style="min-width:0;flex:1"><div><b>${d.status === "running" ? "Agent đang làm:" : "Việc gần nhất:"}</b> ${esc(act.message)}</div>
              ${act.progress != null ? `<div class="lc-bar" style="margin-top:6px"><i style="width:${act.progress}%"></i></div>` : ""}</div>
              <span class="s">${timeEl(act.time)}</span>
            </div>`
          : s.message
          ? `<div class="fd-live"><span class="dot tone-${tone(s.status)}"></span><div style="flex:1">${esc(s.message)}</div></div>`
          : ""
      }
      <div class="fd-grid">
        <div>
          <div class="fd-label">Nhật ký bước này</div>
          ${
            evs.length
              ? `<div class="fd-log">${evs
                  .map((e) => `<div class="ev tone-${e.level === "error" ? "bad" : e.level === "warn" ? "warn" : tone(e.status)}"><div class="ev-top"><span class="ev-step">${esc(e.kind === "log" ? "Chi tiết" : STAGE_TXT[e.status] || e.status)}</span>${timeEl(e.time)}</div><div class="ev-msg">${esc(e.message)}${e.progress != null ? ` <span class="muted">(${e.progress}%)</span>` : ""}</div></div>`)
                  .join("")}</div>`
              : `<div class="empty-sm">Agent chưa ghi nhật ký cho bước này.</div>`
          }
        </div>
        <div>
          <div class="fd-label">Kết quả của bước</div>
          <dl class="kv compact">${art.rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
          ${hints.length ? `<div class="fd-label" style="margin-top:12px">Cần chú ý ở bước này</div>${hints.map((h) => `<div class="s" style="margin-bottom:4px">• ${esc(h.title)}: ${esc(h.text)}</div>`).join("")}` : ""}
        </div>
      </div>
    </div>`;
  }

  function tabsBar(d, tab) {
    const det = d.details || {};
    const tabs = [
      ["storyboard", "Storyboard", (det.storyboard?.cards || []).length],
      ["layers", "Lớp chữ", (det.overlays_full || []).length],
      ["plan", "Kế hoạch", 0],
      ["source", "Nguồn", d.raw_count || (det.research?.clips || []).length],
      ["audio", "Âm thanh", (det.audio?.files || []).length],
      ["output", "Thành phẩm", (det.finals || []).filter((f) => f.kind === "video").length],
    ];
    return `<nav class="tabs">${tabs.map(([id, label, n], i) => `<button class="tab ${tab === id ? "on" : ""}" data-action="tab" data-tab="${id}" title="${label} (${i + 1})">${label}${n ? `<span class="count">${n}</span>` : ""}</button>`).join("")}</nav>`;
  }

  // ---------------------------------------------------------------- overlay copy helpers
  function summarizeOverlay(ov) {
    const p = ov?.props || {};
    const bits = [];
    for (const k of ["num", "kicker", "topArc", "lead", "prefix", "title", "main", "text", "emph", "label", "sub", "bottomText", "note"]) {
      const v = p[k];
      if (v !== undefined && v !== null && String(v).trim()) bits.push(Array.isArray(v) ? v.join(" / ") : String(v).trim());
    }
    for (const k of ["words", "items", "banners", "steps", "lines", "left", "right"]) {
      if (Array.isArray(p[k]) && p[k].length) bits.push(p[k].map((x) => (x && typeof x === "object" ? `${x.value || ""} ${x.label || ""}`.trim() : String(x))).join(" / "));
    }
    if (Array.isArray(p.cards) && p.cards.length) bits.push(p.cards.map((c) => c?.caption || "").filter(Boolean).join(" · "));
    if (p.beforeLabel || p.afterLabel) bits.push(`${p.beforeLabel || "TRƯỚC"} → ${p.afterLabel || "SAU"}`);
    return bits.join(" · ") || "Đồ họa không có chữ";
  }

  // ---------------------------------------------------------------- tab: storyboard
  function tabStoryboard(d) {
    const sb = d.details?.storyboard || {};
    const cards = sb.cards || [];
    const allOvs = d.details?.overlays_full || [];
    if (!cards.length && !sb.overview_img) {
      return empty("Chưa có Storyboard", "Khung hình từng cảnh sẽ hiện ở đây khi agent biên dịch dự án và chạy storyboard_overview.py.", `<div style="margin-top:12px"><button class="btn" data-action="task-form" data-job="${esc(d.slug)}" data-kind="build_video">${ic("send", 13)} Giao agent dựng video</button></div>`) + reviewBar(d);
    }
    const views = [["grid", "Từng cảnh"]];
    if (sb.overview_img) views.push(["sheet", "Bảng tổng"]);
    if (sb.overview_md) views.push(["doc", "Tài liệu"]);
    const v = views.some((x) => x[0] === state.sbView) ? state.sbView : "grid";
    state.lb.cards = cards.filter((c) => c.still_url).map((c) => ({ url: c.still_url, caption: `#${String(c.card_index).padStart(2, "0")} · Cảnh ${c.scene_code} · ${num(c.start)}–${num(c.end)} s${c.voice ? ` — “${c.voice}”` : ""}` }));
    let lbi = 0;
    let body = "";
    if (v === "sheet") body = `<div class="box" style="padding:12px;text-align:center"><img class="fade" src="${esc(sb.overview_img)}" alt="Bảng tổng Storyboard" style="border-radius:6px;cursor:zoom-in" data-action="lb-one" data-src="${esc(sb.overview_img)}" /></div>`;
    else if (v === "doc") body = `<div class="box"><pre class="pre" style="max-height:none">${esc(sb.overview_md)}</pre></div>`;
    else {
      const shown = state.onlyNotes ? cards.filter((c, i) => String(state.notes[String(c.card_index || i + 1).padStart(2, "0")] || "").trim()) : cards;
      body = shown.length
        ? `<div class="grid d-${state.density}">${cards
            .map((c, idx) => {
              const key = String(c.card_index || idx + 1).padStart(2, "0");
              const myLb = c.still_url ? lbi++ : -1;
              if (state.onlyNotes && !String(state.notes[key] || "").trim()) return "";
              return cardHtml(c, key, myLb, cards.length, allOvs, d.slug);
            })
            .join("")}</div>`
        : empty("Chưa có cảnh nào có ghi chú", "Bỏ chọn “Chỉ cảnh có ghi chú” để xem toàn bộ.");
    }
    return `
      <div class="toolbar">
        ${seg("sb-view", views, v)}
        <div class="toolbar-r">
          ${v === "grid" ? `<label class="check"><input type="checkbox" data-action="only-notes" ${state.onlyNotes ? "checked" : ""} /> Chỉ cảnh có ghi chú</label><span class="vsep"></span>${seg("density", [["s", "Nhỏ"], ["m", "Vừa"], ["l", "Lớn"]], state.density)}` : ""}
          ${sb.overview_html ? `<a class="btn ghost sm" href="${esc(sb.overview_html)}" target="_blank" rel="noopener">${ic("external", 13)} Mở HTML</a>` : ""}
          ${sb.overview_img ? `<a class="btn ghost sm" href="${esc(sb.overview_img)}" download>${ic("download", 13)} Tải ảnh tổng</a>` : ""}
        </div>
      </div>
      ${body}
      ${reviewBar(d)}`;
  }

  function cardHtml(c, key, lbIndex, total, allOvs, slug) {
    const note = state.notes[key] || "";
    const ovIdx = c.overlay_indices || [];
    let layers = "";
    if (ovIdx.length && allOvs.length) {
      layers = ovIdx
        .map((i) => allOvs.find((o) => o.ov_index === i))
        .filter(Boolean)
        .map((o) => `<li><span class="code">${esc(o.ov_code)}</span><span class="copy">${esc(summarizeOverlay(o))}<span class="comp">${esc(o.component)}</span></span><button class="link-btn" data-action="edit-ov" data-ov="${o.ov_index}" title="Sửa nội dung và kết xuất lại riêng lớp này">Sửa</button></li>`)
        .join("");
    } else if ((c.overlays || []).length) layers = c.overlays.map((o) => `<li><span class="code">—</span><span class="copy">${esc(o.text || "")}<span class="comp">${esc(o.preset || "")}</span></span></li>`).join("");
    else layers = `<li class="none">Không có lớp chữ</li>`;
    const tech = [c.clip && c.clip !== "–" ? `${c.clip} @${c.clip_in}s` : c.clip];
    if (c.speed) tech.push(c.speed);
    if (c.camera) tech.push(c.camera);
    if (c.scene_index > 1 && c.transition && c.transition !== "–") tech.push(`vào: ${c.transition}`);
    return `
      <article class="card ${String(note).trim() ? "has-note" : ""}" data-key="${esc(key)}">
        <div class="frame">
          ${c.still_url ? `<img class="fade" src="${esc(c.still_url)}" loading="lazy" alt="Cảnh ${esc(c.scene_code)}" data-action="lightbox" data-idx="${lbIndex}" />` : `<div class="frame-empty">Chưa có khung hình<br>${esc(c.clip || "")}</div>`}
          <span class="frame-tag">#${esc(key)}</span>
          <span class="frame-tag r">${tc(c.time ?? c.start)}</span>
          ${c.proxy_url ? `<button class="frame-btn" data-action="play-proxy" data-src="${esc(c.proxy_url)}" data-in="${Number(c.clip_in || 0)}">${ic("play", 12)} Xem clip</button>` : ""}
        </div>
        <div class="card-body">
          <div class="card-head">
            <span class="scene">Cảnh ${esc(c.scene_code)}<span class="muted" style="font-weight:400">/${String(c.scene_total || total).padStart(2, "0")}</span></span>
            ${c.type ? `<span class="chip">${esc(c.type)}</span>` : ""}
            <span class="time">${num(c.start)}–${num(c.end)} s</span>
          </div>
          <ul class="layers">${layers}</ul>
          ${c.voice ? `<p class="vo">“${esc(c.voice)}”</p>` : ""}
          <p class="tech">${esc(tech.filter(Boolean).join(" · "))}</p>
          ${c.shot ? `<p class="tech">${esc(c.shot)}</p>` : ""}
          <div class="note-row">
            <textarea class="note" rows="1" data-note="${esc(key)}" placeholder="Ghi chú cho cảnh ${esc(key)}">${esc(note)}</textarea>
            <button class="icon-btn" data-action="task-form" data-job="${esc(slug)}" data-kind="fix_scene" data-scene="${esc(key)}" data-instruction-from-note="${esc(key)}" title="Giao agent sửa riêng cảnh này">${ic("send", 13)}</button>
          </div>
        </div>
      </article>`;
  }

  function reviewBar(d) {
    const st = d.approval?.status || "none";
    const info =
      st === "approved" ? ["Đã duyệt", "Được phép render video", "ok"] : st === "changes_requested" ? ["Đã yêu cầu chỉnh sửa", "Agent cập nhật xong sẽ gửi lại để duyệt", "warn"] : ["Chờ duyệt Storyboard", "Bắt buộc trước khi render video", "warn"];
    return `
      <div class="review">
        <div class="review-state"><span class="dot tone-${info[2]}"></span><div><b>${info[0]}</b><div class="s">${info[1]}${d.approval?.updated_at ? ` · ${timeEl(d.approval.updated_at)}` : ""}</div></div></div>
        <input class="input review-note" id="generalNote" placeholder="Ghi chú chung cho agent (không bắt buộc)" value="${esc(state.generalNote)}" />
        <div class="review-actions">
          <span class="s" id="noteCount">${noteCountText()}</span>
          <button class="btn" data-action="decision" data-decision="waiting_approval">Lưu nháp</button>
          <button class="btn" data-action="decision" data-decision="changes_requested">Yêu cầu chỉnh sửa</button>
          ${st === "approved" ? `<button class="btn primary" data-action="task-form" data-job="${esc(d.slug)}" data-kind="render_final">${ic("send", 14)} Giao agent render</button>` : `<button class="btn primary" data-action="decision" data-decision="approved">${ic("check", 14)} Duyệt và cho phép render</button>`}
        </div>
      </div>`;
  }

  // ---------------------------------------------------------------- tab: text layers
  function tabLayers(d) {
    const ovs = d.details?.overlays_full || [];
    if (!ovs.length) return empty("Video chưa có lớp chữ", "Các lớp chữ và đồ họa trong project.json sẽ hiện ở đây.");
    const hot = !!d.details?.can_hot_render_alpha;
    return `
      <div class="section">
        <div class="section-head"><div><h2>Lớp chữ và đồ họa</h2><div class="hint">Sửa nội dung một lớp rồi lưu: hệ thống chỉ kết xuất lại đúng lớp đó (khoảng 5–8 giây) và ghi đè file mà bản nháp CapCut đang dùng.</div></div></div>
        ${hot ? "" : `<div class="notice">Thư mục render chưa cài Remotion (node_modules), nên chưa thể kết xuất lại lớp chữ. Nội dung vẫn xem được.</div>`}
        <div class="box table-box"><table class="table">
          <thead><tr><th style="width:64px">Mã</th><th style="width:130px">Thời gian</th><th style="width:150px">Kiểu</th><th>Nội dung</th><th style="width:70px"></th></tr></thead>
          <tbody>${ovs.map((o) => `<tr class="row" data-action="edit-ov" data-ov="${o.ov_index}"><td class="mono">${esc(o.ov_code)}</td><td class="mono muted">${num(o.start)}–${num(o.end)} s</td><td class="mono">${esc(o.component)}</td><td class="wrap">${esc(summarizeOverlay(o))}</td><td class="num"><span class="link-btn">Sửa</span></td></tr>`).join("")}</tbody>
        </table></div>
      </div>`;
  }

  // ---------------------------------------------------------------- tab: plan
  function tabPlan(d) {
    const det = d.details || {};
    const c = det.concept;
    const ps = det.project_stats || {};
    const parts = [];
    if (d.brief) parts.push(`<div class="section"><div class="section-head"><h2>Brief video</h2></div><div class="brief-box"><div class="brief-text">${esc(d.brief)}</div></div></div>`);
    if (c && typeof c === "object") {
      const fmt = (v) => (Array.isArray(v) ? v.join(", ") : v && typeof v === "object" ? Object.values(v).filter(Boolean).join(" → ") : v || "—");
      const ten = c.tension && typeof c.tension === "object" ? c.tension : null;
      const tFrom = ten ? ten.from || ten.problem || ten.before || "" : "";
      const tTo = ten ? ten.to || ten.release || ten.after || "" : "";
      const energy = Array.isArray(c.energy) ? c.energy : [];
      const pts = energy.map(([x, y]) => `${Math.round(x * 300 + 6)},${Math.round((1 - y) * 56 + 6)}`).join(" ");
      parts.push(`
        <div class="section"><div class="section-head"><h2>Ý tưởng</h2></div><div class="box"><dl class="kv">
          <dt>Cảm xúc chủ đạo</dt><dd>${esc(fmt(c.feeling))}</dd>
          ${ten ? `<dt>Vấn đề</dt><dd>${esc(tFrom || "—")}</dd><dt>Lời giải</dt><dd>${esc(tTo || "—")}</dd>` : `<dt>Xung đột</dt><dd>${esc(fmt(c.tension))}</dd>`}
          <dt>Điểm nhấn</dt><dd>${esc(c.signature?.kind || "—")}${c.signature?.at ? ` <span class="muted">· ${esc(c.signature.at)}</span>` : ""}${c.signature?.why ? `<div class="s">${esc(c.signature.why)}</div>` : ""}</dd>
          <dt>Motif lặp lại</dt><dd>${esc(c.motif?.kind || "—")}${c.motif?.rule || c.motif?.what ? `<div class="s">${esc(c.motif.rule || c.motif.what)}</div>` : ""}</dd>
          ${pts ? `<dt>Đường năng lượng</dt><dd><svg class="spark" width="312" height="68" viewBox="0 0 312 68"><polyline fill="none" stroke="currentColor" stroke-width="1.6" points="${pts}" /></svg></dd>` : ""}
        </dl></div></div>`);
    }
    if (ps.file) {
      parts.push(`
        <div class="section"><div class="section-head"><h2>Biên dịch</h2><span class="s mono">${esc(ps.file)}</span></div>
          <div class="box stats">
            <div class="stat"><div class="stat-v">${d.scene_count || 0}</div><div class="stat-l">Cảnh</div></div>
            <div class="stat"><div class="stat-v">${d.overlay_count || 0}</div><div class="stat-l">Lớp chữ</div></div>
            <div class="stat"><div class="stat-v">${ps.sfx_count || 0}</div><div class="stat-l">Hiệu ứng âm thanh</div></div>
            <div class="stat"><div class="stat-v">${ps.punch_count || 0}</div><div class="stat-l">Nhịp punch-in</div></div>
            <div class="stat"><div class="stat-v" style="font-size:14px;padding-top:4px">${esc(ps.caption_style || "none")}</div><div class="stat-l">Kiểu phụ đề</div></div>
          </div>
          ${ps.render_dir ? `<div class="hint" style="margin:10px 0 6px">Mở trình sửa timeline cho video này:</div><div class="code-line">python skill/short-video-editing/scripts/editor.py "${esc(ps.render_dir)}" --project ${esc(ps.file)}</div>` : ""}
        </div>`);
    }
    parts.push(`<div class="section"><div class="section-head"><h2>Kịch bản phân cảnh</h2><span class="s mono">edit-plan.md</span></div>${det.plan_markdown ? `<div class="box"><pre class="pre">${esc(det.plan_markdown)}</pre></div>` : empty("Chưa có edit-plan.md", "")}</div>`);
    return parts.join("");
  }

  // ---------------------------------------------------------------- tab: source
  function tabSource(d) {
    const r = d.details?.research || {};
    const sheets = d.details?.sheets || [];
    const clips = r.clips || [];
    const docs = r.docs || [];
    const parts = [];
    if (docs.length) {
      parts.push(`<div class="section"><div class="section-head"><h2>Tài liệu nghiên cứu</h2><span class="s">${docs.length} tệp</span></div>
        <div class="doc-list">${docs.map((doc) => `<button class="btn sm ${state.doc?.url === doc.url ? "on" : ""}" data-action="doc" data-url="${esc(doc.url)}" data-name="${esc(doc.name)}">${esc(doc.name)}</button>`).join("")}</div>
        ${state.doc ? `<div class="box"><pre class="pre">${esc(state.doc.text)}</pre></div>` : ""}</div>`);
    }
    if (sheets.length) {
      parts.push(`<div class="section"><div class="section-head"><h2>Bảng soi khung hình</h2><span class="s">${sheets.length} ảnh</span></div>
        <div class="media-grid">${sheets.map((s, i) => `<div class="media media-contact"><img class="fade" src="${esc(s.url)}" loading="lazy" alt="" data-action="lb-sheet" data-i="${i}" /><div class="media-foot"><span class="trunc">${esc(s.name)}</span></div></div>`).join("")}</div></div>`);
    }
    if (clips.length) {
      parts.push(`<div class="section"><div class="section-head"><h2>Thông số footage</h2><span class="s">${clips.length} clip${r.analysis_file ? ` · ${esc(r.analysis_file)}` : ""}</span></div>
        <div class="box table-box"><table class="table">
          <thead><tr><th>Clip</th><th>Kích thước</th><th class="num">FPS</th><th class="num">Thời lượng</th><th>Dải màu</th><th>Đo đạc</th><th>Đã xử lý</th></tr></thead>
          <tbody>${clips
            .map((c) => {
              const stem = String(c.name || "").replace(/\.[^.]+$/, "").toUpperCase();
              const corr = r.corrections?.[stem]?.applied || [];
              const light = typeof c.brightness === "object" ? c.brightness?.level : c.brightness;
              const shake = typeof c.shake === "object" ? c.shake?.level : c.shake;
              const meas = [light && `sáng: ${light}`, shake && `rung: ${shake}`].filter(Boolean).join(" · ");
              return `<tr><td class="mono">${esc(c.name)}</td><td>${c.width && c.height ? `${c.width}×${c.height}` : "—"}</td><td class="num">${c.fps ? Math.round(c.fps) : "—"}</td><td class="num">${c.duration ? `${num(c.duration, 1)} s` : "—"}</td><td>${c.hdr ? "HDR" : "SDR"}</td><td class="s">${esc(meas || "bình thường")}</td><td class="s">${esc(corr.join(", ") || "—")}</td></tr>`;
            })
            .join("")}</tbody></table></div></div>`);
    }
    if (!parts.length) return empty("Chưa có dữ liệu nguồn", `${d.raw_count || 0} file gốc · ${d.proxy_count || 0} proxy. Đặt footage vào thư mục raw của video.`);
    return parts.join("");
  }

  // ---------------------------------------------------------------- tab: audio
  function tabAudio(d) {
    const au = d.details?.audio || {};
    const files = au.files || [];
    return `
      <div class="section"><div class="box stats">
        <div class="stat"><div class="stat-v">${au.word_count || 0}</div><div class="stat-l">Số từ</div></div>
        <div class="stat"><div class="stat-v">${au.wpm || "—"}</div><div class="stat-l">Từ / phút</div></div>
        <div class="stat"><div class="stat-v">${d.duration > 0 ? num(d.duration, 1) : "—"}</div><div class="stat-l">Giây</div></div>
        <div class="stat"><div class="stat-v">${files.length}</div><div class="stat-l">Tệp âm thanh</div></div>
      </div></div>
      <div class="section"><div class="section-head"><h2>Tệp âm thanh</h2></div>
        ${files.length ? `<div class="audio-list">${files.map((f) => `<div class="box audio-item"><div class="t mono">${esc(f.name)}</div><audio controls preload="none" src="${esc(f.url)}"></audio></div>`).join("")}</div>` : empty("Chưa có tệp âm thanh", "Giọng đọc và nhạc trong render/public/audio sẽ hiện ở đây.")}
      </div>
      <div class="cols-2">
        <div class="section"><div class="section-head"><h2>Lời thoại</h2><span class="s mono">script.txt</span></div>${au.script ? `<div class="box"><pre class="pre">${esc(au.script)}</pre></div>` : empty("Chưa có script.txt", "")}</div>
        <div class="section"><div class="section-head"><h2>Phụ đề theo thời gian</h2><span class="s mono">captions.srt</span></div>${au.srt ? `<div class="box"><pre class="pre">${esc(au.srt)}</pre></div>` : empty("Chưa có captions.srt", "")}</div>
      </div>`;
  }

  // ---------------------------------------------------------------- tab: output
  function tabOutput(d) {
    const finals = d.details?.finals || [];
    const videos = finals.filter((f) => f.kind === "video");
    const images = finals.filter((f) => f.kind === "image");
    const mix = d.details?.mix_report || "";
    return `
      <div class="section"><div class="section-head"><h2>Video thành phẩm</h2><span class="s">${videos.length} tệp</span></div>
        ${
          videos.length || images.length
            ? `<div class="media-grid">
                ${videos.map((v) => `<div class="media"><video controls preload="metadata" src="${esc(v.url)}"></video><div class="media-foot"><span class="t trunc" title="${esc(v.name)}">${esc(v.name)}</span><span class="s" style="white-space:nowrap">${v.size_mb} MB · <a href="${esc(v.url)}" download>Tải</a></span></div></div>`).join("")}
                ${images.map((im) => `<div class="media"><img class="fade" src="${esc(im.url)}" alt="" loading="lazy" /><div class="media-foot"><span class="t trunc" title="${esc(im.name)}">${esc(im.name)}</span><span class="s">Ảnh bìa</span></div></div>`).join("")}
              </div>`
            : empty("Chưa xuất video", "Video chỉ được render sau khi Storyboard được duyệt.")
        }
      </div>
      ${mix ? `<div class="section"><div class="section-head"><h2>Báo cáo kỹ thuật</h2><span class="s mono">mix_report.txt</span></div><div class="box"><pre class="pre">${esc(mix)}</pre></div></div>` : ""}`;
  }

  // ---------------------------------------------------------------- activity column
  function renderActivity() {
    const el = $("#activity");
    const show = state.route.view === "job" && state.activityOpen && !!state.detail;
    el.classList.toggle("closed", !show);
    if (!show) {
      el.innerHTML = "";
      return;
    }
    const d = state.detail;
    const evs = d.details?.events || [];
    const tasks = (d.details?.tasks || []).slice(0, 8);
    const stageById = Object.fromEntries((d.stages || []).map((s) => [s.id, s]));
    el.innerHTML = `
      <div class="act-head"><span>Hoạt động</span><button class="icon-btn" data-action="toggle-activity" title="Ẩn (A)">${ic("x", 14)}</button></div>
      <div class="act-list">
        ${
          tasks.length
            ? `<div class="fd-label">Nhiệm vụ agent</div>${tasks
                .map((t) => `<button class="act-task" data-action="task-view" data-id="${esc(t.id)}"><div class="ev-top"><span class="ev-step trunc">${esc(t.label)}</span>${timeEl(t.updated_at)}</div><div style="margin-top:3px">${taskPill(t.status)}</div>${t.message ? `<div class="s" style="margin-top:2px">${esc(t.message)}</div>` : ""}</button>`)
                .join("")}<div class="fd-label" style="margin-top:14px">Nhật ký</div>`
            : ""
        }
        ${
          evs.length
            ? evs
                .map(
                  (e) => `<div class="ev tone-${e.level === "error" ? "bad" : e.level === "warn" ? "warn" : tone(e.status)} ${e.kind === "log" ? "is-log" : ""}">
                    <div class="ev-top"><span class="ev-step">${esc(stageName(stageById[e.step]) || e.step || "")}${e.version ? ` · ${esc(e.version)}` : ""}</span>${timeEl(e.time)}</div>
                    <div class="ev-msg">${esc(e.message || "")}${e.progress != null ? ` <span class="muted">(${e.progress}%)</span>` : ""}</div>
                    ${e.agent ? `<div class="ev-agent">${esc(e.agent)}</div>` : ""}
                  </div>`
                )
                .join("")
            : `<div class="empty-sm">Chưa có hoạt động nào được ghi lại cho video này.</div>`
        }
      </div>`;
  }

  // ---------------------------------------------------------------- CapCut export
  function openCapcutProtocol() {
    const a = document.createElement("a");
    a.href = "capcut://";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 400);
  }
  async function exportCapcut(launchOnly) {
    const d = state.detail;
    if (!d) return;
    closePopover();
    if (launchOnly) {
      closeDialog();
      openCapcutProtocol();
      toast("Đã gửi lệnh mở CapCut.");
      return;
    }
    const { source, graphics } = state.capcut;
    openDialog({
      title: "Đang xuất dự án sang CapCut",
      body: `<p>${graphics === "text" ? "Đang đóng gói các track video, giọng đọc, nhạc, hiệu ứng âm thanh và hộp chữ." : "Đang chuẩn bị lớp đồ họa gốc (video trong suốt) và timeline khớp từng khung hình. Lần đầu có thể mất 30–60 giây, các lần sau dùng bộ nhớ đệm."}</p><div class="progress"></div>`,
      dismissable: false,
    });
    try {
      const res = await post(`/api/jobs/${encodeURIComponent(d.slug)}/open-capcut`, { version: d.active_version, source, graphics, launch_only: false });
      if (!res.launched) openCapcutProtocol();
      openDialog({
        title: "Đã ghi dự án vào CapCut",
        body: `<dl class="kv"><dt>Tên dự án</dt><dd>${esc(res.draft_name || "")}<div class="s">Ô đầu tiên trên màn hình chính của CapCut</div></dd><dt>Các track</dt><dd>${(res.tracks || []).map((t) => `<span class="chip" style="margin:0 4px 4px 0">${esc(t)}</span>`).join("")}</dd>${res.srt_path ? `<dt>Phụ đề SRT</dt><dd class="mono" style="word-break:break-all">${esc(res.srt_path)}</dd>` : ""}</dl><p class="s">Nếu trình duyệt hỏi có mở CapCut không, hãy chọn Mở.</p>`,
        actions: [{ label: "Đóng" }, { label: `${ic("external", 13)} Mở CapCut`, kind: "primary", href: "capcut://" }],
      });
      refreshAll(true);
    } catch (err) {
      if (err.status === 409 && err.data?.capcut_running) {
        openDialog({
          title: "CapCut đang mở",
          body: `<p>${err.data.alpha_ready ? "Lớp đồ họa và timeline đã được chuẩn bị sẵn. " : ""}CapCut giữ danh sách dự án trong bộ nhớ khi đang chạy, nên cần đóng CapCut trước khi ghi dự án mới. Sau khi đóng, bấm “Ghi lại” — việc ghi chỉ mất vài giây.</p>`,
          actions: [{ label: "Đóng" }, { label: "Chỉ mở cửa sổ CapCut", fn: () => exportCapcut(true) }, { label: "Đã đóng CapCut — Ghi lại", kind: "primary", fn: () => exportCapcut(false) }],
        });
      } else {
        closeDialog();
        toast(err.message, "bad");
      }
    }
  }
  function closePopover() {
    if (!state.ccMenu) return;
    state.ccMenu = false;
    $("#ccPopover")?.classList.remove("open");
  }

  // ---------------------------------------------------------------- side sheet (overlay editor, task form, task view, campaign/video forms)
  function openSheet(sheet) {
    state.sheet = sheet;
    renderSheet();
    $("#sheetLayer").classList.add("open");
    setTimeout(() => $("#sheet [data-autofocus]")?.focus(), 230);
  }
  function closeSheet() {
    if (state.sheet?.saving) return;
    state.sheet = null;
    $("#sheetLayer").classList.remove("open");
  }
  function renderSheet(status) {
    const sh = state.sheet;
    if (!sh) return;
    const html = sh.type === "overlay" ? sheetOverlay(status) : sh.type === "task" ? sheetTaskForm(status) : sh.type === "taskview" ? sheetTaskView() : sh.type === "campaign" ? sheetCampaign(status) : sh.type === "video" ? sheetVideo(status) : sh.type === "rough" ? sheetRough(status) : "";
    if (html) $("#sheet").innerHTML = html;
  }
  function setSheetStatus(html, kind) {
    const el = $("#sheetStatus");
    if (!el) return;
    el.className = `status-line ${kind || ""}`;
    el.innerHTML = html;
  }
  const sheetHead = (title, sub) => `<div class="sheet-head"><div style="min-width:0"><h3>${title}</h3>${sub ? `<div class="s">${sub}</div>` : ""}</div><button class="icon-btn" data-action="close-sheet" title="Đóng (Esc)">${ic("x", 15)}</button></div>`;
  const sheetFoot = (status, submitLabel, disabled) =>
    `<div class="sheet-foot"><span class="status-line ${status?.kind || ""}" id="sheetStatus">${status?.html || ""}</span><button class="btn" data-action="close-sheet">Hủy</button>${submitLabel ? `<button class="btn primary" data-action="sheet-submit" id="sheetSubmit" ${disabled ? "disabled" : ""}>${submitLabel}</button>` : ""}</div>`;

  // ----- agent task form
  function openTaskForm(opts) {
    const o = opts || {};
    const job = o.job || "";
    const campaign = o.campaign || (job ? jobBy(job)?.campaign || "" : "");
    let kind = o.kind || "";
    if (!kind) kind = job ? "custom" : campaign ? "plan_campaign" : "custom";
    let instruction = o.instruction || "";
    if (o.noteKey && state.notes[o.noteKey]) instruction = state.notes[o.noteKey];
    openSheet({ type: "task", job, campaign, kind, step: o.step || "", scene: o.scene || "", instruction, model: state.agentPrefs.model, mode: state.agentPrefs.mode });
  }
  function sheetTaskForm(status) {
    const sh = state.sheet;
    const kinds = state.meta.task_kinds || {};
    const job = sh.job ? jobBy(sh.job) || (state.detail?.slug === sh.job ? state.detail : null) : null;
    const camp = sh.campaign ? campBy(sh.campaign) : null;
    const scopeOk = (k) => (k.scope === "job" ? !!sh.job : k.scope === "campaign" ? !!sh.campaign && !sh.job : true);
    const list = Object.entries(kinds).filter(([, k]) => scopeOk(k));
    if (!list.some(([id]) => id === sh.kind)) sh.kind = list[0]?.[0] || "custom";
    const bridge = !!state.bridge.antigravity;
    const stages = state.stages || [];
    const cards = state.detail?.slug === sh.job ? state.detail.details?.storyboard?.cards || [] : [];
    const needsScope = !sh.job && !sh.campaign;
    const scopeSel = needsScope
      ? `<div class="row-2">
          <div class="field"><label>Video</label><select class="select" data-tf="job"><option value="">— không chọn —</option>${state.jobs.map((j) => `<option value="${esc(j.slug)}">${esc(j.title || j.slug)}</option>`).join("")}</select></div>
          <div class="field"><label>hoặc chiến dịch</label><select class="select" data-tf="campaign"><option value="">— không chọn —</option>${state.campaigns.map((c) => `<option value="${esc(c.slug)}">${esc(c.title)}</option>`).join("")}</select></div>
        </div>`
      : "";
    return `${sheetHead("Giao việc cho AI agent", job ? `Video: ${esc(job.title || job.slug)}${camp ? ` · ${esc(camp.title)}` : ""}` : camp ? `Chiến dịch: ${esc(camp.title)}` : "Chọn video hoặc chiến dịch")}
      <div class="sheet-body"><div class="form">
        ${scopeSel}
        <div class="form-sep">Việc cần làm</div>
        <div class="kind-list">${list
          .map(([id, k]) => `<label class="kind-opt ${id === sh.kind ? "on" : ""}"><input type="radio" name="tkind" value="${esc(id)}" data-tf="kind" ${id === sh.kind ? "checked" : ""} /><span><span class="opt-t">${esc(k.label)}</span><span class="opt-d">${esc(k.desc)}</span></span></label>`)
          .join("")}</div>
        ${sh.kind === "redo_step" ? `<div class="field"><label>Bước cần làm lại</label><select class="select" data-tf="step">${stages.map((s) => `<option value="${esc(s.id)}" ${s.id === sh.step ? "selected" : ""}>${esc(s.label)}</option>`).join("")}</select></div>` : ""}
        ${
          sh.kind === "fix_scene"
            ? `<div class="field"><label>Cảnh cần sửa</label>${
                cards.length
                  ? `<select class="select" data-tf="scene">${cards.map((c, i) => {
                      const key = String(c.card_index || i + 1).padStart(2, "0");
                      return `<option value="${esc(key)}" ${key === sh.scene ? "selected" : ""}>#${key} · Cảnh ${esc(c.scene_code)} · ${num(c.start)}–${num(c.end)} s</option>`;
                    }).join("")}</select>`
                  : `<input type="text" data-tf="scene" value="${esc(sh.scene)}" placeholder="VD: 04" />`
              }</div>`
            : ""
        }
        <div class="field"><label>Yêu cầu cụ thể ${sh.kind === "custom" ? "" : "<em>· không bắt buộc</em>"}</label><textarea class="textarea" rows="5" data-tf="instruction" data-autofocus placeholder="${sh.kind === "custom" ? "Viết bằng lời: muốn agent làm gì cho video / chiến dịch này" : "VD: giữ nhịp nhanh, đổi hook mở đầu sang câu hỏi, chữ to hơn..."}">${esc(sh.instruction)}</textarea></div>
        <div class="form-sep">Agent thực hiện</div>
        <div class="row-2">
          <div class="field"><label>Cách giao</label><select class="select" data-tf="mode">
            <option value="antigravity" ${sh.mode === "antigravity" ? "selected" : ""} ${bridge ? "" : "disabled"}>Gửi thẳng tới agent Antigravity${bridge ? "" : " (chưa kết nối)"}</option>
            <option value="queue" ${sh.mode === "queue" || !bridge ? "selected" : ""}>Đưa vào hàng đợi cho agent trong chat</option>
          </select></div>
          <div class="field"><label>Mô hình</label><select class="select" data-tf="model">${MODELS.map(([v, l]) => `<option value="${v}" ${v === sh.model ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        </div>
        <div class="hint">${bridge ? "Agent mới sẽ được mở trong Antigravity với đầy đủ bối cảnh và tự báo tiến độ về đây." : "Chưa kết nối Antigravity: nhiệm vụ vào hàng đợi. Nhắn agent trong chat “làm nhiệm vụ trong Workflow Hub” để agent nhận việc, hoặc sao chép nội dung giao việc sau khi tạo."}</div>
      </div></div>
      ${sheetFoot(status, `${ic("send", 14)} Giao việc`)}`;
  }
  async function submitTaskForm() {
    const sh = state.sheet;
    const job = sh.job || $('[data-tf="job"]')?.value || "";
    const campaign = sh.campaign || $('[data-tf="campaign"]')?.value || "";
    const body = { kind: sh.kind, job, campaign: job ? "" : campaign, step: sh.step, scene: sh.scene, instruction: sh.instruction, model: sh.model, mode: state.bridge.antigravity ? sh.mode : "queue", version: state.detail?.slug === job ? state.detail.active_version : "" };
    if (sh.kind === "redo_step" && !body.step) body.step = $('[data-tf="step"]')?.value || "";
    if (sh.kind === "fix_scene" && !body.scene) body.scene = $('[data-tf="scene"]')?.value || "";
    state.agentPrefs = { model: sh.model, mode: sh.mode };
    store.set("svk.agentPrefs", state.agentPrefs);
    sh.saving = true;
    $("#sheetSubmit").disabled = true;
    setSheetStatus("Đang giao việc…");
    try {
      const res = await post("/api/tasks", body);
      sh.saving = false;
      const t = res.task;
      toast(t.dispatch_error ? `Đã đưa vào hàng đợi: ${t.label}` : t.status === "dispatched" ? `Đã giao cho agent: ${t.label}` : `Đã tạo nhiệm vụ: ${t.label}`);
      await refreshAll(false);
      openSheet({ type: "taskview", id: t.id, justCreated: true });
    } catch (e) {
      sh.saving = false;
      if ($("#sheetSubmit")) $("#sheetSubmit").disabled = false;
      setSheetStatus(esc(e.message), "bad");
    }
  }

  // ----- task view
  async function loadTaskPrompt(id) {
    try {
      const t = await api(`/api/tasks/${encodeURIComponent(id)}`);
      if (state.sheet?.type === "taskview" && state.sheet.id === id) {
        state.sheet.prompt = t.prompt;
        renderSheet();
      }
      return t.prompt;
    } catch (e) {
      toast(e.message, "bad");
      return "";
    }
  }
  function sheetTaskView() {
    const sh = state.sheet;
    const t = state.tasks.find((x) => x.id === sh.id);
    if (!t) return `${sheetHead("Nhiệm vụ", "")}<div class="sheet-body"><div class="empty-sm">Đang tải…</div></div>`;
    if (sh.prompt == null && !sh.loading) {
      sh.loading = true;
      loadTaskPrompt(t.id);
    }
    const bridge = !!state.bridge.antigravity;
    const scope = t.job ? jobBy(t.job) : null;
    const camp = t.campaign ? campBy(t.campaign) : null;
    const canDispatch = bridge && ["queued", "failed", "review", "cancelled"].includes(t.status);
    const canCancel = ["queued", "dispatched", "running"].includes(t.status);
    return `${sheetHead(esc(t.label), `Mã ${esc(t.id)} · tạo ${timeEl(t.created_at)}`)}
      <div class="sheet-body">
        ${sh.justCreated && t.status === "queued" ? `<div class="notice">Nhiệm vụ đang chờ trong hàng đợi. Nhắn agent trong chat: <span class="code-inline">làm nhiệm vụ trong Workflow Hub</span>, hoặc sao chép nội dung bên dưới và dán vào chat agent.</div>` : ""}
        <dl class="kv box" style="margin-bottom:16px">
          <dt>Trạng thái</dt><dd>${taskPill(t.status)}${t.message ? `<div class="s">${esc(t.message)}</div>` : ""}</dd>
          ${scope ? `<dt>Video</dt><dd><a class="link-btn" data-action="open-job" data-slug="${esc(scope.slug)}">${esc(scope.title || scope.slug)}</a></dd>` : ""}
          ${camp ? `<dt>Chiến dịch</dt><dd><a class="link-btn" data-action="open-campaign" data-slug="${esc(camp.slug)}">${esc(camp.title)}</a></dd>` : ""}
          ${t.step ? `<dt>Bước</dt><dd>${esc(t.step)}</dd>` : ""}
          ${t.scene ? `<dt>Cảnh</dt><dd>#${esc(t.scene)}</dd>` : ""}
          <dt>Cách giao</dt><dd>${t.mode === "antigravity" ? "Agent Antigravity" : "Hàng đợi cho agent trong chat"} · ${esc(t.model)}</dd>
          ${t.conversation_id ? `<dt>Cuộc trò chuyện</dt><dd class="mono">${esc(t.conversation_id)}<div class="s">Mở trong danh sách cuộc trò chuyện của Antigravity (tiêu đề bắt đầu bằng “SVK ·”).</div></dd>` : ""}
          ${t.instruction ? `<dt>Yêu cầu</dt><dd>${esc(t.instruction)}</dd>` : ""}
        </dl>
        <div class="fd-label">Diễn biến</div>
        <div class="fd-log" style="margin-bottom:16px">${(t.events || [])
          .slice()
          .reverse()
          .map((e) => {
            const tt = (TASK_STATUS[e.status] || [e.status, "idle"])[1];
            return `<div class="ev tone-${tt}"><div class="ev-top"><span class="ev-step">${esc((TASK_STATUS[e.status] || [e.status])[0])}</span>${timeEl(e.time)}</div><div class="ev-msg">${esc(e.message || "")}</div></div>`;
          })
          .join("")}</div>
        <div class="section-head" style="margin-bottom:8px"><div class="fd-label" style="margin:0">Nội dung giao cho agent</div><button class="btn ghost sm" data-action="task-copy" data-id="${esc(t.id)}">${ic("copy", 12)} Sao chép</button></div>
        <div class="box"><pre class="pre" style="max-height:340px">${sh.prompt == null ? "Đang tải…" : esc(sh.prompt)}</pre></div>
      </div>
      <div class="sheet-foot">
        <span class="status-line"></span>
        ${canCancel ? `<button class="btn" data-action="task-cancel" data-id="${esc(t.id)}">Hủy nhiệm vụ</button>` : ""}
        ${canDispatch ? `<button class="btn primary" data-action="task-dispatch" data-id="${esc(t.id)}">${ic("send", 14)} ${t.status === "queued" ? "Giao cho agent Antigravity" : "Giao lại"}</button>` : `<button class="btn" data-action="close-sheet">Đóng</button>`}
      </div>`;
  }
  async function taskAction(id, action) {
    try {
      const res = await post(`/api/tasks/${encodeURIComponent(id)}`, { action });
      toast(action === "dispatch" ? "Đã giao cho agent Antigravity." : "Đã hủy nhiệm vụ.");
      await refreshAll(false);
      if (state.sheet?.type === "taskview") renderSheet();
      return res;
    } catch (e) {
      toast(e.message, "bad");
    }
  }
  async function copyTask(id) {
    const prompt = state.sheet?.type === "taskview" && state.sheet.id === id && state.sheet.prompt ? state.sheet.prompt : await loadTaskPrompt(id);
    if (!prompt) return;
    try {
      await navigator.clipboard.writeText(prompt);
      toast("Đã sao chép. Dán vào chat agent để giao việc.");
    } catch {
      toast("Trình duyệt không cho sao chép tự động — mở nhiệm vụ và chọn nội dung để sao chép.", "bad");
    }
  }

  // ----- campaign form
  const PLATFORMS = ["TikTok", "Reels", "Shorts", "Facebook"];
  function sheetCampaign(status) {
    const sh = state.sheet;
    const c = sh.slug ? campBy(sh.slug) || {} : {};
    const plats = c.platforms || ["TikTok"];
    const bridge = !!state.bridge.antigravity;
    return `${sheetHead(sh.slug ? "Sửa chiến dịch" : "Chiến dịch mới", "Một chiến dịch gom nhiều video cùng sản phẩm, cùng brief")}
      <div class="sheet-body"><form class="form" id="cfForm" autocomplete="off">
        <div class="field"><label>Tên chiến dịch</label><input type="text" name="title" value="${esc(c.title || "")}" data-autofocus placeholder="VD: Ra mắt sản phẩm A tháng 12" /></div>
        <div class="row-2">
          <div class="field"><label>Sản phẩm</label><input type="text" name="product" value="${esc(c.product || "")}" placeholder="VD: Combo sản phẩm A" /></div>
          <div class="field"><label>Mục tiêu</label><input type="text" name="goal" value="${esc(c.goal || "")}" placeholder="VD: Bán hàng TikTok Shop" /></div>
        </div>
        <div class="field"><label>Nền tảng</label><div class="chip-check">${PLATFORMS.map((p) => `<label><input type="checkbox" name="platforms" value="${p}" ${plats.includes(p) ? "checked" : ""} /> ${p}</label>`).join("")}</div></div>
        <div class="field"><label>Brief chiến dịch</label><textarea class="textarea" name="brief" rows="7" placeholder="Khách hàng, thông điệp chính, điểm bán, giọng điệu, những gì cần tránh...">${esc(c.brief || "")}</textarea></div>
        ${
          sh.slug
            ? ""
            : `<div class="form-sep">Agent</div>
               <label class="check"><input type="checkbox" name="plan_with_agent" checked /> Giao agent lên kế hoạch danh sách video ngay sau khi tạo</label>
               <div class="hint">${bridge ? "Agent Antigravity sẽ đề xuất các video và tạo sẵn từng video kèm brief." : "Chưa kết nối Antigravity: nhiệm vụ sẽ vào hàng đợi cho agent trong chat."}</div>`
        }
      </form></div>
      ${sheetFoot(status, sh.slug ? "Lưu" : `${ic("plus", 14)} Tạo chiến dịch`)}`;
  }
  async function submitCampaign() {
    const sh = state.sheet;
    const f = $("#cfForm");
    const body = {
      title: f.title.value.trim(),
      product: f.product.value.trim(),
      goal: f.goal.value.trim(),
      brief: f.brief.value.trim(),
      platforms: $$('input[name="platforms"]:checked', f).map((x) => x.value),
    };
    if (!body.title) return setSheetStatus("Hãy đặt tên chiến dịch.", "bad");
    if (!sh.slug) {
      body.plan_with_agent = !!f.plan_with_agent?.checked;
      body.mode = state.bridge.antigravity ? state.agentPrefs.mode : "queue";
      body.model = state.agentPrefs.model;
    }
    sh.saving = true;
    $("#sheetSubmit").disabled = true;
    setSheetStatus("Đang lưu…");
    try {
      const res = await post(sh.slug ? `/api/campaigns/${encodeURIComponent(sh.slug)}` : "/api/campaigns", body);
      sh.saving = false;
      closeSheet();
      await refreshAll(false);
      toast(sh.slug ? "Đã lưu chiến dịch." : res.task ? "Đã tạo chiến dịch và giao agent lên kế hoạch." : "Đã tạo chiến dịch.");
      navigate({ view: "campaign", slug: res.campaign.slug });
    } catch (e) {
      sh.saving = false;
      if ($("#sheetSubmit")) $("#sheetSubmit").disabled = false;
      setSheetStatus(esc(e.message), "bad");
    }
  }

  // ----- video form
  function sheetVideo(status) {
    const sh = state.sheet;
    const bridge = !!state.bridge.antigravity;
    return `${sheetHead("Video mới", "Tạo thư mục video với brief; đặt footage vào thư mục raw rồi giao agent dựng")}
      <div class="sheet-body"><form class="form" id="vfForm" autocomplete="off">
        <div class="field"><label>Chiến dịch</label><select class="select" name="campaign"><option value="">— Video lẻ (không thuộc chiến dịch) —</option>${state.campaigns.map((c) => `<option value="${esc(c.slug)}" ${c.slug === sh.campaign ? "selected" : ""}>${esc(c.title)}</option>`).join("")}</select></div>
        <div class="field"><label>Tên video</label><input type="text" name="title" data-autofocus placeholder="VD: Hướng dẫn tẩy vết thâm kim trong 5 phút" /></div>
        <div class="field"><label>Dạng video (playbook)</label><select class="select" name="playbook"><option value="">— Chưa chọn: agent đề xuất theo footage —</option>${(state.meta.playbooks || []).map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join("")}</select></div>
        <div class="row-2">
          <div class="field"><label>Nền tảng</label><select class="select" name="platform">${["TikTok", "Reels", "Shorts", "Facebook"].map((p) => `<option>${p}</option>`).join("")}</select></div>
          <div class="field"><label>Thời lượng mong muốn</label><input type="text" name="duration" placeholder="VD: 30–45 giây" /></div>
        </div>
        <div class="field"><label>Brief video</label><textarea class="textarea" name="brief" rows="6" placeholder="Góc tiếp cận, hook, thông điệp, cảnh bắt buộc, lời kêu gọi..."></textarea></div>
        <div class="form-sep">Agent</div>
        <label class="check"><input type="checkbox" name="build_with_agent" /> Giao agent dựng video ngay (cần có footage trong thư mục raw)</label>
        <div class="hint">${bridge ? "Agent Antigravity sẽ dựng tới bước duyệt Storyboard rồi dừng chờ bạn." : "Chưa kết nối Antigravity: nhiệm vụ sẽ vào hàng đợi cho agent trong chat."}</div>
      </form></div>
      ${sheetFoot(status, `${ic("plus", 14)} Tạo video`)}`;
  }
  async function submitVideo() {
    const sh = state.sheet;
    const f = $("#vfForm");
    const campaign = f.campaign.value;
    const body = { title: f.title.value.trim(), playbook: f.playbook.value, platform: f.platform.value, duration: f.duration.value.trim(), brief: f.brief.value.trim(), build_with_agent: !!f.build_with_agent.checked, mode: state.bridge.antigravity ? state.agentPrefs.mode : "queue", model: state.agentPrefs.model };
    if (!body.title) return setSheetStatus("Hãy đặt tên video.", "bad");
    sh.saving = true;
    $("#sheetSubmit").disabled = true;
    setSheetStatus("Đang tạo…");
    try {
      let res;
      if (campaign) res = await post(`/api/campaigns/${encodeURIComponent(campaign)}/videos`, body);
      else {
        res = await post("/api/videos", body);
        if (body.build_with_agent) res.task = (await post("/api/tasks", { kind: "build_video", job: res.video.slug, mode: body.mode, model: body.model })).task;
      }
      sh.saving = false;
      closeSheet();
      await refreshAll(false);
      toast(res.task ? "Đã tạo video và giao agent dựng." : "Đã tạo video.");
      openJob(res.video.slug);
    } catch (e) {
      sh.saving = false;
      if ($("#sheetSubmit")) $("#sheetSubmit").disabled = false;
      setSheetStatus(esc(e.message), "bad");
    }
  }

  // ----- overlay editor
  const PROP_LABELS = {
    kicker: "Dòng phụ phía trên", topArc: "Chữ vòng cung phía trên", lead: "Cụm dẫn", prefix: "Cụm cố định", num: "Số lớn", main: "Chữ chính", title: "Tiêu đề", text: "Nội dung",
    emph: "Cụm nhấn mạnh", label: "Nhãn", value: "Giá trị", unit: "Đơn vị", price: "Giá", sub: "Dòng phụ phía dưới", bottomText: "Chữ chân", note: "Ghi chú / chú thích",
    beforeLabel: "Nhãn TRƯỚC", afterLabel: "Nhãn SAU", words: "Các cụm thay phiên", items: "Danh sách mục", banners: "Các dải chữ", steps: "Các bước", lines: "Các dòng", left: "Cột trái", right: "Cột phải",
  };
  const ARRAY_KEYS = ["words", "items", "banners", "steps", "lines", "left", "right"];
  const DEFAULT_KEYS = {
    stickyNote: ["lead", "emph", "note"], tripleStack: ["kicker", "main", "sub"], laurelCrest: ["topArc", "main", "bottomText"], cashRain: ["kicker", "main", "sub"], dropCap: ["num", "lead", "emph"],
    contrastPair: ["lead", "emph"], prefixSwap: ["prefix", "words"], kickerBar: ["kicker", "main", "banners"], propText: ["kicker", "main", "sub"], dualSplit: ["left", "right"], checklist: ["title", "items"],
    compare: ["beforeLabel", "afterLabel", "note"], cart: ["text"], title: ["kicker", "text", "sub"], callout: ["text", "sub"], phrase: ["text"], pill: ["text"], burst: ["text"], tag: ["text"],
  };
  const PRESETS = ["stickyNote", "tripleStack", "dropCap", "contrastPair", "prefixSwap", "kickerBar", "propText", "cashRain", "laurelCrest", "dualSplit", "checklist", "thumbs", "compare", "cart", "title", "callout", "phrase", "pill", "burst", "tag"];
  const COLORS = [["", "Theo kiểu đồ họa"], ["yellow", "Vàng"], ["red", "Đỏ"], ["green", "Xanh lá"], ["sky", "Xanh dương"], ["orange", "Cam"], ["white", "Trắng"]];
  const FXS = [["", "Theo kiểu đồ họa"], ["pop", "Pop"], ["slam", "Slam"], ["zoomslam", "Zoom slam"], ["softwipe", "Quét mềm"], ["glowburst", "Bùng sáng"], ["blurpop", "Mờ sang nét"], ["scribble", "Gạch tay"], ["archdrop", "Rơi vòm"], ["rise", "Trồi lên"]];
  const ZONES = [["top", "Trên"], ["upper", "Trên giữa"], ["center", "Giữa"], ["lower", "Dưới"]];
  function editorCard(d, ovIndex, ov) {
    const cards = d.details?.storyboard?.cards || [];
    return cards.find((c) => (c.overlay_indices || []).includes(ovIndex) && c.still_url) || cards.find((c) => Math.min(c.end, ov.end) - Math.max(c.start, ov.start) > 0.08 && c.still_url) || null;
  }
  function sheetOverlay(status) {
    const d = state.detail;
    const sh = state.sheet;
    if (!d) return "";
    const all = d.details?.overlays_full || [];
    const ov = all.find((o) => o.ov_index === sh.ovIndex);
    if (!ov) return "";
    const hot = !!d.details?.can_hot_render_alpha;
    const card = editorCard(d, sh.ovIndex, ov);
    const sib = card?.overlay_indices?.length > 1 ? card.overlay_indices : [];
    const p = ov.props || {};
    const keys = [];
    for (const k of Object.keys(p)) {
      if (!PROP_LABELS[k] || keys.includes(k)) continue;
      if (Array.isArray(p[k]) && p[k].some((x) => x && typeof x === "object")) continue;
      keys.push(k);
    }
    for (const k of DEFAULT_KEYS[ov.component] || []) if (!keys.includes(k)) keys.push(k);
    const textFields = keys
      .map((k, i) => {
        const v = p[k];
        const isArr = Array.isArray(v) || ARRAY_KEYS.includes(k);
        const val = Array.isArray(v) ? v.join(" / ") : v == null ? "" : String(v);
        return `<div class="field"><label>${esc(PROP_LABELS[k])}${isArr ? ` <em>· phân tách bằng /</em>` : ""}</label><input type="text" data-propkey="${esc(k)}" data-isarr="${isArr ? 1 : 0}" value="${esc(val)}" ${i === 0 ? "data-autofocus" : ""} /></div>`;
      })
      .join("");
    const thumbFields = Array.isArray(p.cards) && p.cards.length ? `<div class="row-3">${p.cards.map((c, i) => `<div class="field"><label>Nhãn ảnh ${i + 1}</label><input type="text" data-thumb="${i}" value="${esc(c?.caption || "")}" /></div>`).join("")}</div>` : "";
    const presets = PRESETS.includes(ov.component) ? PRESETS : [ov.component, ...PRESETS];
    const options = (list, cur) => list.map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("");
    return `${sheetHead(`${esc(ov.ov_code)} <span class="muted" style="font-weight:400">· ${esc(ov.component)}</span>`, "Chỉ kết xuất lại lớp này rồi ghi đè file CapCut đang dùng")}
      <div class="sheet-body">
        ${sib.length ? `<div class="siblings">${sib.map((i) => { const o = all.find((x) => x.ov_index === i); return o ? `<button class="btn sm ${i === sh.ovIndex ? "on" : ""}" data-action="edit-ov" data-ov="${i}">${esc(o.ov_code)} · ${esc(o.component)}</button>` : ""; }).join("")}</div>` : ""}
        <div class="ed">
          <div class="ed-preview">${card?.still_url ? `<img id="edPreview" src="${esc(card.still_url)}" alt="" />` : `<div class="ph"></div>`}<div class="s">Khung hình tại ${tc(card?.time ?? ov.start)}</div></div>
          <form class="form" id="edForm" autocomplete="off">
            <div class="row-3">
              <div class="field"><label>Kiểu đồ họa</label><select class="select" id="edComp">${presets.map((x) => `<option ${x === ov.component ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>
              <div class="field"><label>Bắt đầu (giây)</label><input type="number" step="0.05" min="0" id="edStart" value="${num(ov.start)}" /></div>
              <div class="field"><label>Kết thúc (giây)</label><input type="number" step="0.05" min="0" id="edEnd" value="${num(ov.end)}" /></div>
            </div>
            <div class="form-sep">Nội dung</div>
            ${textFields || `<div class="s">Kiểu đồ họa này không có trường chữ chuẩn.</div>`}
            ${thumbFields}
            <div class="form-sep">Hiển thị</div>
            <div class="row-3">
              <div class="field"><label>Màu nhấn</label><select class="select" id="edColor">${options(COLORS, String(p.color || ""))}</select></div>
              <div class="field"><label>Chuyển động vào</label><select class="select" id="edFx">${options(FXS, String(p.fx || p.in || ""))}</select></div>
              <div class="field"><label>Vùng hiển thị</label><select class="select" id="edZone">${options(ZONES, ov.zone || "top")}</select></div>
            </div>
          </form>
        </div>
      </div>
      ${sheetFoot(status || { html: hot ? `<kbd>Ctrl</kbd> + <kbd>Enter</kbd> để lưu` : "Chưa cài Remotion trong thư mục render nên không thể kết xuất lại." }, "Lưu và kết xuất", !hot)}`;
  }
  async function saveOverlay() {
    const d = state.detail;
    const sh = state.sheet;
    if (!d || !sh || sh.saving) return;
    const ov = (d.details?.overlays_full || []).find((o) => o.ov_index === sh.ovIndex);
    if (!ov || !d.details?.can_hot_render_alpha) return;
    const props = JSON.parse(JSON.stringify(ov.props || {}));
    $$("#sheet [data-propkey]").forEach((inp) => {
      const k = inp.dataset.propkey;
      const v = inp.value;
      if (inp.dataset.isarr === "1") {
        const arr = v.split("/").map((s) => s.trim()).filter(Boolean);
        if (arr.length) props[k] = arr;
        else delete props[k];
      } else if (!v.trim()) delete props[k];
      else if (k === "num" && /^\d+$/.test(v.trim())) props[k] = Number(v.trim());
      else props[k] = v;
    });
    $$("#sheet [data-thumb]").forEach((inp) => {
      const i = Number(inp.dataset.thumb);
      if (Array.isArray(props.cards) && props.cards[i]) props.cards[i].caption = inp.value.trim();
    });
    const color = $("#edColor").value;
    if (color) props.color = color;
    const fx = $("#edFx").value;
    if (fx) {
      if ("in" in props && !("fx" in props)) props.in = fx;
      else props.fx = fx;
    }
    const start = Number($("#edStart").value);
    const end = Number($("#edEnd").value);
    if (!(end > start)) return setSheetStatus("Thời điểm kết thúc phải sau thời điểm bắt đầu.", "bad");
    const payload = { component: $("#edComp").value, start, end, zone: $("#edZone").value, tone: ov.tone || "neutral", props };
    sh.saving = true;
    $("#sheetSubmit").disabled = true;
    const t0 = Date.now();
    const tick = () => setSheetStatus(`Đang kết xuất… ${((Date.now() - t0) / 1000).toFixed(1)} s`);
    tick();
    const timer = setInterval(tick, 100);
    try {
      const res = await post(`/api/jobs/${encodeURIComponent(d.slug)}/overlay`, { version: d.active_version, ov_index: sh.ovIndex, overlay: payload });
      clearInterval(timer);
      sh.saving = false;
      await refreshDetail(true);
      renderSheet({ kind: "ok", html: `Đã cập nhật ${esc(res.mov_name)} trong ${res.elapsed_s} s.${res.capcut_open ? " Trong CapCut, kéo đầu phát qua cảnh này để thấy thay đổi." : ""}` });
      const img = $("#edPreview");
      if (img) img.src = img.src.replace(/([?&])hot=\d+/, "") + (img.src.includes("?") ? "&" : "?") + `hot=${Date.now()}`;
      toast(`Đã cập nhật ${res.ov_code} trong ${res.elapsed_s} s`);
    } catch (e) {
      clearInterval(timer);
      sh.saving = false;
      if ($("#sheetSubmit")) $("#sheetSubmit").disabled = false;
      setSheetStatus(esc(e.message), "bad");
    }
  }

  // ---------------------------------------------------------------- dialog
  function openDialog({ title, body, actions = [], dismissable = true }) {
    state.dialog = { actions, dismissable };
    $("#dialog").innerHTML = `<div class="dialog-head">${esc(title)}</div><div class="dialog-body">${body}</div>${actions.length ? `<div class="dialog-foot">${actions.map((a, i) => (a.href ? `<a class="btn ${a.kind || ""}" href="${esc(a.href)}" data-dlg="${i}">${a.label}</a>` : `<button class="btn ${a.kind || ""}" data-dlg="${i}">${a.label}</button>`)).join("")}</div>` : ""}`;
    $("#dialogLayer").classList.add("open");
    setTimeout(() => $("#dialog .btn.primary")?.focus(), 40);
  }
  function closeDialog() {
    state.dialog = null;
    $("#dialogLayer").classList.remove("open");
  }
  function showShortcuts() {
    const rows = [
      ["Tìm dự án, chiến dịch", "<kbd>/</kbd>"],
      ["Chọn mục trước / sau", "<kbd>K</kbd> <kbd>J</kbd>"],
      ["Mở mục đang chọn", "<kbd>Enter</kbd>"],
      ["Về tổng quan / hàng đợi agent", "<kbd>O</kbd> / <kbd>G</kbd>"],
      ["Video mới / chiến dịch mới", "<kbd>N</kbd> / <kbd>C</kbd>"],
      ["Giao việc cho agent", "<kbd>T</kbd>"],
      ["Chuyển tab trong video", "<kbd>1</kbd> – <kbd>6</kbd>"],
      ["Bật / tắt cột hoạt động", "<kbd>A</kbd>"],
      ["Lưu trong bảng bên phải", "<kbd>Ctrl</kbd> <kbd>Enter</kbd>"],
      ["Đóng cửa sổ / thoát ô nhập", "<kbd>Esc</kbd>"],
    ];
    openDialog({ title: "Phím tắt", body: `<div class="shortcuts">${rows.map(([a, b]) => `<span>${a}</span><span>${b}</span>`).join("")}</div>`, actions: [{ label: "Đóng", kind: "primary" }] });
  }

  // ---------------------------------------------------------------- lightbox
  function openLightbox(items, idx) {
    if (!items || !items.length) return;
    state.lb.items = items;
    state.lb.idx = Math.max(0, Math.min(idx, items.length - 1));
    paintLightbox();
    $("#lightbox").classList.add("open");
  }
  function paintLightbox() {
    const it = state.lb.items[state.lb.idx];
    if (!it) return;
    $("#lbImg").src = it.url;
    $("#lbCap").textContent = it.caption || "";
    $("#lbCount").textContent = `${state.lb.idx + 1} / ${state.lb.items.length}`;
    const multi = state.lb.items.length > 1;
    $(".lb-prev").style.display = multi ? "" : "none";
    $(".lb-next").style.display = multi ? "" : "none";
  }
  const lbOpen = () => $("#lightbox").classList.contains("open");
  function lbStep(n) {
    const len = state.lb.items.length;
    if (len < 2) return;
    state.lb.idx = (state.lb.idx + n + len) % len;
    paintLightbox();
  }
  function closeLightbox() {
    $("#lightbox").classList.remove("open");
    setTimeout(() => {
      if (!lbOpen()) $("#lbImg").removeAttribute("src");
    }, 200);
  }

  // ---------------------------------------------------------------- toasts
  function toast(msg, kind) {
    const box = $("#toasts");
    const el = document.createElement("div");
    el.className = `toast ${kind || ""}`;
    el.textContent = msg;
    box.appendChild(el);
    while (box.children.length > 3) box.firstChild.remove();
    setTimeout(() => {
      el.classList.add("out");
      setTimeout(() => el.remove(), 220);
    }, kind === "bad" ? 5200 : 3200);
  }

  // ---------------------------------------------------------------- inline proxy playback
  const frameBackup = new WeakMap();
  function playProxy(btn) {
    const frame = btn.closest(".frame");
    if (!frame) return;
    frameBackup.set(frame, frame.innerHTML);
    const tin = Number(btn.dataset.in || 0);
    frame.innerHTML = `<video src="${esc(btn.dataset.src)}" autoplay muted playsinline controls></video><button class="frame-btn show" data-action="stop-proxy" style="top:8px;bottom:auto">${ic("image", 12)} Khung tĩnh</button>`;
    const v = $("video", frame);
    v.addEventListener("loadedmetadata", () => { if (tin > 0 && tin < v.duration) v.currentTime = tin; }, { once: true });
  }
  function stopProxy(btn) {
    const frame = btn.closest(".frame");
    const html = frame && frameBackup.get(frame);
    if (html != null) {
      frame.innerHTML = html;
      $$("img.fade", frame).forEach((i) => i.classList.add("is-loaded"));
    }
    if (state.pendingRender) setTimeout(() => !isBusy() && render(false), 50);
  }

  // ---------------------------------------------------------------- navigation helpers
  function moveSelection(delta) {
    if (state.route.view === "home") {
      const rows = $$("#main tr.row");
      if (!rows.length) return;
      state.selIndex = Math.max(0, Math.min(rows.length - 1, state.selIndex + delta));
      rows.forEach((r, i) => r.classList.toggle("is-sel", i === state.selIndex));
      rows[state.selIndex].scrollIntoView({ block: "nearest" });
      return;
    }
    const items = $$("#sideScroll .job-item");
    if (!items.length) return;
    const cur = items.findIndex((x) => x.classList.contains("on"));
    const next = items[Math.max(0, Math.min(items.length - 1, (cur < 0 ? -1 : cur) + delta))];
    if (next && next.dataset.slug !== state.route.slug) openJob(next.dataset.slug, state.route.tab);
  }
  function setTheme(t) {
    document.documentElement.dataset.theme = t;
    store.set("svk.theme", t);
    $("#themeBtn").innerHTML = ic(t === "light" ? "moon" : "sun", 15);
  }

  // ---------------------------------------------------------------- events
  document.addEventListener("click", (e) => {
    const dl = e.target.closest("[data-dlg]");
    if (dl && state.dialog) {
      const a = state.dialog.actions[Number(dl.dataset.dlg)];
      if (!a?.href) e.preventDefault();
      closeDialog();
      if (a?.fn) a.fn();
      return;
    }
    if (state.ccMenu && !e.target.closest(".split")) closePopover();
    const t = e.target.closest("[data-action]");
    if (!t) return;
    const a = t.dataset.action;
    const ds = t.dataset;
    switch (a) {
      case "go-home":
        navigate({ view: "home" });
        break;
      case "go-agent":
        navigate({ view: "agent" });
        break;
      case "open-job":
        if (state.sheet && state.sheet.type !== "overlay") closeSheet();
        if (state.route.view === "job" && state.route.slug === ds.slug) break;
        openJob(ds.slug);
        break;
      case "open-campaign":
        if (state.sheet) closeSheet();
        navigate({ view: "campaign", slug: ds.slug });
        break;
      case "toggle-camp":
        state.collapsed[ds.slug] = !state.collapsed[ds.slug];
        store.set("svk.collapsed", state.collapsed);
        renderSidebar();
        break;
      case "tab":
        navigate(Object.assign({}, state.route, { tab: ds.tab }));
        break;
      case "flow-node":
        state.flowStep = ds.stage;
        render(false);
        break;
      case "rough-node":
        state.roughStep = ds.phase;
        render(false);
        break;
      case "rough-config":
        openSheet({ type: "rough", campaign: state.route.slug });
        break;
      case "rough-skip":
        roughPost({ action: "skip", skipped: ds.skipped === "1" }, ds.skipped === "1" ? "Đã bỏ qua cắt thô: video dùng thẳng thư mục source." : "Đã bật lại cắt thô.");
        break;
      case "rough-decide": {
        const note = ($("#roughNote")?.value ?? state.roughNote ?? "").trim();
        if (ds.decision === "changes_requested" && !note) {
          toast("Hãy ghi chú điều cần sửa trước khi yêu cầu sửa lại.", "bad");
          break;
        }
        state.roughNote = "";
        roughPost({ action: "decide", decision: ds.decision, note }, ds.decision === "approved" ? "Đã duyệt review: agent được phép export." : "Đã gửi yêu cầu sửa lại.");
        break;
      }
      case "macro-go":
        if (ds.go) document.getElementById(ds.go)?.scrollIntoView({ behavior: "smooth", block: "start" });
        break;
      case "copy-text":
        e.stopPropagation();
        navigator.clipboard.writeText(ds.text || "").then(() => toast("Đã sao chép."), () => toast("Trình duyệt không cho sao chép tự động.", "bad"));
        break;
      case "rc-group":
        state.rcGroup = ds.v || "";
        render(false);
        break;
      case "lb-frame": {
        const [g, ...rest] = (ds.clip || "").split("/");
        const clip = (state.roughClips?.groups || []).find((x) => x.name === g)?.clips.find((x) => x.name === rest.join("/"));
        if (clip) openLightbox(clip.frames.map((f) => ({ url: f.url, caption: `${clip.name} · ${tcode(f.t)}` })), Number(ds.i) || 0);
        break;
      }
      case "lb-rough": {
        const sheets = state.rough?.detail?.sheets || [];
        openLightbox(sheets.map((x) => ({ url: x.url, caption: x.name })), Math.max(0, sheets.findIndex((x) => x.name === ds.name)));
        break;
      }
      case "filter":
        state.filter = ds.v;
        store.set("svk.filter", state.filter);
        state.selIndex = 0;
        render(false);
        break;
      case "task-filter":
        state.taskFilter = ds.v;
        store.set("svk.taskFilter", state.taskFilter);
        render(false);
        break;
      case "refresh":
        refreshAll(true).then(() => toast("Đã làm mới."));
        break;
      case "sb-view":
        state.sbView = ds.v;
        store.set("svk.sbView", state.sbView);
        render(false);
        break;
      case "density":
        state.density = ds.v;
        store.set("svk.density", state.density);
        render(false);
        break;
      case "decision":
        submitDecision(ds.decision);
        break;
      case "capcut-export":
        exportCapcut(false);
        break;
      case "capcut-menu":
        state.ccMenu = !state.ccMenu;
        $("#ccPopover")?.classList.toggle("open", state.ccMenu);
        break;
      case "toggle-activity":
        state.activityOpen = !state.activityOpen;
        store.set("svk.activity", state.activityOpen);
        $$('[data-action="toggle-activity"].btn').forEach((b) => b.classList.toggle("on", state.activityOpen));
        renderActivity();
        break;
      case "lightbox":
        openLightbox(state.lb.cards || [], Number(ds.idx) || 0);
        break;
      case "lb-one":
        openLightbox([{ url: ds.src, caption: state.detail?.title || "" }], 0);
        break;
      case "lb-sheet": {
        const sheets = state.detail?.details?.sheets || [];
        openLightbox(sheets.map((s) => ({ url: s.url, caption: s.name })), Number(ds.i) || 0);
        break;
      }
      case "lb-prev":
        lbStep(-1);
        break;
      case "lb-next":
        lbStep(1);
        break;
      case "lb-close":
        closeLightbox();
        break;
      case "play-proxy":
        e.stopPropagation();
        playProxy(t);
        break;
      case "stop-proxy":
        stopProxy(t);
        break;
      case "edit-ov":
        openSheet({ type: "overlay", ovIndex: Number(ds.ov) });
        break;
      case "task-form":
        e.stopPropagation();
        openTaskForm({ job: ds.job || "", campaign: ds.campaign || "", kind: ds.kind || "", step: ds.step || "", scene: ds.scene || "", instruction: ds.instruction || "", noteKey: ds.instructionFromNote || "" });
        break;
      case "task-view":
        openSheet({ type: "taskview", id: ds.id });
        break;
      case "task-dispatch":
        e.stopPropagation();
        taskAction(ds.id, "dispatch");
        break;
      case "task-cancel":
        e.stopPropagation();
        taskAction(ds.id, "cancel");
        break;
      case "task-copy":
        e.stopPropagation();
        copyTask(ds.id);
        break;
      case "clear-flag":
        post(`/api/jobs/${encodeURIComponent(ds.job)}/flags`, { id: ds.id }).then(() => refreshAll(true)).catch((err) => toast(err.message, "bad"));
        break;
      case "campaign-form":
        openSheet({ type: "campaign", slug: ds.slug || "" });
        break;
      case "video-form":
        openSheet({ type: "video", campaign: ds.campaign || (state.route.view === "campaign" ? state.route.slug : "") });
        break;
      case "sheet-submit": {
        const ty = state.sheet?.type;
        if (ty === "overlay") saveOverlay();
        else if (ty === "task") submitTaskForm();
        else if (ty === "campaign") submitCampaign();
        else if (ty === "video") submitVideo();
        else if (ty === "rough") submitRough();
        break;
      }
      case "close-sheet":
        closeSheet();
        break;
      case "dialog-backdrop":
        if (state.dialog?.dismissable) closeDialog();
        break;
      case "doc": {
        const url = ds.url;
        if (state.doc?.url === url) {
          state.doc = null;
          render(false);
          break;
        }
        fetch(url, { cache: "no-store" }).then((r) => r.text()).then((text) => { state.doc = { url, name: ds.name, text }; render(false); }).catch((err) => toast(err.message, "bad"));
        break;
      }
      case "shortcuts":
        showShortcuts();
        break;
      case "theme":
        setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
        break;
      default:
        break;
    }
  });

  document.addEventListener("change", (e) => {
    const t = e.target;
    const a = t.dataset?.action;
    const tf = t.dataset?.tf;
    if (tf && state.sheet?.type === "task") {
      if (tf === "kind") {
        state.sheet.kind = t.value;
        renderSheet();
      } else if (tf === "job" || tf === "campaign") {
        state.sheet[tf] = t.value;
        if (tf === "job" && t.value) state.sheet.campaign = "";
        renderSheet();
      } else state.sheet[tf] = t.value;
      return;
    }
    if (a === "version") navigate(Object.assign({}, state.route, { ver: t.value }));
    else if (a === "move-campaign") {
      const job = state.detail?.slug;
      if (!job) return;
      post(`/api/jobs/${encodeURIComponent(job)}/campaign`, { campaign: t.value })
        .then(() => { toast(t.value ? `Đã chuyển vào chiến dịch ${campBy(t.value)?.title || t.value}.` : "Đã bỏ khỏi chiến dịch."); t.blur(); return refreshAll(true); })
        .catch((err) => toast(err.message, "bad"));
    } else if (a === "cc-opt") {
      state.capcut[t.dataset.k] = t.value;
      store.set("svk.capcut", state.capcut);
    } else if (a === "only-notes") {
      state.onlyNotes = t.checked;
      t.blur();
      render(false);
    }
  });

  document.addEventListener("input", (e) => {
    const t = e.target;
    if (t.id === "search") {
      state.search = t.value;
      state.selIndex = 0;
      renderSidebar();
      if (state.route.view === "home") render(false);
    } else if (t.dataset && t.dataset.note !== undefined) {
      state.notes[t.dataset.note] = t.value;
      t.closest(".card")?.classList.toggle("has-note", !!t.value.trim());
      autoGrow(t);
      saveDraft();
    } else if (t.id === "generalNote") {
      state.generalNote = t.value;
      saveDraft();
    } else if (t.dataset?.tf === "instruction" && state.sheet?.type === "task") {
      state.sheet.instruction = t.value;
    } else if (t.dataset?.tf === "scene" && state.sheet?.type === "task") {
      state.sheet.scene = t.value;
    }
  });

  const loadedImages = new Set();
  document.addEventListener("load", (e) => {
    if (e.target.tagName === "IMG") {
      e.target.classList.add("is-loaded");
      const src = e.target.getAttribute("src");
      if (src) loadedImages.add(src);
    }
  }, true);
  document.addEventListener("error", (e) => { if (e.target.tagName === "IMG") e.target.classList.add("is-loaded"); }, true);

  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
    if (e.key === "Escape") {
      if (lbOpen()) closeLightbox();
      else if (state.dialog) { if (state.dialog.dismissable) closeDialog(); }
      else if (state.sheet) closeSheet();
      else if (state.ccMenu) closePopover();
      else if (typing) e.target.blur();
      return;
    }
    if (lbOpen()) {
      if (e.key === "ArrowLeft") lbStep(-1);
      if (e.key === "ArrowRight") lbStep(1);
      return;
    }
    if (state.sheet && (e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      $('[data-action="sheet-submit"]')?.click();
      return;
    }
    if (e.target.id === "search" && e.key === "Enter") {
      const first = $("#sideScroll .job-item, #sideScroll .camp-name");
      if (first) {
        first.click();
        e.target.blur();
      }
      return;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey || state.dialog || state.sheet) return;
    const k = e.key.toLowerCase();
    const r = state.route;
    if (e.key === "/") { e.preventDefault(); $("#search").focus(); $("#search").select(); }
    else if (e.key === "?") showShortcuts();
    else if (k === "j") moveSelection(1);
    else if (k === "k") moveSelection(-1);
    else if (e.key === "Enter" && r.view === "home") { const row = $$("#main tr.row")[state.selIndex]; if (row) openJob(row.dataset.slug); }
    else if (k === "o") navigate({ view: "home" });
    else if (k === "g") navigate({ view: "agent" });
    else if (k === "n") openSheet({ type: "video", campaign: r.view === "campaign" ? r.slug : r.view === "job" ? state.detail?.campaign || "" : "" });
    else if (k === "c") openSheet({ type: "campaign", slug: "" });
    else if (k === "t") openTaskForm({ job: r.view === "job" ? r.slug : "", campaign: r.view === "campaign" ? r.slug : "" });
    else if (k === "a" && r.view === "job") $('[data-action="toggle-activity"]')?.click();
    else if (/^[1-6]$/.test(e.key) && r.view === "job") navigate(Object.assign({}, r, { tab: TAB_IDS[Number(e.key) - 1] }));
  });

  window.addEventListener("hashchange", onRoute);
  setInterval(() => { $$("time[data-time]").forEach((el) => { const v = el.getAttribute("data-time"); if (v) el.textContent = rel(v); }); }, 30000);

  // ---------------------------------------------------------------- live updates (SSE)
  let refreshTimer = 0;
  const queueRefresh = () => {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => refreshAll(false), 250);
  };
  function connect() {
    let es;
    try {
      es = new EventSource("/api/events");
    } catch {
      setConn(false);
      return;
    }
    es.onopen = () => setConn(true);
    es.onerror = () => setConn(false);
    es.addEventListener("hello", () => setConn(true));
    es.addEventListener("agent_push", (ev) => {
      try {
        const data = JSON.parse(ev.data || "{}");
        const msg = data.state?.message;
        // step logs stream silently into the flow; status changes, tasks and flags pop a toast
        if (msg && data.kind !== "log" && !state.sheet?.saving && !state.dialog) toast(`${data.job ? `${jobBy(data.job)?.title || data.job}: ` : ""}${msg}`);
      } catch {}
      queueRefresh();
    });
    ["approval_changed", "jobs_changed", "task_changed"].forEach((n) => es.addEventListener(n, queueRefresh));
  }

  // ---------------------------------------------------------------- boot
  setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");
  (async () => {
    try {
      state.meta = await api("/api/meta");
      state.stages = state.meta.stages || [];
      state.bridge = state.meta.bridge || {};
    } catch {}
    try {
      await refreshSnapshot();
    } catch (e) {
      toast(`Không tải được dữ liệu: ${e.message}`, "bad");
    }
    if (!location.hash) history.replaceState(null, "", "#/");
    await onRoute();
    connect();
  })();
})();
