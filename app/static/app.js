"use strict";
// 鉴聘前端：职位 / 简历库 / 人才库 / 学习库 / 报表中心 / 设置
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const whyText = t => String(t || "").replace(/硬性条件?不满足/g, "必须满足的没达到").replace(/硬性条件?(待核实|未提及)/g, "必须满足的待确认").replace(/硬性条件/g, "必须满足");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const VERDICTS = ["符合", "部分符合", "不符合", "未提及"];
const TYPES = {must: "必须满足", core: "技能要求", bonus: "优先考虑"};
const LEVEL = {3: "关键", 2: "重要", 1: "一般"};
const FIT_L = ["同岗", "相近", "转行"], ACH_L = ["可核验", "有结果", "有动作", "无"];
const LV_PILL = {同岗: "符合", 相近: "部分符合", 转行: "不符合", 可核验: "符合", 有结果: "符合", 有动作: "部分符合", 无: "未提及"};
const KINDS = {fact: "AI 看错了简历内容", scale: "事实没错，尺度偏了", pref: "只是我个人偏好（不教给 AI）"};
const FAMILIES = {tech: ["技术研发", 35, 20, 45], func: ["财务 / 人事 / 法务等职能", 45, 15, 40], sales: ["销售 / 市场 / 运营", 35, 35, 30],
  admin: ["行政 / 出纳 / 文员", 50, 5, 45], general: ["通用", 40, 20, 40]};
const BLOCK_N = {exp: "经验对口", ach: "成果", skill: "技能"};
// 新版五块（依据见 research/打分规则调研/D_汇总方案.md），按岗位级别给默认占比
const BLOCK5 = {exp: "经验对口", skill: "技能", ach: "成果", ind: "行业场景", edu: "教育"};
const LEVELS = {campus: "校招 / 应届", junior: "初级（社招）", mid: "中级", mgr: "管理"};
const LEVEL_B = {campus: {exp: 35, skill: 30, ach: 10, ind: 5, edu: 20}, junior: {exp: 45, skill: 30, ach: 15, ind: 10, edu: 0}, mid: {exp: 40, skill: 30, ach: 20, ind: 10, edu: 0}, mgr: {exp: 35, skill: 15, ach: 35, ind: 15, edu: 0}};
const TASK_L = ["独立负责", "做过", "协助", "无"];
const TASK_PILL = {独立负责: "符合", 做过: "符合", 协助: "部分符合", 无: "未提及"};
const STAGES = {screen: "初筛", hm: "用人部门筛选", interview: "面试库", rejected: "未入选"};
const HM = {pass: "通过", hold: "待定", reject: "不合适"};
const EDU = ["不限", "大专", "本科", "硕士", "博士"];
const PRICE = {parse: 2, screen: 3};

const _p = d => d.split("|").map(x => x.startsWith("<") ? x : `<path d="${x}"/>`).join("");
const ICONS = {
  copy: _p('<rect x="9" y="9" width="12" height="12" rx="2"/>|M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1'),
  job: _p('<rect x="3" y="7" width="18" height="13" rx="2"/>|M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2|M3 13h18'),
  people: _p('<circle cx="9" cy="8" r="3.5"/>|M2.5 20a6.5 6.5 0 0 1 13 0|M16 4.5a3.5 3.5 0 0 1 0 7|M18 14.5a6.5 6.5 0 0 1 3.5 5.5'),
  star: _p("m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"),
  book: _p("M4 19.5V5a2 2 0 0 1 2-2h14v16H6.5A2.5 2.5 0 0 0 4 21.5|M20 19v3H6.5|M9 7h7|M9 11h5"),
  pie: _p("M21.2 15.9A10 10 0 1 1 8 2.8|M22 12A10 10 0 0 0 12 2v10z"),
  gear: _p('<circle cx="12" cy="12" r="3"/>|M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z'),
  left: _p("m15 18-6-6 6-6"), right: _p("m9 18 6-6-6-6"), down: _p("m6 9 6 6 6-6"),
  search: _p('<circle cx="11" cy="11" r="7"/>|m20 20-3.5-3.5'),
  plus: _p("M12 5v14|M5 12h14"), x: _p("M18 6 6 18|M6 6l12 12"), check: _p("M20 6 9 17l-5-5"),
  bell: _p("M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9|M10.3 21a1.9 1.9 0 0 0 3.4 0"),
  phone: _p("M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z"),
  mail: _p('<rect x="2" y="4" width="20" height="16" rx="2"/>|m22 7-10 6L2 7'),
  building: _p('<rect x="4" y="2" width="16" height="20" rx="1"/>|M9 22v-4h6v4|M8 6h.01|M12 6h.01|M16 6h.01|M8 10h.01|M12 10h.01|M16 10h.01|M8 14h.01|M12 14h.01|M16 14h.01'),
  school: _p("M22 10 12 5 2 10l10 5 10-5z|M6 12v5c3 2 9 2 12 0v-5"),
  download: _p("M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4|m7 10 5 5 5-5|M12 15V3"),
  print: _p("M6 9V2h12v7|M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2|<rect x=\"6\" y=\"14\" width=\"12\" height=\"8\"/>"),
  full: _p("M8 3H5a2 2 0 0 0-2 2v3|M21 8V5a2 2 0 0 0-2-2h-3|M3 16v3a2 2 0 0 0 2 2h3|M16 21h3a2 2 0 0 0 2-2v-3"),
  trash: _p("M3 6h18|M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6|M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"),
  more: _p('<circle cx="5" cy="12" r="1"/>|<circle cx="12" cy="12" r="1"/>|<circle cx="19" cy="12" r="1"/>'),
  upload: _p("M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4|m17 8-5-5-5 5|M12 3v12"),
  inbox: _p("M22 12h-6l-2 3h-4l-2-3H2|M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z"),
  file: _p("M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z|M14 2v5h6"),
};
const ic = n => `<svg class="ic l" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
const paintIcons = (el = document) => $$("[data-ic]", el).forEach(e => { if (!e.firstChild) e.innerHTML = ic(e.dataset.ic); });
paintIcons();

// ------------------------------------------------------------------ 工具
async function api(path, opt = {}) {
  const r = await fetch(path, opt.body && !(opt.body instanceof FormData)
    ? {...opt, headers: {"Content-Type": "application/json"}, body: JSON.stringify(opt.body)} : opt);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
}
function toast(msg, ms = 2600, act = "", fn = null) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  if (act && fn) { const b = document.createElement("button"); b.className = "tact"; b.textContent = act; b.onclick = () => { t.hidden = true; fn(); }; t.append(b); }
  clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, ms);
}

// ------------------------------------------------------------------ 演示账号登录
let APP_STARTED = false;
function showAuth() {
  document.body.classList.remove("auth-pending");
  document.body.classList.add("auth-required");
  $("#authScreen").hidden = false;
  $("#authUser").focus();
}
function hideAuth() {
  document.body.classList.remove("auth-pending", "auth-required");
  $("#authScreen").hidden = true;
}
async function checkAuth() {
  const r = await fetch("/api/auth/me", {credentials: "same-origin"});
  if (!r.ok) throw new Error("请先登录");
  return r.json();
}
async function startApp() {
  if (APP_STARTED) return;
  APP_STARTED = true;
  try { STATUS = await api("/api/status"); $("#modeTag").hidden = !STATUS.mock; } catch (e) {}
  try { SET = {...SET, ...(await api("/api/settings"))}; } catch (e) {}
  if (!location.hash || location.hash === "#/") location.replace("#/jobs");
  route();
}
$("#authForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = $("#authSubmit"), err = $("#authError");
  btn.disabled = true; btn.textContent = "登录中…"; err.hidden = true;
  try {
    const r = await fetch("/api/auth/login", {method: "POST", headers: {"Content-Type": "application/json"},
      credentials: "same-origin", body: JSON.stringify({username: $("#authUser").value, password: $("#authPass").value})});
    if (!r.ok) { let d = {}; try { d = await r.json(); } catch (_) {} throw new Error(d.detail || "登录失败"); }
    hideAuth(); await startApp();
  } catch (e) {
    err.textContent = e.message; err.hidden = false; $("#authPass").select();
  } finally { btn.disabled = false; btn.textContent = "登录"; }
});
const when = t => t ? new Date(t * 1000).toLocaleString("zh-CN", {hour12: false, month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit"}) : "—";
const day = t => t ? new Date(t * 1000).toLocaleDateString("zh-CN") : "";
const baseName = f => String(f || "").replace(/\.[a-z0-9]+$/i, "");
const nameOf = r => (r.info || {}).name || baseName(r.filename) || "未识别姓名";
const qs = () => Object.fromEntries(new URLSearchParams(location.hash.split("?")[1] || ""));
const hashOf = (base, p) => base + (Object.entries(p).filter(([, v]) => v !== "" && v != null).length
  ? "?" + new URLSearchParams(Object.entries(p).filter(([, v]) => v !== "" && v != null)).toString() : "");
const done = r => r.status === "done" && r.assessment && r.assessment.tier;
let SET = {reject_reasons: [], user_name: "HR", company: ""}, TIMER = null, STATUS = {};

function setTop(title, {tabs = "", nav = "", back = ""} = {}) {
  $("#pageTitle").textContent = title;
  $("#pageTabs").innerHTML = tabs;
  $("#back").hidden = !back; if (back) $("#back").href = back;
  $$(".side a[data-nav]").forEach(a => a.classList.toggle("on", a.dataset.nav === nav));
  document.title = title ? `${title} · 鉴聘` : "鉴聘";
}
function openModal(html, wide = false) {
  const m = $("#modal"); m.innerHTML = `<div class="mbox" style="${wide ? "width:min(820px,100%)" : ""}">${html}</div>`; m.hidden = false;
  $$("[data-x]", m).forEach(b => b.onclick = closeModal);
  setTimeout(() => $("input:not([type=radio]):not([type=checkbox]),textarea", m)?.focus(), 30);
}
function closeModal() { const m = $("#modal"); m.hidden = true; m.innerHTML = ""; }
$("#modal").addEventListener("mousedown", e => { if (e.target.id === "modal") closeModal(); });
function closePops(except) { $$(".pop").forEach(p => { if (p !== except) p.hidden = true; }); }
document.addEventListener("click", e => { if (!e.target.closest(".pop-wrap")) closePops(); });
function togglePop(btn, pop, before) {
  btn.onclick = async e => { e.stopPropagation(); const open = pop.hidden; closePops(pop); if (open && before) await before(); pop.hidden = !open; };
}
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); toast("已复制"); }
  catch (e) { const a = document.createElement("textarea"); a.value = t; document.body.append(a); a.select(); document.execCommand("copy"); a.remove(); toast("已复制"); }
}

// ------------------------------------------------------------------ 顶栏
togglePop($("#add"), $("#addPop"));
$("#addPop").addEventListener("click", () => closePops());
$("#addUp").onclick = () => pickUpload();
$("#sideUp").onclick = () => pickUpload();
togglePop($("#bell"), $("#bellPop"), async () => {
  const d = await api("/api/notices");
  $("#bellPop").innerHTML = d.items.length ? `<div class="ph">通知</div>` + d.items.map(n =>
    `<a href="${esc(n.link || "#/resumes")}" class="${n.read ? "" : "unread"}">${esc(n.text)}<div class="small faint">${when(n.created)}</div></a>`).join("")
    : `<div class="ph" style="padding:18px 12px">暂无通知</div>`;
  if (d.unread) { await api("/api/notices/read", {method: "POST"}); $("#bellBadge").hidden = true; }
});
togglePop($("#me"), $("#mePop"));
$("#mePop").addEventListener("click", async e => {
  if (!e.target.closest("#logoutLink")) return;
  e.preventDefault();
  try { await api("/api/auth/logout", {method: "POST"}); } finally { location.reload(); }
});
let qT = null;
$("#q").oninput = () => {
  clearTimeout(qT);
  qT = setTimeout(async () => {
    const q = $("#q").value.trim(), pop = $("#qPop");
    if (!q) { pop.hidden = true; return; }
    const d = await api(`/api/search?q=${encodeURIComponent(q)}`);
    const hl = s => esc(s).split(esc(q)).join(`<mark>${esc(q)}</mark>`);
    pop.innerHTML = (d.jobs.length ? `<div class="ph">职位</div>` + d.jobs.map(j => `<a href="#/resumes?job=${j.id}">${hl(j.title)}</a>`).join("") : "") +
      (d.resumes.length ? `<div class="ph">候选人</div>` + d.resumes.map(r => `<a href="${hashOf("#/resumes", {job: r.job_id || "", stage: r.stage || "", open: r.id})}">${hl(nameOf(r))}
        <span class="small faint">　${esc(r.job_title || "待分配")}</span></a>`).join("") : "") ||
      `<div class="ph" style="padding:16px 12px">没有找到「${esc(q)}」</div>`;
    pop.hidden = false;
  }, 220);
};
$("#q").onkeydown = e => { if (e.key === "Enter") { $("#qPop").hidden = true; location.hash = hashOf("#/resumes", {q: $("#q").value.trim()}); } };

async function refreshBadges() {
  try {
    const [t, n] = await Promise.all([api("/api/todo"), api("/api/notices")]);
    const k = t.todo.unseen + t.todo.inbox;
    $("#inboxBadge").hidden = !k; $("#inboxBadge").textContent = k > 99 ? "99+" : k;
    $("#bellBadge").hidden = !n.unread; $("#bellBadge").textContent = n.unread;
    SET.user_name = t.user_name; SET.company = t.company; SET.todo = t.todo; SET.mail = t.mail;
    $("#me").textContent = t.user_name && t.user_name !== "HR" ? t.user_name.slice(0, 1) : "HR";
    $("#mePop").innerHTML = `<div class="ph">${esc(t.company || "未填写公司名")}</div><div class="ph" style="color:var(--ink);padding-top:0">${esc(t.user_name || "HR")}</div>
      <a href="#/settings/general">基本信息</a><a href="#/settings/mail">收简历邮箱</a><a href="#/settings/billing">充值与用量</a><a href="#/settings/data">数据与隐私</a><a href="javascript:;" id="logoutLink">退出登录</a>`;
  } catch (e) {}
}

// ------------------------------------------------------------------ 路由
window.addEventListener("hashchange", route);
async function route() {
  clearInterval(TIMER); closeDrawer(); closeModal(); closePops();
  const p = qs(), seg = location.hash.split("?")[0].replace(/^#\/?/, "").split("/");
  try {
    if (seg[0] === "new") seg[1] === "jd" ? jdPage() : await wizard();
    else if (seg[0] === "job" && seg[1]) {
      if (seg[2] === "crit") await critPage(seg[1]);
      else if (seg[2] === "info") await wizard(seg[1]);
      else if (p.open || p.stage) location.replace(hashOf("#/resumes", {job: seg[1], stage: p.stage || "", open: p.open || ""}));
      else location.replace(`#/job/${seg[1]}/crit`);
    }
    else if (seg[0] === "resumes") await libPage(p);
    else if (seg[0] === "talent") await libPage({...p, talent: p.talent || "interview"});
    else if (seg[0] === "learn") await learnPage();
    else if (seg[0] === "report") await reportPage();
    else if (seg[0] === "settings") await settingsPage(seg[1] || "mail");
    else await jobsPage(p);
  } catch (e) {
    $("#view").innerHTML = `<div class="page"><div class="card">出错了：${esc(e.message)}</div></div>`;
  }
  refreshBadges();
}

// ------------------------------------------------------------------ 职位
async function jobsPage(p) {
  const all = await api("/api/jobs"), st = p.st === "closed" ? "closed" : "open";
  const js = all.filter(j => (j.status === "closed") === (st === "closed"));
  const nOpen = all.filter(j => j.status !== "closed").length;
  setTop("职位", {nav: "jobs", tabs: `<a href="#/jobs" class="${st === "open" ? "on" : ""}">招聘中<span class="n">${nOpen}</span></a>
    <a href="#/jobs?st=closed" class="${st === "closed" ? "on" : ""}">已关闭<span class="n">${all.length - nOpen}</span></a>`});
  if (!all.length) {
    $("#view").innerHTML = `<div class="page"><div class="card"><div class="guide">${ic("job")}<h2>还没有职位</h2><p>先建一个职位，AI 会按它的要求逐条比对简历</p>
      <div class="gcards"><a class="gcard" href="#/new/jd">${ic("file")}<b>导入 JD</b><span>粘贴招聘网站上的职位描述，自动拆成筛选条件</span></a>
        <a class="gcard" href="#/new/manual">${ic("plus")}<b>手动创建</b><span>按表单填写学历、年限、技能要求</span></a></div></div></div></div>`;
    return;
  }
  const meta = j => { const m = j.meta || {}; return [m.city, m.dept, m.headcount ? `招 ${m.headcount} 人` : "", m.salary_min || m.salary_max ? `${m.salary_min || "?"}–${m.salary_max || "?"}k` : ""].filter(Boolean).join(" · "); };
  const num = (j, k, stage, f = "") => `<a class="numl ${j[k] ? "" : "z"}" href="${hashOf("#/resumes", {job: j.id, stage, f})}">${j[k] || 0}</a>`;
  $("#view").innerHTML = `<div class="page"><div class="card" style="padding:8px 24px">
    ${js.length ? `<table class="jobs"><thead><tr><th>职位</th><th>未查看</th><th>初筛</th><th>用人部门</th><th>面试库</th><th>未入选</th><th>全部</th><th>创建</th><th></th></tr></thead><tbody>
    ${js.map(j => `<tr data-id="${j.id}"><td class="jt"><a href="#/job/${j.id}/crit"><b>${esc(j.title)}</b></a>
        <div class="small faint">${esc(meta(j)) || "&nbsp;"}${j.running ? `　初筛中 ${j.running}` : ""}</div></td>
      <td>${num(j, "unseen", "screen", "unseen")}</td><td>${num(j, "screen", "screen")}</td><td>${num(j, "hm", "hm")}</td>
      <td>${num(j, "interview", "interview")}</td><td>${num(j, "rejected", "rejected")}</td><td class="muted num">${j.n}</td>
      <td class="faint small">${day(j.created)}</td>
      <td class="r"><div class="ops"><button class="lk up">上传简历</button><a class="lk" href="#/resumes?job=${j.id}">看简历</a>
        <span class="pop-wrap"><button class="lk mo">${ic("more")}</button><div class="pop pop-r menu" hidden>
          <a href="#/job/${j.id}/info">编辑职位信息</a><a href="/api/jobs/${j.id}/export.xlsx">导出 Excel</a>
          <a href="javascript:;" class="tg">${j.status === "closed" ? "重新开放" : "关闭职位"}</a><a href="javascript:;" class="red rm">删除职位</a></div></span></div></td></tr>`).join("")}
    </tbody></table>` : `<div class="empty">没有${st === "closed" ? "已关闭" : "招聘中"}的职位</div>`}</div></div>`;
  $$("#view tr[data-id]").forEach(tr => {
    const id = tr.dataset.id, j = js.find(x => x.id === id);
    $(".up", tr).onclick = () => pickUpload(id);
    togglePop($(".mo", tr), $(".pop", tr));
    $(".tg", tr).onclick = async () => {
      await api(`/api/jobs/${id}/status`, {method: "PUT", body: {status: j.status === "closed" ? "open" : "closed"}});
      toast(j.status === "closed" ? "已重新开放" : "已关闭，邮箱里的新简历不会再归到这个职位"); route();
    };
    $(".rm", tr).onclick = () => {
      openModal(`<h2>删除「${esc(j.title)}」？</h2><p class="muted">这个职位下的 ${j.n} 份简历、筛选结果和纠正记录会一起删除，不能恢复。</p>
        <div class="mfoot"><button data-x>取消</button><button class="primary" id="rmGo" style="background:var(--no);border-color:var(--no)">删除</button></div>`);
      $("#rmGo").onclick = async () => { await api(`/api/jobs/${id}`, {method: "DELETE"}); closeModal(); toast("已删除"); route(); };
    };
  });
}

// 上传简历：没指定职位时先选
let UPJOB = null;
async function pickUpload(jobId) {
  try { STATUS = await api("/api/status"); } catch (e) {}
  const js = (await api("/api/jobs")).filter(j => j.status !== "closed");
  if (!js.length) { toast("请先创建职位"); location.hash = "#/new/manual"; return; }
  const cur = jobId || qs().job;
  const canDir = "webkitdirectory" in document.createElement("input") && !matchMedia("(pointer:coarse)").matches;
  openModal(`<h2>上传简历</h2><label class="fi"><span>放到哪个职位</span><select id="upJ">${js.map(j => `<option value="${j.id}" ${j.id === cur ? "selected" : ""}>${esc(j.title)}</option>`).join("")}</select></label>
    <div class="updrop" id="upDrop">${ic("upload")}<b>${canDir ? "把简历或整个文件夹拖到这里" : "选择要上传的简历"}</b>
      <span>PDF、Word、图片都可以${STATUS.trial ? "" : "，数量不限"}；子文件夹里的也会找出来，其他文件自动跳过</span>
      <div class="row" style="justify-content:center;margin-top:14px"><button class="primary" id="upF">选择文件</button>${canDir ? `<button id="upD">选择文件夹</button>` : ""}</div></div>
    <p class="faint small" style="margin-top:12px">传完就存好了，解析和初筛在后台慢慢做，可以关掉网页。每份解析 ${PRICE.parse} 点 + 初筛 ${PRICE.screen} 点，失败不扣；重复的文件只收一次。</p>
    <div class="mfoot"><button data-x>取消</button></div>`);
  const go = fs => { const j = $("#upJ").value; closeModal(); startUpload(j, fs); };
  if (STATUS.trial) { const t = STATUS.trial, left = Math.max(0, t.max - t.used);
    $("#upDrop").insertAdjacentHTML("beforebegin", `<div class="notice warn">这是测试账号，最多测试 <b>${t.max}</b> 份简历，${left ? `还能传 <b>${left}</b> 份` : "额度已用完"}。超出的部分不会上传。</div>`); }
  $("#upF").onclick = () => { $("#files").value = ""; $("#files").onchange = () => go([...$("#files").files]); $("#files").click(); };
  if ($("#upD")) $("#upD").onclick = () => { $("#dirs").value = ""; $("#dirs").onchange = () => go([...$("#dirs").files]); $("#dirs").click(); };
  const dz = $("#upDrop");
  dz.ondragover = e => { e.preventDefault(); dz.classList.add("on"); };
  dz.ondragleave = () => dz.classList.remove("on");
  dz.ondrop = async e => { e.preventDefault(); dz.classList.remove("on"); go(await droppedFiles(e.dataTransfer)); };
}

// 拖进来的可能是文件夹：逐层展开
async function droppedFiles(dt) {
  const entries = [...dt.items].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return [...dt.files];
  const out = [];
  const walk = async en => {
    if (en.isFile) { out.push(await new Promise((ok, no) => en.file(ok, no)).catch(() => null)); return; }
    const rd = en.createReader();
    for (;;) {  // readEntries 一次最多返回约 100 个，要反复读到空
      const batch = await new Promise((ok, no) => rd.readEntries(ok, no)).catch(() => []);
      if (!batch.length) break;
      for (const c of batch) await walk(c);
    }
  };
  for (const en of entries) await walk(en);
  return out.filter(Boolean);
}

const UP_EXT = /\.(pdf|docx?|wps|rtf|html?|mht|mhtml|png|jpe?g|webp|txt)$/i, UP_MAX = 10 * 2 ** 20;
let UPSTATE = null;
async function startUpload(jobId, all) {
  if (UPSTATE) { toast("上一批还在上传，等它传完再加"); return; }
  let fs = all.filter(f => UP_EXT.test(f.name) && !f.name.startsWith(".") && !f.name.startsWith("~$") && f.size > 0 && f.size <= UP_MAX);
  if (STATUS.trial) { const left = Math.max(0, STATUS.trial.max - STATUS.trial.used);
    if (!left) { toast(`测试账号的 ${STATUS.trial.max} 份额度已用完`, 5000); return; }
    if (fs.length > left) { toast(`测试账号还能传 ${left} 份，只上传前 ${left} 份`, 6000); fs = fs.slice(0, left); } }
  const big = all.filter(f => UP_EXT.test(f.name) && f.size > UP_MAX).length, other = all.length - fs.length - big;
  if (!fs.length) { toast(big ? `${big} 份文件超过 10 MB，没有上传` : "没有找到简历文件（支持 PDF、Word、图片）", 5000); return; }
  const batches = [];  // 每批最多 8 份、20 MB，单个请求小，断了只重传这一批
  let cur = [], size = 0;
  for (const f of fs) {
    if (cur.length && (cur.length >= 8 || size + f.size > 20 * 2 ** 20)) { batches.push(cur); cur = []; size = 0; }
    cur.push(f); size += f.size;
  }
  if (cur.length) batches.push(cur);
  const st = UPSTATE = {total: fs.length, sent: 0, ok: 0, dup: 0, failed: [], skipped: big + other, big};
  const bar = document.createElement("div"); bar.className = "upbar"; document.body.appendChild(bar);
  const draw = () => { bar.innerHTML = `<b>正在上传 ${st.sent} / ${st.total}</b><span>传完之前请不要关闭网页</span><i><em style="width:${Math.round(st.sent / st.total * 100)}%"></em></i>`; };
  draw();
  window.onbeforeunload = e => { e.preventDefault(); return (e.returnValue = "简历还没传完，确定离开吗？"); };
  let moved = false;
  const send = async b => {
    for (let t = 0; t < 4; t++) {
      try {
        const fd = new FormData(); b.forEach(f => fd.append("files", f, f.name));
        const out = await api(`/api/jobs/${jobId}/resumes`, {method: "POST", body: fd});
        st.ok += out.filter(x => x.status === "pending").length; st.dup += out.filter(x => x.status === "duplicate").length;
        st.sent += b.length; draw();
        if (!moved) { moved = true; const h = hashOf("#/resumes", {job: jobId}); if (location.hash === h) route(); else location.hash = h; }
        return;
      } catch (e) {
        if (/额度|次数|不存在|试用环境/.test(e.message)) { st.err = e.message; break; }
        await new Promise(r => setTimeout(r, 1500 * (t + 1)));
      }
    }
    st.failed.push(...b); st.sent += b.length; draw();
  };
  let i = 0;
  await Promise.all([0, 1, 2].map(async () => { while (i < batches.length) await send(batches[i++]); }));
  window.onbeforeunload = null; bar.remove(); UPSTATE = null;
  const parts = [`已上传 ${st.ok} 份，正在后台解析和初筛`];
  if (st.dup) parts.push(`${st.dup} 份重复已跳过`);
  if (st.skipped) parts.push(`${st.skipped} 个非简历或超过 10 MB 的文件已跳过`);
  if (st.failed.length) parts.push(`${st.failed.length} 份没传上去`);
  const failed = st.failed;
  toast(parts.join("；") + (st.err ? `（${st.err}）` : ""), failed.length ? 15000 : 6000, failed.length ? "重传失败的" : "", failed.length ? () => startUpload(jobId, failed) : null);
  if (location.hash.startsWith("#/resumes")) route();
}

// ------------------------------------------------------------------ 手动创建职位（向导）
async function wizard(editId) {
  const job = editId ? await api(`/api/jobs/${editId}`) : null;
  const m = job ? (job.meta || {}) : {};
  const W = {step: 1, title: job?.title || "", hire_type: m.hire_type || "全职", code: m.code || "", headcount: m.headcount || 1, dept: m.dept || "",
    owner: m.owner || SET.user_name || "", city: m.city || "", start: m.start || new Date().toISOString().slice(0, 10), level: m.level || "",
    salary_min: m.salary_min ?? "", salary_max: m.salary_max ?? "", duties: m.duties || "", jd: job?.jd || "", family: "general", edu: "不限", years: 0, skills: ["", "", ""], bonus: [""]};
  setTop(job ? job.title : "创建职位", {nav: "jobs", back: "#/jobs", tabs: job ? jobTabs(job.id, "info") : ""});
  const f = (k, label, req = false, attrs = "") => `<label class="fi"><span>${req ? "<em>*</em>" : ""}${label}</span><input data-k="${k}" value="${esc(W[k])}" ${attrs}></label>`;
  const draw = () => {
    const s1 = `<div class="card"><h2 class="bar-t" style="margin-bottom:26px">职位信息</h2><div class="form2">
      ${f("title", "职位名称", true, 'placeholder="例如：财务经理" maxlength="60"')}
      <div class="fi"><span><em>*</em>职位性质</span><div class="radios">${["全职", "兼职", "实习", "其它"].map(t => `<label><input type="radio" name="ht" value="${t}" ${W.hire_type === t ? "checked" : ""}>${t}</label>`).join("")}</div></div>
      ${f("headcount", "需求人数", true, 'type="number" min="1" max="999"')}${f("code", "职位编号", false, 'placeholder="选填"')}
      ${f("dept", "需求部门", false, 'placeholder="例如：财务部"')}${f("owner", "负责人")}
      ${f("city", "工作城市", false, 'placeholder="例如：杭州"')}${f("start", "招聘开始时间", false, 'type="date"')}
      ${f("level", "职级", false, 'placeholder="选填，例如 P6 / M1"')}
      <div class="fi"><span>月薪范围（千元）</span><div class="pair"><input data-k="salary_min" type="number" min="0" value="${esc(W.salary_min)}" placeholder="最低" style="flex:1">—<input data-k="salary_max" type="number" min="0" value="${esc(W.salary_max)}" placeholder="最高" style="flex:1"></div></div>
      ${job ? `<label class="fi full"><span>JD 原文</span><textarea data-k="jd" rows="14" placeholder="整段岗位描述">${esc(W.jd)}</textarea>
        <span class="faint small" style="margin-top:6px">改了 JD，保存时会列出岗位要求里哪些要跟着改，你确认后再同步</span></label>`
      : `<label class="fi full"><span>岗位职责</span><textarea data-k="duties" rows="6" placeholder="这个岗位每天主要做什么">${esc(W.duties)}</textarea></label>`}
    </div></div>`;
    const lines = (k, max, ph) => `<div class="lines" data-l="${k}">${W[k].map((v, i) => `<div class="li"><input value="${esc(v)}" data-i="${i}" placeholder="${ph}" maxlength="120">
      <button class="iconb rmL" data-i="${i}" title="删除">${ic("x")}</button></div>`).join("")}
      ${W[k].length < max ? `<button class="ghost sm addL" style="align-self:flex-start">${ic("plus")}添加一条</button>` : ""}</div>`;
    const s2 = `<div class="card"><h2 class="bar-t" style="margin-bottom:26px">筛选要求</h2><div class="form2">
      <label class="fi"><span>岗位类型</span><select data-k="family">${Object.entries(FAMILIES).map(([k, v]) => `<option value="${k}" ${W.family === k ? "selected" : ""}>${v[0]}</option>`).join("")}</select></label>
      <div></div>
      <label class="fi"><span>最低学历</span><select data-k="edu">${EDU.map(e => `<option ${W.edu === e ? "selected" : ""}>${e}</option>`).join("")}</select></label>
      ${f("years", "最低工作年限", false, 'type="number" min="0" max="30"')}
      <div class="fi full"><span><em>*</em>技能要求</span>${lines("skills", 8, "例如：独立完成月度结账和合并报表")}</div>
      <div class="fi full"><span>优先考虑</span>${lines("bonus", 3, "例如：有 CPA 证书")}</div>
    </div><p class="faint small" style="margin-top:22px">学历和年限算「必须满足」；技能要求会自动配好分数（排前面的分数高），创建后可以在「岗位要求」里改。不用写性别、年龄、婚育，这些不参与筛选。</p></div>`;
    $("#view").innerHTML = `<div class="wiz">${job ? "" : `<div class="steps"><span class="${W.step === 1 ? "on" : ""}"><i>${W.step > 1 ? ic("check") : 1}</i>职位信息</span><hr>
      <span class="${W.step === 2 ? "on" : ""}"><i>2</i>筛选要求</span></div>`}
      <div class="body">${W.step === 1 ? s1 : s2}</div>
      <div class="foot"><button id="wCancel">取消</button>${W.step === 2 ? `<button id="wPrev">上一步</button>` : ""}
        <button class="primary" id="wNext">${job ? "保存" : W.step === 1 ? "下一步" : "创建职位"}</button></div></div>`;
    $$("[data-k]").forEach(x => x.oninput = x.onchange = () => W[x.dataset.k] = x.value);
    $$("input[name=ht]").forEach(x => x.onchange = () => W.hire_type = x.value);
    $$(".lines").forEach(box => {
      const k = box.dataset.l;
      $$("input", box).forEach(x => x.oninput = () => W[k][+x.dataset.i] = x.value);
      $$(".rmL", box).forEach(b => b.onclick = () => { W[k].splice(+b.dataset.i, 1); if (!W[k].length) W[k].push(""); draw(); });
      $(".addL", box) && ($(".addL", box).onclick = () => { W[k].push(""); draw(); $$("input", box.isConnected ? box : $(`[data-l=${k}]`)).pop()?.focus(); });
    });
    $("#wCancel").onclick = () => history.length > 1 ? history.back() : location.hash = "#/jobs";
    if ($("#wPrev")) $("#wPrev").onclick = () => { W.step = 1; draw(); };
    $("#wNext").onclick = submit;
  };
  const body = () => ({title: W.title.trim(), hire_type: W.hire_type, code: W.code, headcount: +W.headcount || 1, dept: W.dept, owner: W.owner, city: W.city,
    start: W.start, level: W.level, salary_min: W.salary_min === "" ? null : +W.salary_min, salary_max: W.salary_max === "" ? null : +W.salary_max, duties: W.duties});
  async function submit() {
    if (!W.title.trim()) { toast("请填写职位名称"); $("[data-k=title]")?.focus(); return; }
    try {
      if (job) { const r = await api(`/api/jobs/${job.id}/info`, {method: "PUT", body: {...body(), jd: W.jd}});
        if (r.jd_changed || r.meta?.jd_pending) { location.hash = `#/job/${job.id}/crit`; setTimeout(() => syncJd(job.id), 300); } else toast("已保存"); return; }
      if (W.step === 1) { W.step = 2; draw(); return; }
      if (!W.skills.some(s => s.trim())) { toast("请至少填写一条技能要求，AI 按它比对简历"); return; }
      const j = await api("/api/jobs/manual", {method: "POST", body: {...body(), family: W.family, edu: W.edu, years: +W.years || 0,
        skills: W.skills.filter(s => s.trim()), bonus: W.bonus.filter(s => s.trim())}});
      toast("职位已创建，可以上传简历了", 3500); location.replace(`#/resumes?job=${j.id}`);
    } catch (e) { toast(e.message, 5000); }
  }
  draw();
}

// ------------------------------------------------------------------ 职位页公用
const jobTabs = (id, on) => [["crit", "岗位要求"], ["info", "职位信息"]].map(([k, v]) => `<a href="#/job/${id}/${k}" class="${k === on ? "on" : ""}">${v}</a>`).join("")
  + `<a href="#/resumes?job=${id}" class="tabx">看这个职位的简历</a>`;
// 把 total 分按比例拆成整数，合计不变（和后端 _split 一致）
function split(total, ws) {
  const tot = ws.reduce((a, b) => a + b, 0);
  if (!ws.length || tot <= 0) return ws.map(() => 0);
  const raw = ws.map(w => total * w / tot), out = raw.map(Math.floor);
  raw.map((x, i) => [out[i] - x, i]).sort((a, b) => a[0] - b[0]).slice(0, total - out.reduce((a, b) => a + b, 0)).forEach(([, i]) => out[i]++);
  return out;
}
const GRP = {must: ["g-must", "必须满足", "门槛，不占分。没达到直接放 C 档；简历没写明的先放 B 档，问过候选人后可以在简历详情里点「满足」"],
  exp: ["g-exp", "主要工作", "看简历里有没有做过这些事：独立负责拿满分，做过拿 7 成，协助过拿 3 成多"],
  core: ["g-skill", "技能要求", "按简历里的证据给分：符合拿满分，部分符合拿一半"],
  other: ["g-other", "其他得分项", "不用逐条列，AI 按整份简历判断"],
  bonus: ["g-bonus", "优先考虑", "不占分。有的话，同一档里排得更靠前"]};
function reqGroups(p) {
  const sec = (g, xs, pts) => xs.length ? `<div class="rg ${GRP[g][0]}"><div class="rg-h"><span class="gtag">${GRP[g][1]}</span><span class="faint small">${GRP[g][2]}</span></div>
    ${xs.map(x => `<div class="rg-i"><span>${esc(x.text)}</span>${pts && x.pts != null ? `<em>${x.pts} 分</em>` : ""}</div>`).join("")}</div>` : "";
  const c = t => p.criteria.filter(x => x.type === t && !x.manual);
  return sec("must", c("must")) + sec("exp", p.tasks || [], 1) + sec("core", c("core"), 1) + sec("bonus", c("bonus"));
}

// ------------------------------------------------------------------ 导入 JD：粘贴 → 解析 → 核对 → 创建
function jdPage() {
  setTop("导入 JD", {nav: "jobs", back: "#/jobs"});
  const S = {jd: "", d: null, f: {}};
  const F = [["title", "职位名称", 1], ["city", "工作城市"], ["dept", "需求部门"], ["headcount", "需求人数", 0, "number"], ["hire_type", "职位性质"],
    ["salary_min", "月薪最低（千元）", 0, "number"], ["salary_max", "月薪最高（千元）", 0, "number"], ["code", "职位编号"], ["level", "职级"]];
  const step1 = () => {
    $("#view").innerHTML = `<div class="page" style="max-width:900px"><div class="card">
      <h2 style="margin-bottom:6px">第 1 步　粘贴职位描述</h2><p class="faint" style="margin-bottom:20px">把招聘网站上的整段 JD 直接复制过来。会自动认出职位名称、城市、薪资等信息，并拆成岗位要求，下一步可以逐项改</p>
      <textarea id="jd" rows="18" placeholder="直接从招聘网站复制整段 JD">${esc(S.jd)}</textarea>
      <div class="row" style="margin-top:18px"><button class="primary" id="mk">解析</button><span id="mkst" class="faint small"></span>
        <span class="grow"></span><a class="lk" href="#/new/manual">改为手动填写</a></div></div></div>`;
    $("#mk").onclick = async () => {
      const jd = $("#jd").value.trim();
      if (jd.length < 20) return toast("请粘贴完整的 JD");
      $("#mk").disabled = true; $("#mkst").textContent = "正在解析，约 10–30 秒";
      try { S.d = await api("/api/jobs/draft", {method: "POST", body: {jd}}); S.jd = jd; S.f = {hire_type: "全职", headcount: 1, ...S.d.fields}; S.E = null; step2(); }
      catch (e) { toast(e.message, 5000); $("#mkst").textContent = ""; $("#mk").disabled = false; }
    };
  };
  const step2 = () => {
    const got = S.d.fields, miss = F.filter(([k]) => !["hire_type", "headcount"].includes(k) && (got[k] == null || got[k] === ""));
    const inp = ([k, n, req, ty]) => k === "hire_type"
      ? `<label class="fi"><span>${n}</span><select data-k="${k}">${["全职", "兼职", "实习", "其它"].map(t => `<option ${S.f[k] === t ? "selected" : ""}>${t}</option>`).join("")}</select></label>`
      : `<label class="fi ${miss.some(m => m[0] === k) ? "miss" : ""}"><span>${req ? "<em>*</em>" : ""}${n}</span><input data-k="${k}" ${ty ? `type="${ty}" min="0"` : ""} value="${esc(S.f[k] ?? "")}"
          placeholder="${miss.some(m => m[0] === k) ? "JD 里没写，选填" : ""}" maxlength="60"></label>`;
    $("#view").innerHTML = `<div class="page" style="max-width:900px"><div class="card">
      <div class="card-h"><h2>第 2 步　核对职位信息</h2><button class="ghost sm" id="b1">返回改 JD</button></div>
      <div class="notice">${miss.length ? `JD 里没写：${miss.map(m => m[1]).join("、")}。想补就补上，不填也能创建` : "职位信息都认出来了，核对一下就行"}</div>
      <div class="form2">${F.map(inp).join("")}</div></div>
      <div class="card" style="margin-bottom:0"><h2>拆出的岗位要求</h2><p class="faint small" style="margin-top:4px">根据 JD 自动拆好了，核对一下，不对的直接改。创建后也能在「岗位要求」里改</p></div>
      <div id="ed"></div>
      <div class="row" style="justify-content:flex-end"><button id="cx">取消</button><button class="primary" id="mk2">创建职位</button></div></div>`;
    $$("[data-k]").forEach(x => x.oninput = x.onchange = () => S.f[x.dataset.k] = x.value);
    $("#b1").onclick = step1;
    $("#cx").onclick = () => location.hash = "#/jobs";
    S.E = S.E || stdEditor(S.d.std || S.d.profile, {meta: {salary_max: S.f.salary_max}});
    S.E.mount($("#ed"));
    $("#mk2").onclick = async () => {
      if (!String(S.f.title || "").trim()) { toast("请填写职位名称"); $("[data-k=title]").focus(); return; }
      const bad = S.E.problems();
      if (bad.length) return toast(bad[0], 5000);
      const info = Object.fromEntries(Object.entries(S.f).map(([k, v]) => [k, ["headcount", "salary_min", "salary_max"].includes(k) ? (v === "" || v == null ? null : +v) : String(v ?? "").trim()]));
      $("#mk2").disabled = true;
      try {
        const old = await api("/api/jobs").catch(() => []);
        const j = await api("/api/jobs", {method: "POST", body: {jd: S.jd, draft_id: S.d.draft_id, info, grade: S.E.S.level || ""}});
        if (S.E.changed()) await api(`/api/jobs/${j.id}/standard`, {method: "PUT", body: S.E.body()});
        location.replace(`#/job/${j.id}/crit`);
        toast(old.some(o => o.title === j.title) ? `已创建。注意已经有一个同名职位「${j.title}」` : `已创建「${j.title}」，核对岗位要求后就可以上传简历`, 6000);
      } catch (e) { toast(e.message, 5000); $("#mk2").disabled = false; }
    };
  };
  step1();
}

// ------------------------------------------------------------------ 岗位要求（每项一个分数，合计 100）
function rescreenModal(id, n, stale = false) {
  openModal(`<h2>重新判断 ${n} 份简历？</h2><p class="muted">每份 ${PRICE.screen} 点，约 ${n * PRICE.screen} 点（${(n * PRICE.screen * 0.1).toFixed(1)} 元）。已经纠正过的判断、你确认过的「必须满足」都会保留。</p>
    <div class="mfoot"><button data-x>取消</button><button class="primary" id="rsGo">开始</button></div>`);
  $("#rsGo").onclick = async () => { const r = await api(`/api/jobs/${id}/rescreen${stale ? "?only_stale=true" : ""}`, {method: "POST"}); closeModal(); toast(`已开始重新判断 ${r.n} 份`); location.hash = `#/resumes?job=${id}`; };
}
async function syncJd(id) {
  toast("正在比对 JD 和现在的岗位要求，约 10–30 秒", 30000);
  let d;
  try { d = await api(`/api/jobs/${id}/jd/preview`, {method: "POST"}); } catch (e) { toast(e.message, 6000); return; }
  $("#toast").hidden = true;
  const KN = {task: "主要工作", must: "必须满足", core: "技能要求", bonus: "优先考虑"};
  const li = (x, c) => `<div class="df ${c}"><span>${c === "add" ? "＋" : "－"}</span><span class="faint small">${KN[x.kind] || ""}</span>${esc(x.text)}</div>`;
  if (!d.diff.add.length && !d.diff.drop.length && !d.diff.industry) {
    await api(`/api/jobs/${id}/jd/apply`, {method: "POST", body: {skip: true}});
    toast("JD 的改动不影响岗位要求，不用同步", 4000); return route();
  }
  openModal(`<h2>把 JD 的改动同步到岗位要求</h2>
    <div class="dfs">${d.diff.add.map(x => li(x, "add")).join("")}${d.diff.drop.map(x => li(x, "drop")).join("")}
      ${d.diff.industry ? `<div class="df add"><span>～</span><span class="faint small">行业要求</span>「${esc(d.diff.industry[0] || "无")}」→「${esc(d.diff.industry[1] || "无")}」</div>` : ""}</div>
    <p class="muted" style="margin-top:14px">其余 ${d.diff.same} 项没变，你调过的分数和判断标准都保留。新加的项会先给一个分数，总分仍是 100，同步后可以再调。</p>
    <div class="mfoot"><button id="jdNo">不同步</button><button class="primary" id="jdOk">同步</button></div>`, true);
  $("#jdNo").onclick = async () => { await api(`/api/jobs/${id}/jd/apply`, {method: "POST", body: {skip: true}}); closeModal(); route(); };
  $("#jdOk").onclick = async () => {
    try { const r = await api(`/api/jobs/${id}/jd/apply`, {method: "POST", body: {draft_id: d.draft_id}}); closeModal(); toast(r.rescreening ? `已同步，正在按新要求重新判断 ${r.rescreening} 份简历` : "已同步", 6000); location.replace(`#/job/${id}/crit`); route(); }
    catch (e) { toast(e.message, 5000); }
  };
}
// 各块名字：校招看的是实习和项目经历
// ------------------------------------------------------------------ 岗位要求编辑器：硬性条件 + 评分依据（岗位要求页、创建职位第 2 步共用）
const BK_N = lv => ({exp: lv === "campus" ? "实习和项目经历" : "主要工作", skill: "技能要求", ach: "成果", ind: "行业场景", edu: "教育背景"});
const BK_C = {exp: "g-exp", skill: "g-skill", ach: "g-ach", ind: "g-ind", edu: "g-edu"};
const BK_D = {ach: "写了能核实的结果（数字、获奖、上线的项目）得分高，只写职责得分低。AI 按整份简历判断，不用逐条列",
  edu: "只看学历比要求高多少、专业对不对口，不看学校名气。社招一般不用这一项",
  ind: "做过同行业、同场景的得分高。写上行业，例如：互联网电商、制造业"};
const FWARN = "按性别、年龄筛选可能构成就业歧视（《就业促进法》《妇女权益保障法》等），请先确认有合法依据，例如法律规定的特殊岗位";
// 「2 年以上企业法务或律所工作经验」→ 经验要求 2 年以上（年数按 AI 判断的同类工作年数算）
const YRS_RE = /^(?:具有|拥有|有)?(\d{1,2})(?:年及以上|年以上|\+年)(?:的)?[\u4e00-\u9fa5A-Za-z/、或和与及]{0,30}?(?:工作)?(?:经验|经历)(?:优先)?$/;
// 硬性条件放在哪一行：HR 在哪行加的就放哪行；JD 拆出来的按文字归类
const slotOf = c => c.slot || (/证|资格|执照|职称|注册|CPA|CFA|ACCA|PMP|驾照/i.test(c.text) ? "cert" : /学历|专业|学位|院校|毕业/.test(c.text) ? "edu"
  : /经验|经历|从事|从业|工作过|年以上/.test(c.text) ? "exp" : "other");
const HOT_CITIES = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "苏州", "西安"];
const rKey2 = r => `${r[0] ?? ""}-${r[1] ?? ""}`;
const rTxt = (r, u) => r[0] != null && r[1] != null ? `${r[0]}–${r[1]} ${u}` : r[0] != null ? `${r[0]} ${u}以上` : `${r[1]} ${u}以下`;
const gTxt = g => g === "fresh" ? "在校 / 应届" : g.endsWith("+") ? `${+g.slice(2, 4) - 1} 年以后毕业` : `${g.slice(2)} 年毕业`;
// 硬性条件 → 给 HR 看的短句（和后端 filter_label 一致）
function fLabels(f) {
  f = f || {};
  const rs = r => !r ? [] : Array.isArray(r[0]) || r[0] == null && Array.isArray(r[1]) ? r : [r];
  return [f.degree && `学历 ${f.degree}及以上`, f.fulltime && "仅统招（全日制）", f.no_zsb && "排除专升本",
    (f.years || f.grad) && `经验要求 ${[...rs(f.years).map(r => rTxt(r, "年")), ...(f.grad || []).map(gTxt)].join("、")}`,
    f.cities?.length && `城市 ${f.cities.join("、")}`, f.age && `年龄 ${rs(f.age).map(r => rTxt(r, "岁")).join("、")}`, f.gender && `性别 ${f.gender}`,
    f.salary_max && `期望薪资不超过 ${f.salary_max}k`, f.tenure_min && `平均每份工作不少于 ${f.tenure_min} 年`, f.gap_max && `职业断档不超过 ${f.gap_max} 个月`].filter(Boolean);
}
function stdEditor(p, o = {}) {
  const V2 = !!p.tasks?.length, KS = V2 ? ["exp", "skill", "ach", "ind", "edu"] : ["exp", "skill", "ach"];
  const ranges = r => !r ? [] : Array.isArray(r[0]) || (r[0] == null && Array.isArray(r[1])) ? r.map(x => [...x]) : [[...r]];
  const f0 = JSON.parse(JSON.stringify(p.filters || {}));
  if (f0.age) f0.age = ranges(f0.age);
  if (f0.years) f0.years = ranges(f0.years);
  const S = {tasks: (p.tasks || []).map(t => ({...t})), crit: p.criteria.map(c => ({...c, rubric: {...(c.rubric || {})}})), b: {...(p.blocks || {})},
    role: p.role || "", ind: p.industry || "", level: p.level || "mid", family: p.family || "general", f: f0, ln: {a: 70, b: 40, ...(p.lines || {})},
    manual: {exp: false, skill: false}, open: null};
  delete S.f.school;
  // 老职位里「大专及以上学历」「2 年以上 XX 经验」这类门槛，放进上面对应的按钮，不重复
  S.crit = S.crit.filter(c => { const y = c.type === "must" && !c.manual && c.text.replace(/\s+/g, "").match(YRS_RE);
    if (y) { const r = [+y[1], null]; S.f.years = [...(ranges(S.f.years)).filter(x => rKey2(x) !== rKey2(r)), r]; return false; }
    return true; });
  S.crit = S.crit.filter(c => { const m = c.type === "must" && !c.manual && c.text.replace(/\s+/g, "").match(/^(?:学历)?(?:要求)?[:：]?(?:全日制|统招)?(大专|本科|硕士|博士)(?:及|或)?以上(?:学历)?[，,]?(全日制|统招)?(?:学历)?$/);
    if (!m || (S.f.degree && S.f.degree !== m[1])) return true;
    S.f.degree = m[1]; if (m[2] || /全日制|统招/.test(c.text)) S.f.fulltime = true; return false; });
  const core = () => S.crit.filter(c => c.type === "core" && !c.manual);
  S.on = new Set(KS.filter(k => k === "exp" || (k === "skill" ? core().length : k === "ind" ? S.ind.trim() && +S.b.ind > 0 : +S.b[k] > 0)));
  const names = () => V2 ? BK_N(S.level) : {exp: "经验对口", skill: "技能要求", ach: "成果"};
  const act = () => KS.filter(k => S.on.has(k));
  const val = k => !S.on.has(k) ? 0 : k === "exp" && V2 ? S.tasks.reduce((a, t) => a + (+t.pts || 0), 0) : k === "skill" ? core().reduce((a, c) => a + (+c.pts || 0), 0) : +S.b[k] || 0;
  const sums = () => { const s = Object.fromEntries(KS.map(k => [k, val(k)])); return {...s, all: KS.reduce((a, k) => a + s[k], 0)}; };
  const body = () => {
    const s = sums();
    return {role: S.role, industry: S.on.has("ind") ? S.ind : "", level: S.level, family: S.family, filters: S.f, lines: S.ln,
      blocks: Object.fromEntries(KS.map(k => [k, s[k]])), tasks: S.tasks.filter(t => t.text.trim()), criteria: S.crit.filter(c => c.text.trim())};
  };
  // 一块的总分改了：这一块里的每一项按现在的比例重新拆
  const re = (xs, n) => split(n, xs.map(x => +x.pts || +x.weight || 1)).forEach((v, i) => xs[i].pts = v);
  const assign = (k, v) => {
    v = Math.max(0, Math.round(v));
    if (k === "exp" && V2) re(S.tasks, v); else if (k === "skill") re(core(), v); else S.b[k] = v;
  };
  // 改一块的分数，相邻的那块（最后一块就是前一块）跟着反向变，总分保持 100
  const setSeg = (k, v) => {
    const a = act(), i = a.indexOf(k), nb = a[i + 1] || a[i - 1], cur = sums();
    v = Math.max(0, Math.min(100, Math.round(+v || 0)));
    if (!nb) return assign(k, v);
    let rest = cur[nb] - (v - cur[k]);
    if (rest < 0) { v += rest; rest = 0; }
    assign(k, v); assign(nb, rest);
  };
  const addSeg = k => {
    const s = sums(), big = act().reduce((m, x) => s[x] > s[m] ? x : m, "exp"), give = Math.max(1, Math.min(10, s[big] - 1));
    S.on.add(k); assign(big, s[big] - give); assign(k, give);
  };
  const dropSeg = k => {
    const a = act(), i = a.indexOf(k), nb = a[i + 1] || a[i - 1], s = sums();
    S.on.delete(k); if (k !== "skill") S.b[k] = 0;
    if (nb) assign(nb, s[nb] + s[k]);
  };
  // 新加一项：先给平均分，再把这一块的总分重新拆
  const addItem = (xs, x, k) => { const t = val(k); xs.push({...x, pts: xs.length ? Math.round(t / xs.length) : 0}); if (xs.length > 1) re(xs, t); };
  const lnOk = () => S.ln.b >= 1 && S.ln.a > S.ln.b && S.ln.a <= 100;
  const problems = () => {
    const s = sums(), out = [];
    if (s.all !== 100) out.push(`各部分加起来要等于 100，现在是 ${s.all}`);
    if (!lnOk()) out.push("A 档线要高于 B 档线");
    if (S.on.has("ind") && !S.ind.trim()) out.push("「行业场景」要写上是什么行业，不要就删掉这一项");
    if (V2 && !S.tasks.some(t => t.text.trim())) out.push(`至少保留一项${names().exp}`);
    if (!S.crit.some(c => c.text.trim() && !c.manual) && !S.tasks.length) out.push("至少保留一条岗位要求");
    return out;
  };
  let el = null;

  // ---------------- 硬性条件
  const chip = (on, attrs, label, x = "") => `<button type="button" class="ch ${on ? "on" : ""}" ${attrs}>${label}${x}</button>`;
  const opt = (v, cur, label) => `<option value="${v}" ${String(cur ?? "") === String(v) ? "selected" : ""}>${label}</option>`;
  const hard = () => {
    const f = S.f, Y = new Date().getFullYear();
    const rangeRow = (k, unit, presets) => {
      const cur = f[k] || [], keys = cur.map(rKey2), extra = cur.filter(r => !presets.some(p => rKey2(p) === rKey2(r)));
      return chip(!cur.length && !(k === "years" && f.grad?.length), `data-clr="${k}"`, "不限")
        + (k === "years" ? ["fresh", String(Y), String(Y + 1), `${Y + 2}+`].map(g => chip(f.grad?.includes(g), `data-grad="${g}"`, gTxt(g))).join("") : "")
        + [...presets, ...extra].sort((a, b) => (a[0] ?? -1) - (b[0] ?? -1) || (a[1] ?? 999) - (b[1] ?? 999))
          .map(r => extra.includes(r) ? chip(true, `data-rg="${k}" data-v="${rKey2(r)}"`, rTxt(r, unit), " ✕") : chip(keys.includes(rKey2(r)), `data-rg="${k}" data-v="${rKey2(r)}"`, rTxt(r, unit))).join("")
        + (S.open === k ? `<span class="cin">${k === "years" ? `<span class="faint">至少</span><input type="number" min="0" id="cA" placeholder="几">` : `<input type="number" min="0" id="cA" placeholder="最低"><i>–</i><input type="number" min="0" id="cB" placeholder="最高">`}<span class="faint">${unit}</span>
            <button type="button" class="sm primary" id="cOk">添加</button><button type="button" class="lk small" id="cX">取消</button></span>`
          : chip(false, `data-open="${k}"`, "自定义"));
    };
    const cities = [...new Set([...(f.cities || []), ...HOT_CITIES])];
    const sal = [8, 10, 15, 20, 30, 50], jm = +(o.meta?.salary_max || 0);
    if (jm && !sal.includes(jm)) sal.push(jm);
    if (f.salary_max && !sal.includes(f.salary_max)) sal.push(f.salary_max);
    const must = slot => S.crit.map((c, i) => [c, i]).filter(([c]) => c.type === "must" && slotOf(c) === slot);
    const mchips = slot => must(slot).map(([c, i]) => `<span class="ch on mu ${c.manual ? "man" : ""}" title="${c.manual ? "涉及个人特征：AI 看不到、不计分，需人工核对，并请确认有合法依据" : "AI 看简历判断，没写明的先放 B 档，问过候选人后可以在简历详情里点「满足」"}">${esc(c.text)}<a data-mdel="${i}" title="删除">✕</a></span>`).join("");
    const minp = (slot, ph, label = "添加") => S.open === "m-" + slot
      ? `<span class="cin"><input class="mIn" data-slot="${slot}" maxlength="60" placeholder="${ph}" style="width:240px"><button type="button" class="sm primary mAdd" data-slot="${slot}">添加</button><button type="button" class="lk small" id="cX">取消</button></span>`
      : chip(false, `data-open="m-${slot}"`, `${ic("plus")}${label}`);
    const row = (name, inner) => `<div class="hr"><div class="hl">${name}</div><div class="hc">${inner}</div></div>`;
    const AGE_P = [[null, 25], [null, 30], [null, 35], [null, 40], [null, 45], [20, 30], [25, 35], [30, 40]], ageCur = ranges(f.age);
    const ageOpts = [...AGE_P, ...ageCur.filter(r => !AGE_P.some(p => rKey2(p) === rKey2(r)))];
    return `<div class="card hard"><div class="card-h"><h2>硬性条件</h2></div>
      <p class="muted hnote">不满足的直接放 C 档，简历没写的只标出来。同一行可以多选，满足一个就行</p>
      ${row("学历", chip(!f.degree, `data-deg=""`, "不限") + ["大专", "本科", "硕士", "博士"].map(d => chip(f.degree === d, `data-deg="${d}"`, d === "博士" ? "博士" : d + "及以上")).join("")
        + `<label class="ck"><input type="checkbox" data-ck="fulltime" ${f.fulltime ? "checked" : ""}>仅统招</label><label class="ck"><input type="checkbox" data-ck="no_zsb" ${f.no_zsb ? "checked" : ""}>排除专升本</label>`
        + mchips("edu") + minp("edu", "例如：法学相关专业", "专业等"))}
      ${row("经验要求", rangeRow("years", "年", [[1, null], [3, null], [5, null], [10, null]]) + mchips("exp") + minp("exp", "例如：做过上市公司审计", "其他经验"))}
      ${row("城市", chip(!f.cities?.length, `data-clr="cities"`, "不限") + cities.map(c => chip(f.cities?.includes(c), `data-city="${esc(c)}"`, esc(c))).join("")
        + (S.open === "cities" ? `<span class="cin"><input id="cC" placeholder="城市名，多个用顿号隔开" style="width:190px"><button type="button" class="sm primary" id="cOk">添加</button><button type="button" class="lk small" id="cX">取消</button></span>`
          : chip(false, `data-open="cities"`, "更多")))}
      ${row("证书资格", mchips("cert") + minp("cert", "例如：法律职业资格证", "添加证书"))}
      ${must("other").length ? row("其他", mchips("other")) : ""}
      <div class="hsel">
        <select data-sel="age" class="${ageCur.length ? "on" : ""}"><option value="">年龄</option>${ageCur.length > 1 ? `<option value="__" selected>年龄 ${ageCur.map(r => rTxt(r, "岁")).join("、")}</option>` : ""}${ageOpts.map(r => `<option value="${rKey2(r)}" ${ageCur.length === 1 && rKey2(ageCur[0]) === rKey2(r) ? "selected" : ""}>${rTxt(r, "岁")}</option>`).join("")}</select>
        <select data-sel="gender" class="${f.gender ? "on" : ""}">${opt("", f.gender, "性别")}${opt("男", f.gender, "男")}${opt("女", f.gender, "女")}</select>
        <select data-sel="salary_max" class="${f.salary_max ? "on" : ""}">${opt("", f.salary_max, "期望薪资")}${sal.sort((a, b) => a - b).map(v => opt(v, f.salary_max, `不超过 ${v}k${v === jm ? "（JD 上限）" : ""}`)).join("")}</select>
        <select data-sel="tenure_min" class="${f.tenure_min ? "on" : ""}">${opt("", f.tenure_min, "跳槽频率")}${[1, 2, 3].map(v => opt(v, f.tenure_min, `平均每份工作不少于 ${v} 年`)).join("")}</select>
        <select data-sel="gap_max" class="${f.gap_max ? "on" : ""}">${opt("", f.gap_max, "职业断档")}${[3, 6, 12].map(v => opt(v, f.gap_max, `断档不超过 ${v === 12 ? "1 年" : v + " 个月"}`)).join("")}</select>
      </div>
      <div class="notice warn small" ${f.age?.length || f.gender ? "" : "hidden"} style="margin-top:14px">${FWARN}</div></div>`;
  };
  // 手填的硬性条件：能对上面选项的，直接选上，不重复加
  const addMust = (raw, slot) => {
    const t = raw.trim().replace(/[。；;，,]+$/, ""), n = t.replace(/\s+/g, "");
    if (!t) return;
    const f = S.f, Y = n.match(/^(?:学历)?(?:要求)?[:：]?(?:全日制|统招)?(大专|本科|硕士|博士)(?:及|或)?(?:以上)?(?:学历)?$/);
    const done = msg => { toast(msg, 3500); draw(); };
    if (Y) { f.degree = Y[1]; if (/全日制|统招/.test(n)) f.fulltime = true; return done(`已在「学历」里选上 ${Y[1]}及以上`); }
    let m = n.match(/^(?:年龄)?(\d{2})(?:周岁|岁)?[-–~至到](\d{2})(?:周岁|岁)$/) || n.match(/^(?:年龄)?(?:在)?(\d{2})(?:周岁|岁)(以下|以内|以上)$/);
    if (m) { const r = m[2] && /^\d+$/.test(m[2]) ? [+m[1], +m[2]] : m[2] === "以上" ? [+m[1], null] : [null, +m[1]];
      f.age = [...(f.age || []).filter(x => rKey2(x) !== rKey2(r)), r]; return done(`已在「年龄」里加上 ${rTxt(r, "岁")}`); }
    m = n.match(YRS_RE) || n.match(/^(?:工作)?经验(\d{1,2})年(?:及)?以上$/);
    if (m) { const r = [+m[1], null]; f.years = [...(f.years || []).filter(x => rKey2(x) !== rKey2(r)), r]; return done(`已在「经验要求」里加上 ${rTxt(r, "年")}`); }
    m = n.match(/^(?:限|仅限|只要)?(男|女)(?:性)?(?:优先)?$/);
    if (m) { f.gender = m[1]; return done(`已在「性别」里选上 ${m[1]}`); }
    const key = s => s.replace(/[\s，,。；;、：:（）()]/g, "");
    // 意思一样、只差几个字的也算重复：按相邻两字重合程度比
    const bi = x => { const k = key(x).replace(/[或和及与的]/g, ""), o = []; for (let i = 0; i < k.length - 1; i++) o.push(k.slice(i, i + 2)); return o; };
    const sim = (x, y) => { const a = bi(x), b = bi(y); if (!a.length || !b.length) return key(x) === key(y) ? 1 : 0; const bb = [...b]; let n = 0;
      a.forEach(g => { const j = bb.indexOf(g); if (j >= 0) { n++; bb.splice(j, 1); } }); return 2 * n / (a.length + b.length); };
    const dup = S.crit.find(c => c.text.trim() && (key(c.text).includes(key(t)) || key(t).includes(key(c.text)) || sim(c.text, t) >= 0.75));
    if (dup) return toast(`已经有了：「${dup.text}」（在${dup.type === "must" ? "硬性条件" : TYPES[dup.type]}里）`, 4000);
    S.crit.push({id: "", text: t.slice(0, 60), type: "must", weight: 1, rubric: {}, slot});
    S.open = null; draw(); $(`.mIn[data-slot="${slot}"]`, el)?.focus();
  };
  const bindHard = () => {
    const f = S.f, h = $(".hard", el);
    const toggle = (arr, v, eq = (a, b) => a === b) => arr.some(x => eq(x, v)) ? arr.filter(x => !eq(x, v)) : [...arr, v];
    const clean = k => { if (Array.isArray(f[k]) && !f[k].length) delete f[k]; };
    $$("[data-clr]", h).forEach(b => b.onclick = () => { delete f[b.dataset.clr]; if (b.dataset.clr === "years") delete f.grad; draw(); });
    $$("[data-rg]", h).forEach(b => b.onclick = () => { const k = b.dataset.rg, r = b.dataset.v.split("-").map(x => x === "" ? null : +x);
      f[k] = k === "years" ? (f.years?.some(x => rKey2(x) === rKey2(r)) ? [] : [r]) : toggle(f[k] || [], r, (a, c) => rKey2(a) === rKey2(c)); clean(k); draw(); });
    $$("[data-grad]", h).forEach(b => b.onclick = () => { f.grad = toggle(f.grad || [], b.dataset.grad); clean("grad"); draw(); });
    $$("[data-deg]", h).forEach(b => b.onclick = () => { if (b.dataset.deg) f.degree = b.dataset.deg; else delete f.degree; draw(); });
    $$("[data-ck]", h).forEach(b => b.onchange = () => { if (b.checked) f[b.dataset.ck] = true; else delete f[b.dataset.ck]; });
    $$("[data-city]", h).forEach(b => b.onclick = () => { f.cities = toggle(f.cities || [], b.dataset.city); clean("cities"); draw(); });
    $$("[data-sel]", h).forEach(s => s.onchange = () => { const k = s.dataset.sel;
      if (s.value === "__") return;
      if (!s.value) delete f[k]; else if (k === "age") f.age = [s.value.split("-").map(x => x === "" ? null : +x)]; else f[k] = k === "gender" ? s.value : +s.value; draw(); });
    $$("[data-open]", h).forEach(b => b.onclick = () => { S.open = b.dataset.open; draw(); ($("#cA", el) || $("#cC", el) || $(".mIn", el))?.focus(); });
    if ($("#cX", h)) $("#cX", h).onclick = () => { S.open = null; draw(); };
    const ok = () => {
      const k = S.open;
      if (k === "cities") { const cs = $("#cC", h).value.split(/[、,，/\s]+/).map(c => c.replace(/市$/, "")).filter(Boolean); if (cs.length) f.cities = [...new Set([...(f.cities || []), ...cs])]; }
      else { const a = $("#cA", h).value, b = $("#cB", h)?.value ?? "", r = [a === "" ? null : Math.round(+a), b === "" ? null : Math.round(+b)];
        if (k === "years") { if (r[0] == null) return toast("填至少几年"); f.years = [[r[0], null]]; S.open = null; return draw(); }
        if (r[0] == null && r[1] == null) return toast("填一个最低或最高");
        if (r[0] != null && r[1] != null && r[0] > r[1]) r.reverse();
        f[k] = [...(f[k] || []).filter(x => rKey2(x) !== rKey2(r)), r]; }
      S.open = null; draw();
    };
    if ($("#cOk", h)) { $("#cOk", h).onclick = ok; $$("#cA,#cB,#cC", h).forEach(x => x.onkeydown = e => { if (e.key === "Enter") ok(); }); }
    $$("[data-mdel]", h).forEach(a => a.onclick = () => { const i = +a.dataset.mdel, [gone] = S.crit.splice(i, 1); draw();
      toast(`已删除「${gone.text}」`, 4000, "撤销", () => { S.crit.splice(i, 0, gone); draw(); }); });
    $$(".mAdd", h).forEach(b => b.onclick = () => addMust($(`.mIn[data-slot="${b.dataset.slot}"]`, h).value, b.dataset.slot));
    $$(".mIn", h).forEach(x => x.onkeydown = e => { if (e.key === "Enter") addMust(x.value, x.dataset.slot); });
  };

  // ---------------- 评分依据
  const pt = (cls, v, i) => `<label class="pt"><input type="number" class="${cls}" data-i="${i}" min="0" max="100" value="${v ?? 0}">分</label>`;
  const rub = (c, i) => `<div class="rub" data-i="${i}" hidden>${["符合", "部分符合", "不符合"].map(k => `<label><span class="pill p-${k}">${k}</span>
    <textarea class="rb" data-i="${i}" data-k="${k}" placeholder="什么情况算${k}">${esc(c.rubric[k] || "")}</textarea></label>`).join("")}</div>`;
  const tySel = (c, i) => `<select class="ty" data-i="${i}" title="放到哪一组">${["must", "core", "bonus"].map(k => `<option value="${k}" ${k === c.type ? "selected" : ""}>${k === "must" ? "硬性条件" : TYPES[k]}</option>`).join("")}</select>`;
  const ipt = (seg, cls, x, i) => S.manual[seg] ? pt(cls, x.pts, i) : `<span class="ipt" data-${cls}="${i}">${x.pts ?? 0} 分</span>`;
  const crow = (c, i) => `<div class="ri"><div class="ri-m ${c.type === "core" && !c.manual ? "" : "n"}"><input class="ct" data-i="${i}" value="${esc(c.text)}" placeholder="例如：熟悉总账核算">${tySel(c, i)}
      ${c.type === "core" && !c.manual ? ipt("skill", "cp", c, i) : ""}<button class="lk tog small hov" data-i="${i}">判断标准</button><button class="iconb del hov" data-i="${i}" title="删除">${ic("trash")}</button></div>
    ${c.manual ? `<div class="faint small" style="margin-top:6px">涉及个人特征：AI 看不到、不计分，需人工核对，并请确认有合法依据</div>` : ""}${rub(c, i)}</div>`;
  const sec = (k, desc, inner, tools = "") => `<div class="card grp ${BK_C[k] || "g-bonus"}"><div class="grp-h"><span class="gtag">${k === "bonus" ? "优先考虑" : names()[k]}</span>
      <b class="gsum" data-g="${k}"></b><span class="grow"></span>${tools}</div><p class="faint small grp-d">${desc}</p>${inner}</div>`;
  const manBtn = k => `<button class="lk small" data-man="${k}">${S.manual[k] ? "完成" : "调整每项分数"}</button>`;
  const secOf = k => {
    const N = names(), rm = `<button class="lk small" data-rm="${k}">去掉这一项</button>`;
    if (k === "exp") return V2 ? sec(k, S.level === "campus" ? "看实习、项目、校园经历里有没有做过这些事：独立负责拿满分，做过拿 7 成，协助过拿 3 成多" : GRP.exp[2],
        `${S.tasks.map((t, i) => `<div class="ri"><div class="ri-m t"><input class="tt" data-i="${i}" value="${esc(t.text)}" placeholder="例如：员工入转调离手续办理">${ipt("exp", "tp", t, i)}
          <button class="iconb tdel hov" data-i="${i}" title="删除">${ic("trash")}</button></div></div>`).join("")}`,
        `${manBtn("exp")}<button class="ghost sm" id="addT">${ic("plus")}添加</button>`)
      : sec(k, "做过的工作和这个岗位是不是一回事，按实际做的事判断，不看职称", "");
    if (k === "skill") return sec(k, GRP.core[2], S.crit.map((c, i) => [c, i]).filter(([c]) => c.type === "core").map(([c, i]) => crow(c, i)).join(""),
      `${manBtn("skill")}<button class="ghost sm addC" data-t="core">${ic("plus")}添加</button>`);
    if (k === "ind") return sec(k, BK_D.ind, `<input id="ind" value="${esc(S.ind)}" placeholder="例如：互联网电商" style="width:100%">`, rm);
    return sec(k, BK_D[k], "", rm);
  };
  const score = () => {
    const N = names(), off = KS.filter(k => !S.on.has(k) && k !== "exp");
    return `<div class="card scard"><div class="sc-h"><h2>评分依据</h2><span class="grow"></span>
        ${V2 ? `<div class="lvls" role="radiogroup" aria-label="岗位级别">${Object.entries(LEVELS).map(([k, v]) => `<button type="button" class="${k === S.level ? "on" : ""}" data-lv="${k}">${v.replace("（社招）", "")}</button>`).join("")}</div>`
          : `<select id="fam">${Object.entries(FAMILIES).map(([k, v]) => opt(k, S.family, v[0])).join("")}</select>`}</div>
      <p class="muted">总分 100 分，AI 按下面几部分给简历打分。先按${V2 ? "岗位级别" : "岗位类型"}给了推荐分配，拖动分隔点就能调，一部分多了，相邻那部分就少，总分始终 100</p>
      <div class="sbar" id="sbar"></div>
      <div class="sadd">${off.map(k => k === "skill" ? "" : `<button type="button" class="ghost sm" data-add="${k}">${ic("plus")}${N[k]}</button>`).join("")}<span class="grow"></span><span id="stot"></span></div>
      <div class="tline"><span class="tl">分档</span><div class="tbar" id="tbar"></div></div>
      <p class="faint small" id="tleg"></p></div>
      ${act().map(secOf).join("")}
      ${!S.on.has("skill") ? `<div class="card grp g-skill"><div class="grp-h"><span class="gtag">技能要求</span><span class="grow"></span><button class="ghost sm addC" data-t="core">${ic("plus")}添加</button></div>
        <p class="faint small grp-d">还没有技能要求。加上后会从分数最多的部分分一些分过来</p></div>` : ""}
      ${sec("bonus", GRP.bonus[2], S.crit.map((c, i) => [c, i]).filter(([c]) => c.type === "bonus").map(([c, i]) => crow(c, i)).join("") || `<div class="faint small">还没有</div>`,
        `<button class="ghost sm addC" data-t="bonus">${ic("plus")}添加</button>`)}`;
  };
  const paint = () => {
    if (!el) return;
    const s = sums(), N = names(), a = act();
    let cum = 0;
    $("#sbar", el).innerHTML = a.map((k, i) => { const x = cum; cum += s[k];
      return `<div class="sg ${BK_C[k]}" style="left:${x}%;width:${s[k]}%" title="${N[k]} ${s[k]} 分"><span>${s[k] >= 12 ? `${N[k]} ` : ""}<b>${s[k]}</b></span></div>`
        + (i < a.length - 1 ? `<button type="button" class="hd" data-h="${i}" style="left:${cum}%" aria-label="${N[k]}和${N[a[i + 1]]}的分隔点"></button>` : ""); }).join("");
    const t = s.all === 100 ? "" : `<span class="danger-t small">合计 ${s.all} 分，${s.all > 100 ? `多了 ${s.all - 100}` : `还差 ${100 - s.all}`} 分</span>`;
    $("#stot", el).innerHTML = t;
    const A = S.ln.a, B = S.ln.b;
    $("#tbar", el).innerHTML = `<div class="tz C" style="left:0;width:${B}%"><span>C</span></div><div class="tz B" style="left:${B}%;width:${A - B}%"><span>B</span></div>
      <div class="tz A" style="left:${A}%;width:${100 - A}%"><span>A</span></div>
      <button type="button" class="hd t" data-t="b" style="left:${B}%" aria-label="B 档线"><em>${B}</em></button><button type="button" class="hd t" data-t="a" style="left:${A}%" aria-label="A 档线"><em>${A}</em></button>`;
    $("#tleg", el).textContent = `A 档：${A} 分以上，主要工作做过一半以上　B 档：${B}–${A} 分，或分数够 A 但有硬性条件简历没写明　C 档：不到 ${B} 分，或硬性条件不满足（不论分数）`;
    $$(".gsum", el).forEach(x => { const g = x.dataset.g; x.textContent = g === "bonus" ? "不占分" : `${s[g]} 分`; });
    $$("[data-tp]", el).forEach(x => x.textContent = `${S.tasks[+x.dataset.tp].pts ?? 0} 分`);
    $$("[data-cp]", el).forEach(x => x.textContent = `${S.crit[+x.dataset.cp].pts ?? 0} 分`);
    $$(".tp,.cp", el).forEach(x => { if (x !== document.activeElement) x.value = (x.classList.contains("tp") ? S.tasks : S.crit)[+x.dataset.i].pts ?? 0; });
    bindDrag();
    o.onChange?.();
  };
  // 拖动：分隔点只改左右两块；档位线 B < A
  const hkey = h => h.dataset.h != null ? "h" + h.dataset.h : "t" + h.dataset.t;
  const drag = (h, track, move) => {
    // 拖动时每动一下都会重画长条（圆点元素会换掉），所以移动和松开都挂在 window 上
    h.onpointerdown = e => { e.preventDefault(); S.drag = hkey(h); h.classList.add("on");
      const r = track.getBoundingClientRect(), mv = ev => { ev.preventDefault(); move(Math.round((ev.clientX - r.left) / r.width * 100)); paint(); };
      const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); S.drag = null; paint(); };
      addEventListener("pointermove", mv); addEventListener("pointerup", up); addEventListener("pointercancel", up); };
    h.onkeydown = e => { const d = {ArrowLeft: -1, ArrowRight: 1, ArrowDown: -1, ArrowUp: 1}[e.key]; if (!d) return; e.preventDefault();
      move(+h.style.left.replace("%", "") + d); paint(); $(`[data-${h.dataset.h != null ? "h" : "t"}="${h.dataset.h ?? h.dataset.t}"]`, el)?.focus(); };
  };
  const bindDrag = () => {
    const a = act();
    $$(".hd", el).forEach(x => x.classList.toggle("on", hkey(x) === S.drag));
    $$("#sbar .hd", el).forEach(h => drag(h, $("#sbar", el), x => {
      const i = +h.dataset.h, s = sums(), st = a.slice(0, i).reduce((t, k) => t + s[k], 0), en = st + s[a[i]] + s[a[i + 1]];
      const pos = Math.max(st + 1, Math.min(en - 1, x)); assign(a[i], pos - st); assign(a[i + 1], en - pos); }));
    $$("#tbar .hd", el).forEach(h => drag(h, $("#tbar", el), x => {
      if (h.dataset.t === "b") S.ln.b = Math.max(1, Math.min(S.ln.a - 1, x)); else S.ln.a = Math.max(S.ln.b + 1, Math.min(100, x)); }));
  };
  const recB = lv => {
    const B = V2 ? {...LEVEL_B[lv]} : (([, e, a, s]) => ({exp: e, ach: a, skill: s}))(FAMILIES[lv] || FAMILIES.general);
    if (V2 && !S.ind.trim()) { B.exp += B.ind; B.ind = 0; }
    if (!core().length) { B.exp += B.skill; B.skill = 0; }
    return Object.fromEntries(split(100, KS.map(k => B[k])).map((v, i) => [KS[i], v]));
  };
  const setLevel = lv => {
    const old = JSON.stringify({tasks: S.tasks, crit: S.crit, b: S.b, on: [...S.on], level: S.level, family: S.family});
    const nb = recB(lv);
    if (V2) S.level = lv; else S.family = lv;
    S.on = new Set(KS.filter(k => nb[k] > 0 || k === "exp"));
    KS.forEach(k => assign(k, nb[k] || 0));
    draw();
    toast(`已换成「${V2 ? LEVELS[lv] : FAMILIES[lv][0]}」的推荐分配`, 5000, "撤销", () => { const x = JSON.parse(old);
      Object.assign(S, {tasks: x.tasks, crit: x.crit, b: x.b, on: new Set(x.on), level: x.level, family: x.family}); draw(); });
  };
  const bindScore = () => {
    const sc = el;
    $$("[data-lv]", sc).forEach(b => b.onclick = () => { if (b.dataset.lv !== S.level) setLevel(b.dataset.lv); });
    if ($("#fam", sc)) $("#fam", sc).onchange = e => setLevel(e.target.value);
    $$("[data-add]", sc).forEach(b => b.onclick = () => { addSeg(b.dataset.add); draw(); if (b.dataset.add === "ind") $("#ind", el)?.focus(); });
    $$("[data-rm]", sc).forEach(b => b.onclick = () => { const k = b.dataset.rm; dropSeg(k); draw(); toast(`已去掉「${names()[k]}」，分数给了相邻的部分`, 3500); });
    $$("[data-man]", sc).forEach(b => b.onclick = () => { S.manual[b.dataset.man] = !S.manual[b.dataset.man]; draw(); });
    // 手动改某一项：这一块的总分跟着变，相邻那块反向变
    const itemEdit = (seg, xs) => x => { const before = val(seg), it = xs()[+x.dataset.i]; it.pts = Math.max(0, Math.round(+x.value || 0));
      const a = act(), i = a.indexOf(seg), nb = a[i + 1] || a[i - 1], d = val(seg) - before;
      if (nb) { const rest = val(nb) - d; if (rest < 0) { it.pts += rest; assign(nb, 0); } else assign(nb, rest); } paint(); };
    $$(".tp", sc).forEach(x => x.oninput = () => itemEdit("exp", () => S.tasks)(x));
    $$(".cp", sc).forEach(x => x.oninput = () => itemEdit("skill", () => S.crit)(x));
    $$(".ct", sc).forEach(x => x.oninput = () => S.crit[+x.dataset.i].text = x.value);
    $$(".tt", sc).forEach(x => x.oninput = () => S.tasks[+x.dataset.i].text = x.value);
    $$(".rb", sc).forEach(x => x.oninput = () => { const c = S.crit[+x.dataset.i]; if (x.value.trim()) c.rubric[x.dataset.k] = x.value; else delete c.rubric[x.dataset.k]; });
    $$(".tog", sc).forEach(x => x.onclick = () => { const r = $(`.rub[data-i="${x.dataset.i}"]`, el); r.hidden = !r.hidden; x.classList.toggle("on", !r.hidden); });
    const regroup = fn => { const t = val("skill"); fn(); const c = core();
      if (c.length && !S.on.has("skill")) addSeg("skill"); else if (!c.length && S.on.has("skill")) { S.b.skill = t; dropSeg("skill"); } else if (c.length) re(c, t); draw(); };
    $$(".ty", sc).forEach(x => x.onchange = () => regroup(() => { const c = S.crit[+x.dataset.i]; c.type = x.value; c.weight = c.weight || 2;
      if (x.value === "core") c.pts = Math.round(val("skill") / Math.max(1, core().length)) || 1; }));
    $$(".del", sc).forEach(x => x.onclick = () => { const i = +x.dataset.i; let gone;
      regroup(() => { [gone] = S.crit.splice(i, 1); });
      toast(`已删除「${gone.text || "空的一条"}」`, 4000, "撤销", () => regroup(() => S.crit.splice(i, 0, gone))); });
    $$(".tdel", sc).forEach(x => x.onclick = () => { if (S.tasks.length <= 1) return toast(`至少保留一项${names().exp}`);
      const i = +x.dataset.i, t = val("exp"), [gone] = S.tasks.splice(i, 1); re(S.tasks, t); draw();
      toast(`已删除「${gone.text || "空的一条"}」`, 4000, "撤销", () => { S.tasks.splice(i, 0, gone); re(S.tasks, t); draw(); }); });
    $$(".addC", sc).forEach(x => x.onclick = () => {
      const t = x.dataset.t;
      if (t === "core") regroup(() => { const c = core(); S.crit.push({id: "", text: "", type: "core", weight: 2, rubric: {}, pts: c.length ? Math.round(val("skill") / c.length) : 1}); });
      else { S.crit.push({id: "", text: "", type: t, weight: 1, rubric: {}}); draw(); }
      $$(".ct", el).filter(e => S.crit[+e.dataset.i].type === t).pop()?.focus(); });
    if ($("#addT", sc)) $("#addT", sc).onclick = () => { addItem(S.tasks, {id: "", text: "", weight: 2}, "exp"); draw(); $$(".tt", el).pop().focus(); };
    $$("#role", sc).forEach(x => x.oninput = e => S.role = e.target.value);
    if ($("#ind", sc)) $("#ind", sc).oninput = e => S.ind = e.target.value;
  };
  const draw = () => {
    if (!el) return;
    const y = window.scrollY, ae = document.activeElement?.id;
    el.innerHTML = hard() + score();
    bindHard(); bindScore(); paint();
    window.scrollTo(0, y); if (ae && $("#" + ae, el)) $("#" + ae, el).focus();
  };
  const sig0 = JSON.stringify(body());
  return {S, body, problems, changed: () => JSON.stringify(body()) !== sig0, mount(x) { el = x; draw(); }};
}

async function critPage(id) {
  const job = await api(`/api/jobs/${id}`), p = job.std || job.profile, m = job.meta || {};
  setTop(job.title, {nav: "jobs", back: "#/jobs", tabs: jobTabs(id, "crit")});
  const E = stdEditor(p, {meta: m});
  $("#view").innerHTML = `<div class="page">
    ${m.jd_pending ? `<div class="notice warn row"><span class="grow">JD 改过了，岗位要求还没同步</span><button class="sm primary" id="sync">同步到岗位要求</button></div>` : ""}
    ${job.stale ? `<div class="notice warn row"><span class="grow">有 ${job.stale} 份简历是按旧的岗位要求判断的，分档可能不准</span><button class="sm" id="rescreen2">重新判断这些简历</button></div>` : ""}
    ${(job.gaps || []).map(g => `<div class="notice warn">「${esc(g.text)}」在 ${g.total} 份简历里有 ${g.n} 份没写明或待确认，这些人都进不了 A 档。如果这条不是非有不可，建议改成加分项，或者面试时再问</div>`).join("")}
    <div id="ed"></div>
    ${p.ignored?.length ? `<div class="notice">JD 里的特殊要求：${p.ignored.map(esc).join("、")}。AI 看不到这些信息，不计分。需要的话在上面「硬性条件」里设置，并先确认有合法依据</div>` : ""}
    ${p.questions?.length ? `<div class="notice">建议和用人部门确认：${p.questions.map(esc).join("；")}</div>` : ""}
    <details class="card"><summary style="cursor:pointer"><b>JD 原文</b>　<a class="lk small" href="#/job/${id}/info">去修改</a></summary><div class="muted" style="white-space:pre-wrap;margin-top:16px">${esc(job.jd)}</div></details>
    <div class="savebar"><span class="grow"></span><button id="rescreen">按当前要求重新判断全部简历</button><button class="primary" id="saveC">保存</button></div></div>`;
  E.mount($("#ed"));
  if ($("#sync")) $("#sync").onclick = () => syncJd(id);
  $("#saveC").onclick = async () => {
    const bad = E.problems();
    if (bad.length) return toast(bad[0], 5000);
    if (!E.changed()) return toast("没有改动");
    try {
      const r = await api(`/api/jobs/${id}/standard`, {method: "PUT", body: E.body()});
      if (r.changed === "points") toast(r.reassessed ? `已按新设置重新分档 ${r.reassessed} 份（不扣点）` : "已保存", 4500);
      else toast(r.rescreening ? `岗位要求已保存，正在按新要求重新判断 ${r.rescreening} 份简历（每份 ${PRICE.screen} 点）` : "岗位要求已保存", 8000,
        r.rescreening ? "查看进度" : "", r.rescreening ? () => location.hash = `#/resumes?job=${id}` : null);
      route();
    } catch (e) { toast(e.message, 5000); }
  };
  if ($("#rescreen2")) $("#rescreen2").onclick = () => rescreenModal(id, job.stale, true);
  $("#rescreen").onclick = async () => rescreenModal(id, (await api(`/api/jobs/${id}/results`)).resumes.length);
  if (qs().sync && m.jd_pending) syncJd(id);
}

// ------------------------------------------------------------------ 简历库 / 人才库
let LIB = null, SEL = new Set(), ORDER = [];
async function libPage(p) {
  const talent = p.talent, stage = talent ? (talent === "rejected" ? "rejected" : "interview") : (STAGES[p.stage] ? p.stage : "screen");
  LIB = {p, talent, stage, base: talent ? "#/talent" : "#/resumes"};
  SEL.clear();
  if (p.tab === "inbox") return inboxPage();
  await loadLib();
  const d = LIB.d, jobT = d.jobs.find(j => j.id === p.job)?.title;
  if (talent) setTop("人才库", {nav: "talent", tabs: [["interview", "已入选"], ["rejected", "未入选"]].map(([k, v]) =>
    `<a href="${hashOf("#/talent", {talent: k, job: p.job || ""})}" class="${k === stage ? "on" : ""}">${v}<span class="n" data-sk="${k}">${d.stages[k]}</span></a>`).join("")});
  else setTop("简历库", {nav: "resumes", tabs: p.job ? `<a href="#/job/${p.job}/crit" class="tabx">${ic("left")}这个职位的岗位要求</a>` : ""});
  const link = o => hashOf(LIB.base, {...(talent ? {talent} : {stage}), job: p.job || "", q: p.q || "", x: p.x || "", ...o});
  $("#view").innerHTML = `<div class="lib">
    <aside class="jpanel"><input id="jf" placeholder="筛选职位">
      <a href="${hashOf(LIB.base, talent ? {talent} : {stage})}" class="${p.job ? "" : "on"}"><span>全部职位</span></a>
      ${talent ? "" : `<a href="#/resumes?tab=inbox" title="邮箱收到、没认出职位的简历"><span>待分配</span><span class="faint small">${SET.todo?.inbox || 0}</span></a>`}
      <div id="jl">${d.jobs.map(j => `<a href="${hashOf(LIB.base, {...(talent ? {talent} : {stage}), job: j.id})}" class="${j.id === p.job ? "on" : ""}" data-t="${esc(j.title)}"><span>${esc(j.title)}</span></a>`).join("")}</div></aside>
    <section class="lmain">
      ${talent ? "" : `<nav class="stages">${Object.entries(STAGES).map(([k, v]) => `<a href="${hashOf("#/resumes", {stage: k, job: p.job || "", q: p.q || ""})}" class="${k === stage ? "on" : ""}"><b data-sk="${k}">${d.stages[k]}</b>${v}</a>`).join("")}
        ${p.job ? `<span class="grow"></span><button class="sm" style="align-self:center" id="upHere">${ic("upload")}上传简历</button>` : ""}</nav>`}
      ${!talent && SET.todo?.inbox ? `<div class="inb"><span>邮箱收到 ${SET.todo.inbox} 份简历，没认出是哪个职位</span><a href="#/resumes?tab=inbox">去分配</a></div>` : ""}
      <div class="ltool" id="ltool"></div>
      <div class="xbar" id="xbar"></div>
      <div class="rlist" id="rlist"></div>
    </section></div>`;
  $("#jf").oninput = e => $$("#jl a").forEach(a => a.hidden = !a.dataset.t.includes(e.target.value.trim()));
  if ($("#upHere")) $("#upHere").onclick = () => pickUpload(p.job);
  LIB.link = link;
  drawLib();
  if (p.open) openResume(p.open);
}
async function loadLib() {
  const p = LIB.p;
  LIB.d = await api("/api/library?" + new URLSearchParams({stage: LIB.stage, job: p.job || "", q: p.q || "", channel: p.channel || "",
    tier: p.tier || "", f: p.f || "", x: p.x || "", sort: p.sort || (LIB.stage === "screen" ? "score" : "time")}));
}
function drawLib() {
  const {d, p, stage, link} = LIB;
  const fc = d.facets, cur = p.tier || p.f || "all";
  $$("[data-sk]").forEach(x => { if (d.stages[x.dataset.sk] != null) x.textContent = d.stages[x.dataset.sk]; });
  const F = stage === "screen" ? [["all", "全部", fc.all], ["unseen", "未查看", fc.unseen], ["A", "A 档", fc.A], ["B", "B 档", fc.B], ["C", "C 档", fc.C], ["todo", "初筛中 / 失败", fc.todo]]
    : stage === "hm" ? [["all", "全部", fc.all], ["wait", "等待反馈", fc.wait], ["back", "已反馈", fc.back]] : [["all", "全部", fc.all]];
  $("#ltool").innerHTML = SEL.size ? `<div class="batch"><b>已选 ${SEL.size} 位</b>${actBtns(stage, true)}<a class="btn sm" href="/api/library/export.xlsx?${new URLSearchParams({stage, ids: [...SEL].join(",")})}">${ic("download")}导出选中</a><span class="grow"></span><button class="ghost sm" id="selX">取消选择</button></div>`
    : `${F.map(([k, v, n]) => `<a class="flt ${k === cur ? "on" : ""}" href="${link("ABC".includes(k) && k.length === 1 ? {tier: k} : k === "all" ? {} : {f: k})}">${v} <span class="faint">${n}</span></a>`).join("")}
      <span class="grow"></span>${p.q ? `<span class="chip">搜索「${esc(p.q)}」 <a href="${link({q: ""})}">✕</a></span>` : ""}
      <select id="sort" aria-label="排序"><option value="score">按初筛结果</option><option value="time">按时间</option></select>
      <a class="btn sm" id="libExp" title="按当前筛选导出，含注意要点、特殊经历要问的、面试追问" href="/api/library/export.xlsx?${new URLSearchParams({stage, job: p.job || "", q: p.q || "", channel: p.channel || "", tier: p.tier || "", f: p.f || "", x: p.x || "", sort: p.sort || (stage === "screen" ? "score" : "time")})}">${ic("download")}一键导出</a>`;
  drawX();
  if ($("#sort")) { $("#sort").value = p.sort || (stage === "screen" ? "score" : "time"); $("#sort").onchange = e => location.hash = link({sort: e.target.value, tier: p.tier || "", f: p.f || ""}); }
  if ($("#selX")) $("#selX").onclick = () => { SEL.clear(); drawLib(); };
  bindActs($("#ltool"), () => [...SEL]);
  const items = d.items;
  ORDER = items.filter(done).map(r => r.id);
  const first = !items.length && !p.job && !p.q && !p.channel && stage === "screen" && !LIB.talent && !d.facets.all;
  $("#rlist").innerHTML = first ? `<div class="guide">${ic("people")}<h2>还没有简历</h2><p>两种方式把简历放进来，放进来后 AI 自动初筛、排好序</p>
      ${d.jobs.length ? "" : `<p class="small" style="margin-top:6px">还没有职位，先 <a class="lk" href="#/new/jd">建一个职位</a>，简历才知道按什么标准比对</p>`}
      <div class="gcards"><a class="gcard" href="javascript:;" id="emUp">${ic("upload")}<b>上传简历</b><span>从电脑或手机选 PDF、Word、图片，可一次选多份</span></a>
        <a class="gcard" href="#/settings/mail">${ic("mail")}<b>绑定邮箱</b><span>招聘网站转到邮箱的简历自动收进来，并归到对应职位</span></a></div></div>`
    : items.length ? items.map(card).join("") :
    `<div class="empty">${ic("people")}${p.job || stage !== "screen" ? "这里还没有候选人" : "还没有简历"}${!p.job && stage === "screen" && !LIB.talent ? `<div><button class="primary" id="emUp">${ic("upload")}上传简历</button></div>` : ""}</div>`;
  if ($("#emUp")) $("#emUp").onclick = () => pickUpload();
  $$("#rlist .rc").forEach(el => {
    const id = el.dataset.id;
    $("input", el).onclick = e => { e.stopPropagation(); e.target.checked ? SEL.add(id) : SEL.delete(id); drawLib(); };
    el.onclick = e => { if (!e.target.closest("button,a,input")) openResume(id); };
    bindActs(el, () => [id]);
  });
  clearInterval(TIMER);
  if (items.some(r => ["pending", "screening"].includes(r.status))) TIMER = setInterval(async () => {
    if (!$("#rlist")) return clearInterval(TIMER);
    await loadLib(); if (!SEL.size && $("#drawer").hidden) drawLib();
  }, 3000);
}
// 列表上方的筛选（像 Excel 表头筛选）：只按已有数据过滤，不调用模型。可以存成常用筛选
const XF = [
  ["score", "分数", [["70-100", "70 分以上"], ["40-69", "40–69 分"], ["0-39", "40 分以下"]], 1],
  ["degree", "学历", [["大专", "大专及以上"], ["本科", "本科及以上"], ["硕士", "硕士及以上"], ["博士", "博士"]]],
  ["years", "工作年限", [["0-1", "1 年以内"], ["1-3", "1–3 年"], ["3-5", "3–5 年"], ["5-10", "5–10 年"], ["10-", "10 年以上"]], 1],
  ["age", "年龄", [["-25", "25 岁以下"], ["25-30", "25–30 岁"], ["30-35", "30–35 岁"], ["35-40", "35–40 岁"], ["40-", "40 岁以上"]], 1],
  ["gender", "性别", [["男", "男"], ["女", "女"]]],
  ["days", "收到时间", [["1", "今天"], ["3", "3 天内"], ["7", "7 天内"], ["30", "30 天内"]]]];
const xOf = p => { try { const x = JSON.parse(p.x || "{}"); return x && typeof x === "object" ? x : {}; } catch { return {}; } };
const rKey = r => Array.isArray(r) ? `${r[0] ?? ""}-${r[1] ?? ""}` : String(r ?? "");
const XSAVE = "jp_saved_filters";
const savedX = () => { try { return JSON.parse(localStorage.getItem(XSAVE) || "[]"); } catch { return []; } };
function drawX() {
  const {p, link} = LIB, x = xOf(p), el = $("#xbar");
  if (!el) return;
  const go = nx => location.hash = link({x: Object.keys(nx).length ? JSON.stringify(nx) : "", tier: p.tier || "", f: p.f || "", sort: p.sort || ""});
  const n = Object.keys(x).length, sv = savedX();
  el.innerHTML = `${XF.map(([k, name, os]) => `<select class="xs ${x[k] != null ? "on" : ""}" data-k="${k}" aria-label="${name}"><option value="">${name}</option>
      ${os.map(([v, t]) => `<option value="${v}" ${rKey(x[k]) === v ? "selected" : ""}>${t}</option>`).join("")}</select>`).join("")}
    <input class="xs xc ${x.cities ? "on" : ""}" id="xcity" placeholder="城市" value="${esc((x.cities || []).join("、"))}">
    ${n ? `<span class="faint small">筛出 ${LIB.d.total} 人</span><button class="lk small" id="xsave">存为常用</button><button class="lk small" id="xclr">清除</button>` : ""}
    ${sv.length ? `<span class="grow"></span><span class="faint small">常用：</span>${sv.map((s, i) => `<span class="chip xsv ${JSON.stringify(s.x) === JSON.stringify(x) ? "dark" : ""}" data-i="${i}">${esc(s.name)} <a data-d="${i}" title="删除">✕</a></span>`).join("")}` : ""}`;
  $$(".xs[data-k]", el).forEach(s => s.onchange = () => {
    const k = s.dataset.k, v = s.value, nx = {...x}, rg = XF.find(f => f[0] === k)[3];
    if (!v) delete nx[k]; else nx[k] = rg ? v.split("-").map(a => a === "" ? null : +a) : v;
    go(nx);
  });
  $("#xcity").onchange = e => { const cs = e.target.value.split(/[、,，/\s]+/).map(c => c.replace(/市$/, "")).filter(Boolean), nx = {...x};
    if (cs.length) nx.cities = cs; else delete nx.cities; go(nx); };
  if ($("#xclr")) $("#xclr").onclick = () => go({});
  if ($("#xsave")) $("#xsave").onclick = () => {
    openModal(`<h2>存为常用筛选</h2><label class="fi" style="margin:16px 0"><span>名字</span><input id="xsn" maxlength="20" placeholder="例如：本科 3–5 年 深圳"></label>
      <div class="mfoot"><button data-x>取消</button><button class="primary" id="xsGo">保存</button></div>`);
    $("#xsn").focus();
    $("#xsGo").onclick = () => { const nm = $("#xsn").value.trim(); if (!nm) return toast("起个名字");
      localStorage.setItem(XSAVE, JSON.stringify([...savedX().filter(s => s.name !== nm), {name: nm, x}].slice(-12))); closeModal(); drawX(); toast("已保存，下次点一下就能用"); };
  };
  $$(".xsv", el).forEach(c => c.onclick = e => {
    const i = +c.dataset.i;
    if (e.target.dataset.d != null) { localStorage.setItem(XSAVE, JSON.stringify(savedX().filter((_, j) => j !== i))); return drawX(); }
    go(savedX()[i].x);
  });
}
function infoLine(i) {
  return [i.gender, i.age ? `${i.age}岁` : "", i.years != null && i.years !== "" ? `${i.years}年经验` : "", i.degree, i.city].filter(Boolean).join(" · ");
}
function card(r) {
  const i = r.info || {}, a = r.assessment || {}, ok = done(r);
  const ch = LIB.d.channels[r.channel] || (r.source === "mail" ? "邮箱" : "手动上传");
  // 档位被压下来的原因（分数可能很高）：硬性条件没达到 / 待核实 / 同类经历断档等，都在卡片上写明
  const capWhy = /^(同类工作 \d{4} 年就结束|技能要求一半以上没有依据|经验年限待确认)/.test(a.why || "") ? whyText(a.why) : "";
  const tags = [...(a.must_fail || []).map(t => ["no", `硬性条件没达到：${t}`]), ...(a.must_unknown || []).map(t => ["warn", `硬性条件简历没写：${t}`]),
    ...(a.must_verify || []).map(t => ["warn", `硬性条件待核实：${t}`]), ...(capWhy ? [["warn", `降为 ${a.tier} 档：${capWhy}`]] : []),
    ...(a.filter_fail || []).map(t => ["no", `不符合：${t}`]), ...(a.filter_unknown || []).map(t => ["warn", `${/建议确认/.test(t) ? "待确认" : "简历没写"}：${t}`]),
    ...(r.hm_verdict ? [[r.hm_verdict === "reject" ? "no" : "", `用人部门：${HM[r.hm_verdict]}${r.hm_note ? "，" + r.hm_note : ""}`]] : []),
    ...(r.reject_reason ? [["", r.reject_reason]] : []), ...(r.stale ? [["warn", "标准已更新，未重新判断"]] : []), ...(r.note ? [["", `备注：${r.note}`]] : [])];
  return `<div class="rc" data-id="${r.id}"><input type="checkbox" ${SEL.has(r.id) ? "checked" : ""} aria-label="选择">
    <div><div class="rc-top"><span>${esc(r.job_title)}</span><span>${esc(ch)}</span><span>${when(r.created)}</span></div>
      <div class="rc-name">${ok && !r.seen ? `<i class="dot" title="未查看"></i>` : ""}<b>${esc(nameOf(r))}</b><span>${esc(infoLine(i))}</span></div>
      ${i.company || i.title ? `<div class="rc-l">${ic("building")}<span>${esc([i.company, i.title].filter(Boolean).join(" · "))}</span><span class="faint">${esc(i.work_time || "")}</span></div>` : ""}
      ${i.school ? `<div class="rc-l">${ic("school")}<span>${esc([i.school, i.major, i.degree].filter(Boolean).join(" · "))}</span><span class="faint">${esc(i.edu_time || "")}</span></div>` : ""}
      ${tags.length ? `<div class="tags">${tags.map(([c, t]) => `<span class="tag ${c}" title="${esc(t)}">${esc(t)}</span>`).join("")}</div>` : ""}</div>
    <div class="rc-r">${ok ? `<div class="sc" title="分数＝和岗位的匹配程度；档位＝能不能直接约（A 直接约，B 先电话确认，C 不建议）。分数过线但有硬性条件没达到或待核实，会降档，原因见左侧标签"><span class="tier ${a.tier}">${a.tier}</span>${a.total != null ? `<b>${Math.round(a.total * 100)}</b>` : ""}<span class="faint small">${esc(whyText(a.why || ""))}</span></div>
      <div class="sum">${esc(r.summary || "")}</div>`
      : r.status === "failed" ? `<span class="danger-t">无法读取</span><div class="sum">${esc(r.error || "")}</div>` : `<span class="faint">初筛中……</span>`}</div>
    <div class="rc-act">${actBtns(r.stage || "screen", false, r)}</div></div>`;
}
// 每个阶段能做的事：推进到下一步 = 进面试库
function actBtns(stage, batch, r) {
  const sm = "sm";
  if (stage === "rejected") return `<button class="${sm}" data-a="screen">恢复到初筛</button>`;
  const b = [];
  if (stage !== "interview") b.push(`<button class="${sm} primary" data-a="interview">推进到面试库</button>`);
  if (stage === "screen") b.push(`<button class="${sm}" data-a="share">推荐给用人部门</button>`);
  if (stage === "interview") b.push(`<button class="${sm}" data-a="screen">退回初筛</button>`);
  b.push(`<button class="${sm}" data-a="talk" title="生成去招聘平台沟通的话术">沟通话术</button>`);
  b.push(`<button class="${sm} ghost red" data-a="reject">淘汰</button>`);
  return b.join("");
}
function bindActs(el, ids, after) {
  $$("[data-a]", el).forEach(b => {
    if (b.closest(".rc") && b.closest(".rc") !== el && el.id !== "drawer") return;
    b.onclick = e => { e.stopPropagation(); doAct(b.dataset.a, ids(), after); };
  });
}
async function doAct(a, ids, after) {
  if (!ids.length) return;
  const fin = after || (async () => { SEL.clear(); await loadLib(); drawLib(); refreshBadges(); });
  if (a === "reject") return rejectModal(ids, fin);
  if (a === "talk") {
    const rows = LIB?.d?.items.filter(r => ids.includes(r.id)) || (CUR && ids.includes(CUR.id) ? [CUR] : []);
    const jobs = [...new Set(rows.map(r => r.job_id))];
    if (jobs.length > 1) return toast("一次只能生成同一个职位的话术");
    return talkModal(jobs[0] || CUR?.job_id, ids);
  }
  if (a === "share") {
    const rows = LIB?.d?.items.filter(r => ids.includes(r.id)) || [];
    const jobs = [...new Set(rows.map(r => r.job_id))];
    if (jobs.length > 1) return toast("一次只能推荐同一个职位的候选人");
    if (rows.some(r => !done(r))) return toast("还没完成初筛的简历不能推荐");
    return shareModal(jobs[0] || CUR?.job_id, ids, fin);
  }
  try {
    await api("/api/stage", {method: "POST", body: {ids, stage: a}});
    toast(a === "interview" ? `已推进到面试库 ${ids.length} 位` : `已移回初筛 ${ids.length} 位`);
    await fin();
  } catch (e) { toast(e.message, 5000); }
}
// 沟通话术：复制到招聘平台发给候选人；不代发
async function talkModal(jobId, ids) {
  let d;
  try { d = await api(`/api/jobs/${jobId}/outreach`, {method: "POST", body: {ids}}); } catch (e) { return toast(e.message, 5000); }
  if (!d.items.length) return toast("选中的简历还没有初筛结果");
  const one = x => `<div class="tk"><div class="row"><b>${esc(x.name)}</b><span class="tier ${x.tier}">${x.tier}</span><span class="faint small">${esc(x.channel)}</span><span class="grow"></span>
      <button class="sm cp" data-i="${x.id}">${ic("copy")}复制话术</button></div>
    <textarea class="tmsg" data-i="${x.id}" rows="7">${esc(x.msg)}</textarea>
    <div class="ttips"><b class="small">沟通提示（只给你看）</b>${x.tips.map(t => `<div class="small">· ${esc(t)}</div>`).join("")}</div>
    ${(x.interview || []).concat(x.special || []).some(q => q.q) ? `<details class="ttips"><summary class="small" style="cursor:pointer"><b>面试追问（只给你看）</b></summary>
      ${(x.interview || []).concat(x.special || []).filter(q => q.q).map((q, i) => `<div class="small" style="margin-top:6px"><b>${i + 1}. ${esc(q.q)}</b>
        ${(q.follow || []).map(f => `<div class="faint">　追问：${esc(f)}</div>`).join("")}${q.why ? `<div class="faint">　（${esc(q.why)}）</div>` : ""}</div>`).join("")}</details>` : ""}</div>`;
  openModal(`<h2>沟通话术 · ${d.items.length} 位</h2>
    <p class="muted small">复制后到 BOSS、智联等招聘平台上发给候选人。鉴聘不会替你发消息，也不需要你的平台账号。问题按每个人的情况生成：简历没写明的必须条件、没写的主要工作、城市、薪资、求职意向。下面还有给你用的面试追问。</p>
    <details class="tpl"><summary class="lk small">修改这个职位的话术模板</summary>
      <p class="faint small">可用的占位：${d.fields.map(f => `{${f}}`).join(" ")}。「亮点」按候选人做过的主要工作自动填，「问题」按这个人缺什么自动生成（已含简历没写明的必须满足项）</p>
      <textarea id="tpl" rows="7">${esc(d.tpl)}</textarea><div class="row"><button class="sm" id="tplSave">保存并重新生成</button><button class="ghost sm" id="tplReset">恢复默认</button></div></details>
    <div class="tks">${d.items.map(one).join("")}</div>
    <div class="mfoot"><a class="btn" href="/api/jobs/${jobId}/outreach.xlsx?ids=${ids.join(",")}">${ic("download")}导出 Excel（含面试追问和记录栏）</a><button class="primary" data-x>完成</button></div>`, true);
  $$("#modal .cp").forEach(b => b.onclick = async () => {
    const t = $(`#modal .tmsg[data-i="${b.dataset.i}"]`).value;
    try { await navigator.clipboard.writeText(t); } catch (e) { const x = $(`#modal .tmsg[data-i="${b.dataset.i}"]`); x.select(); document.execCommand("copy"); }
    b.innerHTML = `${ic("check")}已复制`; setTimeout(() => b.innerHTML = `${ic("copy")}复制话术`, 1800);
  });
  const save = async t => { await api(`/api/jobs/${jobId}/outreach_tpl`, {method: "PUT", body: {tpl: t}}); talkModal(jobId, ids); };
  $("#tplSave").onclick = () => save($("#tpl").value);
  $("#tplReset").onclick = () => save("");
}
function rejectModal(ids, fin) {
  const rs = SET.reject_reasons.length ? SET.reject_reasons : ["必须满足的没达到", "经验不足", "方向不匹配", "其他"];
  const who = ids.length === 1 ? (LIB?.d?.items.find(x => x.id === ids[0]) || (CUR?.id === ids[0] ? CUR : null)) : null;
  openModal(`<h2>${who ? `淘汰「${esc(nameOf(who))}」` : `淘汰 ${ids.length} 位候选人`}</h2><div class="reasons">${rs.map((r, i) => `<label><input type="radio" name="rr" value="${esc(r)}" ${i ? "" : "checked"}>${esc(r)}</label>`).join("")}</div>
    <input id="rrNote" placeholder="补充说明（选填）" maxlength="40" style="width:100%;margin-top:14px">
    <div class="mfoot"><button data-x>取消</button><button class="primary" id="rrGo">确认淘汰</button></div>`);
  $("#rrGo").onclick = async () => {
    const r = $("input[name=rr]:checked").value, note = $("#rrNote").value.trim();
    try { await api("/api/stage", {method: "POST", body: {ids, stage: "rejected", reason: note ? `${r}：${note}` : r}}); closeModal(); toast(`已淘汰 ${ids.length} 位，可在人才库「未入选」里找回`); await fin(); }
    catch (e) { toast(e.message, 5000); }
  };
}
async function shareOrigin() {
  if (!["127.0.0.1", "localhost"].includes(location.hostname)) return location.origin;
  STATUS = STATUS.lan_ip !== undefined ? STATUS : await api("/api/status");
  return STATUS.lan_ip ? `${location.protocol}//${STATUS.lan_ip}:${location.port}` : location.origin;
}
function shareModal(jobId, ids, fin) {
  openModal(`<h2>推荐给用人部门</h2><p class="muted" style="margin-bottom:16px">生成一个免登录链接，对方可以看候选人背景和 AI 的逐条依据，并直接反馈。${ids.length} 位候选人会进入「用人部门筛选」。</p>
    <label class="fi"><span>给用人部门的留言</span><textarea id="shNote" rows="3" placeholder="选填，例如：周五前给反馈"></textarea></label>
    <label class="row" style="margin-top:14px;cursor:pointer"><input type="checkbox" id="shFull">附带原始简历（含电话、邮箱）</label>
    <div class="mfoot"><button data-x>取消</button><button class="primary" id="shGo">生成链接</button></div>`);
  $("#shGo").onclick = async () => {
    try {
      const r = await api(`/api/jobs/${jobId}/share`, {method: "POST", body: {ids, note: $("#shNote").value, full: $("#shFull").checked}});
      const url = `${await shareOrigin()}/r/${r.token}`;
      openModal(`<h2>链接已生成</h2><div class="row"><input id="shUrl" value="${esc(url)}" readonly style="flex:1"><button class="primary" id="shCp">复制</button></div>
        <p class="faint small" style="margin-top:12px">${r.days} 天内有效。用人部门需要和这台电脑在同一个网络里才能打开。</p><div class="mfoot"><button data-x>完成</button></div>`);
      $("#shCp").onclick = () => copyText(url);
      await fin();
    } catch (e) { toast(e.message, 5000); }
  };
}

// 待分配（邮箱收到但没认出职位）
async function inboxPage() {
  const [rs, js] = await Promise.all([api("/api/inbox"), api("/api/jobs")]);
  setTop("待分配简历", {nav: "resumes", back: "#/resumes"});
  const open = js.filter(j => j.status !== "closed");
  $("#view").innerHTML = `<div class="page"><div class="card" style="padding:8px 24px">
    ${rs.length ? `<div class="row" style="padding:16px 0">
      <label class="row"><input type="checkbox" id="iall">全选</label><span class="grow"></span>
      <select id="ij">${open.map(j => `<option value="${j.id}">${esc(j.title)}</option>`).join("")}</select>
      <button class="primary" id="igo">分配并初筛</button><button class="ghost red" id="idel">删除</button></div>
    <table><tbody>${rs.map(r => `<tr><td style="width:30px"><input type="checkbox" class="ick" value="${r.id}" ${r.status === "inbox" ? "" : "disabled"}></td>
      <td><b>${esc(nameOf(r))}</b><div class="small faint">${esc(infoLine(r.info || {}))}</div></td>
      <td class="muted">${esc(r.mail_subject || r.filename)}<div class="small faint">${esc(r.mail_from || "")}</div></td>
      <td class="faint small">${r.status === "failed" ? `<span class="danger-t">无法读取</span>` : when(r.created)}</td></tr>`).join("")}</tbody></table>`
    : `<div class="empty">${ic("inbox")}没有待分配的简历</div>`}</div></div>`;
  if (!rs.length) return;
  const sel = () => $$(".ick:checked").map(x => x.value);
  $("#iall").onchange = e => $$(".ick:not(:disabled)").forEach(x => x.checked = e.target.checked);
  $("#igo").onclick = () => {
    const ids = sel(); if (!ids.length) return toast("请先勾选简历");
    const n = ids.length * (PRICE.parse + PRICE.screen);
    openModal(`<h2>分配 ${ids.length} 份到「${esc($("#ij").selectedOptions[0].text)}」</h2><p class="muted">约 ${n} 点（${(n * 0.1).toFixed(1)} 元），失败不扣。</p>
      <div class="mfoot"><button data-x>取消</button><button class="primary" id="iok">开始初筛</button></div>`);
    $("#iok").onclick = async () => { const r = await api("/api/inbox/assign", {method: "POST", body: {ids, job_id: $("#ij").value}}); closeModal(); toast(`已分配 ${r.n} 份，正在初筛`); route(); };
  };
  $("#idel").onclick = async () => {
    const ids = sel(); if (!ids.length) return toast("请先勾选简历");
    if (!confirm(`删除选中的 ${ids.length} 份？邮箱里的原邮件不受影响。`)) return;
    await api("/api/inbox/discard", {method: "POST", body: {ids}}); route();
  };
}

// ------------------------------------------------------------------ 简历详情
let CUR = null;
const JOBC = {};
function closeDrawer() { const d = $("#drawer"); d.hidden = true; d.innerHTML = ""; d.classList.remove("full"); CUR = null; }
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { if (!$("#modal").hidden) return closeModal(); closePops(); if (!$("#drawer").hidden) closeDrawer(); }
  if ($("#drawer").hidden || !$("#modal").hidden || ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
  if (e.key === "ArrowRight" || e.key === "ArrowDown") $("#nx")?.click();
  if (e.key === "ArrowLeft" || e.key === "ArrowUp") $("#pv")?.click();
});
function highlight(r) {
  const res = r.result || {}, spans = [];
  [...(res.results || []).map(x => [x.id, x]), ["fit", res.fit], ["ach", res.achievement]].forEach(([c, x]) =>
    (x?.quotes || []).forEach(q => { if (q.found) spans.push({s: q.start, e: q.end, c}); }));
  spans.sort((a, b) => a.s - b.s);
  let html = "", pos = 0;
  for (const sp of spans) { if (sp.s < pos) continue; html += esc(r.text.slice(pos, sp.s)) + `<mark data-c="${sp.c}">${esc(r.text.slice(sp.s, sp.e))}</mark>`; pos = sp.e; }
  return html + esc((r.text || "").slice(pos));
}
async function openResume(rid, tab) {
  const [r, v] = await Promise.all([api(`/api/resumes/${rid}`), api(`/api/resumes/${rid}/view`).catch(() => ({pages: [], marks: []}))]);
  const job = JOBC[r.job_id] || (r.job_id ? (JOBC[r.job_id] = await api(`/api/jobs/${r.job_id}`)) : null);
  CUR = r;
  const row = LIB?.d?.items.find(x => x.id === rid); if (row && done(row)) row.seen = 1;
  const i = r.info || {}, a = r.assessment || {}, res = r.result || {}, ok = r.status === "done" && a.tier;
  const k = ORDER.indexOf(rid), stage = r.stage || "screen";
  tab = tab || (v.pages.length ? "doc" : "text");
  const d = $("#drawer");
  d.innerHTML = `<header class="dh"><button class="iconb" id="dX" title="关闭（Esc）">${ic("left")}</button>
      <div class="who"><span class="av">${esc(nameOf(r).slice(0, 1))}</span><b>${esc(nameOf(r))}</b><span class="muted">${esc(infoLine(i))}</span>
        ${i.phone ? `<span class="ct">${ic("phone")}${esc(i.phone)}</span>` : ""}${i.email ? `<span class="ct">${ic("mail")}${esc(i.email)}</span>` : ""}</div>
      <span class="grow"></span><span class="chip">${esc(STAGES[stage])}</span><span class="faint small">${esc(job?.title || "")}</span>
      ${k >= 0 ? `<button class="iconb" id="pv" ${k ? "" : "disabled"} title="上一位">${ic("left")}</button><span class="faint small num">${k + 1} / ${ORDER.length}</span>
        <button class="iconb" id="nx" ${k < ORDER.length - 1 ? "" : "disabled"} title="下一位">${ic("right")}</button>` : ""}</header>
    <div class="db"><div class="dl"><div class="dl-in"><div class="dt">
        <a href="javascript:;" data-t="doc" class="${tab === "doc" ? "on" : ""}">原始简历</a><a href="javascript:;" data-t="text" class="${tab === "text" ? "on" : ""}">文字版</a>
        <a href="javascript:;" data-t="info" class="${tab === "info" ? "on" : ""}">附加信息</a><span class="grow"></span>
        ${v.has_file ? `<a class="iconb" href="/api/resumes/${rid}/file" title="下载原件">${ic("download")}</a>` : ""}
        ${v.pages.length ? `<a class="iconb" href="/api/resumes/${rid}/view.pdf" target="_blank" rel="noopener" title="新窗口打开 / 打印">${ic("print")}</a>` : ""}
        <button class="iconb" id="dFull" title="全屏">${ic("full")}</button></div>
      <div class="doc" id="doc"></div></div></div>
      <aside class="dr"><div class="dr-in">${ok ? evidence(r, job, a, res) : `<div class="empty">${r.status === "failed" ? `无法读取：${esc(r.error || "")}` : "初筛中……"}</div>`}</div>
        <div class="dr-f">${r.job_id ? actBtns(stage, false, r) : ""}<button class="ghost sm" id="dNote">备注</button></div></aside></div>`;
  d.hidden = false;
  const docEl = $("#doc");
  if (tab === "doc" && v.pages.length) {
    docEl.innerHTML = v.pages.map((pg, n) => `<div class="pg" style="aspect-ratio:${pg.w}/${pg.h}"><img loading="lazy" alt="第 ${n + 1} 页" src="/api/resumes/${rid}/page/${n + 1}.png">
      ${v.marks.filter(m => m.page === n).map(m => m.rects.map(([x0, y0, x1, y1]) => `<i class="mk" data-c="${m.c}" style="left:${x0}%;top:${y0}%;width:${x1 - x0}%;height:${y1 - y0}%"></i>`).join("")).join("")}</div>`).join("");
  } else if (tab === "info") {
    docEl.innerHTML = `<div class="txt" style="white-space:normal"><h3 style="margin-bottom:20px">候选人信息</h3>
      <div class="form2">${[["name", "姓名"], ["gender", "性别"], ["age", "年龄"], ["phone", "电话"], ["email", "邮箱"]].map(([key, l]) =>
        `<label class="fi"><span>${l}</span><input data-f="${key}" value="${esc(i[key] ?? "")}" ${key === "age" ? 'type="number"' : ""}></label>`).join("")}
        <label class="fi full"><span>备注</span><textarea data-f="note" rows="3">${esc(r.note || "")}</textarea></label></div>
      <div class="row" style="margin-top:16px"><button class="primary" id="infoSave">保存</button><span class="faint small">只给你看，AI 判断时看不到这些</span></div>
      <h3 style="margin:36px 0 16px">来源</h3><div class="kv">
        <span>文件</span><span>${esc(r.filename || "")}</span><span>渠道</span><span>${esc(LIB?.d?.channels?.[r.channel] || (r.source === "mail" ? "邮箱" : "手动上传"))}</span>
        ${r.mail_subject ? `<span>邮件主题</span><span>${esc(r.mail_subject)}</span>` : ""}${r.mail_from ? `<span>发件人</span><span>${esc(r.mail_from)}</span>` : ""}
        <span>收到时间</span><span>${when(r.created)}</span></div></div>`;
    $("#infoSave").onclick = async () => {
      const b = Object.fromEntries($$("[data-f]").map(x => [x.dataset.f, x.dataset.f === "age" ? (x.value ? +x.value : null) : x.value]));
      try { await api(`/api/resumes/${rid}/info`, {method: "PUT", body: b}); toast("已保存"); if (LIB) { await loadLib(); drawLib(); } openResume(rid, "info"); }
      catch (e) { toast(e.message, 5000); }
    };
  } else {
    docEl.innerHTML = `${tab === "doc" ? `<div class="notice" style="max-width:820px;margin:0 auto 14px">这份简历没有可预览的原件（旧数据或图片），下面是识别出的文字</div>` : ""}
      <div class="txt">${highlight(r)}</div>
      <p class="faint small" style="max-width:820px;margin:14px auto">这是 AI 看到的内容：姓名、性别、年龄、联系方式已经去掉，保证判断只看能力和经历。</p>`;
  }
  // 引用 ↔ 原文高亮联动
  const hot = (c, on) => $$(`#doc [data-c="${c}"]`).forEach(m => m.classList.toggle("hot", on));
  $$(".qt[data-c]").forEach(q => {
    q.onmouseenter = () => hot(q.dataset.c, true); q.onmouseleave = () => hot(q.dataset.c, false);
    q.onclick = () => $(`#doc [data-c="${q.dataset.c}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
  });
  $$("#drawer .dt [data-t]").forEach(t => t.onclick = () => openResume(rid, t.dataset.t));
  $("#dX").onclick = closeDrawer;
  $("#dFull").onclick = () => d.classList.toggle("full");
  if ($("#pv")) $("#pv").onclick = () => openResume(ORDER[k - 1], tab === "info" ? "" : tab);
  if ($("#nx")) $("#nx").onclick = () => openResume(ORDER[k + 1], tab === "info" ? "" : tab);
  $("#dNote").onclick = () => openResume(rid, "info");
  const after = async () => {
    const old = ORDER.slice();  // 操作前的顺序：当前这位移走后，接着看原来排在他后面的人，不能按新列表的序号跳
    if (LIB && $("#rlist")) { await loadLib(); drawLib(); }
    refreshBadges();
    const still = id => id !== rid && ORDER.includes(id);
    const nx = old.slice(k + 1).find(still) || old.slice(0, Math.max(k, 0)).reverse().find(still);
    if (nx) openResume(nx); else closeDrawer();
  };
  bindActs($(".dr-f"), () => [rid], after);
  bindEvidence(r);
}
function evidence(r, job, a, res) {
  const crit = job.profile.criteria, by = Object.fromEntries((res.results || []).map(x => [x.id, x]));
  const B = a.blocks || {}, P = a.parts || {}, BN = a.v === 2 ? BLOCK5 : BLOCK_N;
  const qts = x => (x?.quotes || []).map(q => `<div class="qt ${q.found ? "" : "miss"}" ${q.found ? `data-c="${x._c}"` : ""} title="${q.found ? "点击定位到原文" : "原文里没找到这句，已不作为依据"}">「${esc(q.text)}」</div>`).join("");
  const ev = (c, title, verdict, x, sub = "") => { if (x) x._c = c; return `<div class="ev" data-c="${c}"><div class="ev-t"><span class="pill p-${pillOf(verdict)}">${esc(verdict)}</span><b>${esc(title)}</b>
      ${sub ? `<span class="faint small">${sub}</span>` : ""}<button class="lk fbt">纠正</button></div>${qts(x)}
      ${x?.reason ? `<div class="why">${esc(x.reason)}</div>` : ""}${fixedOf(job, r.id, c)}<div class="fb"></div></div>`; };
  const sp = job.std || job.profile, ptsOf = (xs, id) => { const y = (xs || []).find(z => z.id === id); return y?.pts != null ? `${y.pts} 分` : ""; };
  const wait = new Set([...(a.must_unknown || []), ...(a.must_verify || [])]);
  const conf = c => { const x = by[c.id]; if (c.type !== "must") return "";
    if (x?.confirmed) return `<div class="cfm">你已确认：${x.confirmed.ok ? "满足" : "不满足"}（简历里没写明，按你问到的算）<button class="lk small" data-cf="${c.id}" data-ok="">撤销</button></div>`;
    return wait.has(c.text) ? `<div class="cfm">问过候选人了？<button class="sm" data-cf="${c.id}" data-ok="1">满足</button><button class="sm" data-cf="${c.id}" data-ok="0">不满足</button></div>` : ""; };
  const groups = ["must", "core", "bonus"].map(t => crit.filter(c => c.type === t && !c.manual).map(c => ev(c.id, c.text, by[c.id]?.verdict || "未提及", by[c.id],
    t === "core" ? ptsOf(sp.criteria, c.id) : TYPES[t]).replace('<div class="fb"></div></div>', `${conf(c)}<div class="fb"></div></div>`)).join("")).join("");
  return `<div class="sec"><div class="bigsc"><span class="tier ${a.tier}">${a.tier}</span>${a.total != null ? `<b class="n">${Math.round(a.total * 100)}</b>` : ""}
      <div><div>${esc(whyText(a.why || ""))}</div><div class="faint small">${{A: "建议约面", B: "可以考虑", C: "暂不考虑"}[a.tier]}</div></div></div>
    ${r.tier_note ? `<div class="tnote">${esc(r.tier_note)}</div>` : ""}
    ${(a.filter_fail || []).length || (a.filter_unknown || []).length ? `<div class="fres">${(a.filter_fail || []).map(t => `<span class="tag no">不符合：${esc(t)}</span>`).join("")}
      ${(a.filter_unknown || []).map(t => `<span class="tag warn" title="不算不符合，可以电话确认">${/建议确认/.test(t) ? "待确认" : "简历没写"}：${esc(t)}</span>`).join("")}</div>` : ""}
    ${a.parts ? `<div style="margin-top:18px">${Object.entries(BN).map(([k, n]) => B[k] ? `<div class="sb"><span>${n}</span><i><u style="width:${(P[k] || 0) * 100}%"></u></i>
      <em>${Math.round((P[k] || 0) * B[k] * 100)} / ${Math.round(B[k] * 100)}</em></div>` : "").join("")}</div>` : ""}
    ${res.summary ? `<p class="muted" style="margin-top:16px">${esc(res.summary)}</p>` : ""}
    ${(a.probe || []).map(t => `<div class="notice" style="margin-top:12px">${esc(t)}</div>`).join("")}
    ${(a.hints || []).map(t => `<div class="hint">${esc(t)}</div>`).join("")}
    ${(res.injection || []).length ? `<div class="notice bad" style="margin-top:12px">简历里有疑似写给 AI 的指令，已忽略</div>` : ""}</div>
    ${r.hm_verdict ? `<div class="sec"><h3>用人部门反馈</h3><span class="chip ${r.hm_verdict === "pass" ? "ok" : r.hm_verdict === "reject" ? "bad" : ""}">${HM[r.hm_verdict]}</span>
      <span class="muted">　${esc(r.hm_note || "")}</span></div>` : ""}
    <div class="sec"><h3>逐条依据</h3>
      ${a.v === 2 ? (job.profile.tasks || []).map(t => { const x = (res.tasks || []).find(y => y.id === t.id);
          return ev(t.id, "主要工作：" + t.text, x?.level || "无", x, ptsOf(sp.tasks, t.id)); }).join("")
        : a.fit ? ev("fit", "经验对口", a.fit, res.fit) : ""}${a.ach ? ev("ach", "成果", a.ach, res.achievement) : ""}${crit.filter(c => c.manual).map(c => `<div class="ev edu"><div class="ev-t"><span class="pill p-未提及">人工核对</span><b>${esc(c.text)}</b></div></div>`).join("")}
      ${a.v === 2 && res.education ? `<div class="ev edu"><div class="ev-t"><b>教育</b><span class="faint small">${esc(res.education.degree)}${res.education.studying ? "（在读）" : ""}${res.education.major ? "　" + esc(res.education.major) : ""}　专业${esc(res.education.major_fit)}</span></div></div>` : ""}${groups}</div>
    <div class="sec"><h3>这份判断</h3><div class="seg"><button class="sm ${r.review === "ok" ? "on" : ""}" data-rv="ok">判得对</button>
      <button class="sm ${r.review === "wrong" ? "on" : ""}" data-rv="wrong">判错了</button></div></div>`;
}
const pillOf = v => TASK_PILL[v] || LV_PILL[v] || v;
function fixedOf(job, rid, c) {
  const x = (job.calibration || []).find(y => y.resume_id === rid && y.criterion_id === c);
  return x ? `<div class="fixed">已纠正为「${esc(x.verdict)}」${x.reason ? `：${esc(x.reason)}` : ""}</div>` : "";
}
function bindEvidence(r) {
  $$("#drawer [data-cf]").forEach(b => b.onclick = async () => {
    const ok = b.dataset.ok === "" ? null : b.dataset.ok === "1";
    try { const x = await api(`/api/resumes/${r.id}/confirm`, {method: "POST", body: {criterion_id: b.dataset.cf, ok}});
      toast(ok === null ? "已撤销" : `已记下，现在是 ${x.assessment.tier} 档（不扣点）`, 3500);
      if (LIB && $("#rlist")) { await loadLib(); drawLib(); } openResume(r.id);
    } catch (e) { toast(e.message, 5000); }
  });
  $$("#drawer .ev:not(.edu)").forEach(ev => {
    const c = ev.dataset.c, opts = c === "fit" ? FIT_L : c === "ach" ? ACH_L : /^t\d+$/.test(c) ? TASK_L : VERDICTS;
    $(".fbt", ev).onclick = () => {
      if (ev.classList.toggle("open")) {
        const n = Math.random().toString(36).slice(2, 7);
        $(".fb", ev).innerHTML = `<div class="kinds">${Object.entries(KINDS).map(([k, v], i) => `<label><input type="radio" name="k${n}" value="${k}" ${i ? "" : "checked"}>${v}</label>`).join("")}</div>
          <select class="fv">${opts.map(o => `<option>${o}</option>`).join("")}</select><input class="fr" placeholder="理由（选填），例如：带实习生不算管理经验" maxlength="80">
          <div class="row" style="justify-content:flex-end"><button class="ghost sm fc">取消</button><button class="primary sm fs">保存</button></div>`;
        $(".fc", ev).onclick = () => ev.classList.remove("open");
        $(".fs", ev).onclick = async () => {
          const kind = $(`input[name=k${n}]:checked`, ev).value;
          try {
            await api(`/api/resumes/${r.id}/feedback`, {method: "POST", body: {criterion_id: c, verdict: $(".fv", ev).value, reason: $(".fr", ev).value, kind}});
            delete JOBC[r.job_id];
            toast(kind === "pref" ? "已记录，不会教给 AI" : "已记下，这个职位以后初筛会参考这条", 3500); openResume(r.id);
          } catch (e) { toast(e.message, 5000); }
        };
      }
    };
  });
  $$("#drawer [data-rv]").forEach(b => b.onclick = async () => {
    const v = b.classList.contains("on") ? "" : b.dataset.rv;
    await api(`/api/resumes/${r.id}/review`, {method: "POST", body: {review: v}});
    $$("#drawer [data-rv]").forEach(x => x.classList.toggle("on", x.dataset.rv === v));
    if (v === "wrong") toast("在上面具体哪条上点「纠正」，AI 才能学到", 4000);
  });
}

// ------------------------------------------------------------------ 学习库
async function learnPage() {
  setTop("学习库", {nav: "learn"});
  const d = await api("/api/learning");
  const ok = d.jobs.reduce((s, j) => s + j.ok, 0), wrong = d.jobs.reduce((s, j) => s + j.wrong, 0);
  $("#view").innerHTML = `<div class="page">
    <div class="card"><div class="stats" style="grid-template-columns:repeat(3,1fr)"><div><b>${d.items.filter(x => x.kind !== "pref").length}</b>教给 AI 的纠正</div>
      <div><b>${ok}</b>复核判得对</div><div><b>${wrong}</b>复核判错了</div></div></div>
    <div class="card"><h2 style="margin-bottom:8px">纠正记录</h2>
      ${d.items.length ? d.items.map(x => `<div class="lesson"><div><b>${esc(x.criterion)}</b><span class="faint small">　${esc(x.job_title)} · ${esc(x.gone ? "简历已删除" : (x.info?.name || baseName(x.filename)))}</span>
        <div class="ar"><span class="pill p-${pillOf(x.was || "未提及")}">${esc(x.was || "—")}</span>→<span class="pill p-${pillOf(x.verdict)}">${esc(x.verdict)}</span>
          <span class="chip">${esc(KINDS[x.kind || "fact"])}</span>${x.reason ? `<span>${esc(x.reason)}</span>` : ""}</div>
        ${x.evidence ? `<div class="qt" style="cursor:default">「${esc(x.evidence)}」</div>` : ""}</div>
        <div><button class="lk red" data-j="${x.job_id}" data-r="${x.resume_id}" data-c="${x.criterion_id}">撤回</button></div></div>`).join("")
      : `<div class="empty">还没有纠正。打开一份简历，在判错的那一条上点「纠正」，AI 下次就会参考。</div>`}</div></div>`;
  $$("[data-j]").forEach(b => b.onclick = async () => {
    await api(`/api/jobs/${b.dataset.j}/calibration?` + new URLSearchParams({resume_id: b.dataset.r, criterion_id: b.dataset.c}), {method: "DELETE"});
    toast("已撤回"); learnPage();
  });
}

// ------------------------------------------------------------------ 报表中心
async function reportPage() {
  setTop("报表中心", {nav: "report"});
  const d = await api("/api/report"), t = d.total, mx = Math.max(1, ...d.days.map(x => x.n));
  const bars = (xs, k, n) => { const m = Math.max(1, ...xs.map(x => x[n])); return xs.length ? xs.map(x => `<div class="hb"><span title="${esc(x[k])}">${esc(x[k])}</span><i><u style="width:${x[n] / m * 100}%"></u></i><em>${x[n]}</em></div>`).join("") : `<div class="faint">暂无数据</div>`; };
  $("#view").innerHTML = `<div class="page">
    <div class="card"><div class="stats"><div><b>${t.n}</b>收到简历</div><div><b>${t.A}</b>A 档</div><div><b>${t.hm}</b>用人部门筛选中</div><div><b>${t.interview}</b>进入面试库</div><div><b>${t.rejected}</b>未入选</div></div></div>
    <div class="card"><h2 style="margin-bottom:24px">近 14 天收到的简历</h2><div class="days">${d.days.map(x => `<div title="${x.n} 份"><span>${x.n || ""}</span><i style="height:${x.n / mx * 100}%"></i>${x.d.slice(3)}</div>`).join("")}</div></div>
    <div class="two"><div class="card"><h2 style="margin-bottom:20px">渠道</h2>${bars(d.channels, "name", "n")}</div>
      <div class="card"><h2 style="margin-bottom:20px">未入选原因</h2>${bars(d.reasons, "reason", "n")}</div></div>
    <div class="card" style="padding:24px"><h2 style="margin:0 6px 12px">各职位</h2><table><thead><tr><th>职位</th><th>收到</th><th>A</th><th>B</th><th>C</th><th>用人部门</th><th>面试库</th><th>未入选</th><th>无法读取</th></tr></thead>
      <tbody>${d.jobs.map(j => `<tr class="click" data-id="${j.id}"><td><b>${esc(j.title)}</b>${j.status === "closed" ? `<span class="chip" style="margin-left:8px">已关闭</span>` : ""}</td>
        ${["n", "A", "B", "C", "hm", "interview", "rejected", "failed"].map(k => `<td class="num ${j[k] ? "" : "faint"}">${j[k]}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="9" class="faint">暂无职位</td></tr>`}</tbody></table></div></div>`;
  $$("tr[data-id]").forEach(tr => tr.onclick = () => location.hash = `#/resumes?job=${tr.dataset.id}`);
}

// ------------------------------------------------------------------ 设置
async function settingsPage(sub) {
  const T = [["mail", "收简历邮箱"], ["auto", "自动收取"], ["general", "基本信息"], ["billing", "充值与用量"], ["data", "数据与隐私"]];
  if (!T.some(([k]) => k === sub)) sub = "mail";
  setTop("设置", {nav: "settings"});
  $("#view").innerHTML = `<div class="setw"><aside class="jpanel">${T.map(([k, v]) => `<a href="#/settings/${k}" class="${k === sub ? "on" : ""}"><span>${v}</span></a>`).join("")}</aside>
    <section class="page" id="sp"></section></div>`;
  SET = {...SET, ...(await api("/api/settings"))};
  await ({mail: setMail, auto: setAuto, general: setGeneral, billing: setBilling, data: setData}[sub])();
}
let META = null;
// 招聘渠道、邮箱的图标（本地文件，不从外网加载）；没有图标的用首字
const LOGOS = new Set(["126", "139", "163", "51job", "58", "ali", "aliyun", "bjx", "boss", "carjob", "dajie", "dxy", "exmail", "feishu", "ganji", "gmail", "icloud", "lagou", "liepin", "linkedin", "maimai", "pcbjob", "qiye163", "qq", "shixiseng", "sina", "sohu", "veryeast", "yeah", "zhaopin"]);
const logo = (k, name) => LOGOS.has(k) ? `<i class="lg"><img src="/static/brand/${k}.png" alt=""></i>` : `<i>${esc(String(name).replace(/^网易\s*|^移动\s*/, "").slice(0, 1))}</i>`;
async function setMail() {
  const [mbs, meta, js, inbox] = await Promise.all([api("/api/mailboxes"), META ? Promise.resolve(META) : api("/api/mail/meta"), api("/api/jobs"), api("/api/inbox").catch(() => [])]);
  META = meta;
  const nInbox = inbox.filter(r => r.status === "inbox").length;
  const pv = m => (META.providers.find(p => p.k === m.provider) || {});
  const full = await Promise.all(js.filter(j => j.status !== "closed").map(j => api(`/api/jobs/${j.id}`)));
  const st = m => !m.enabled ? `<span class="chip">已暂停</span>` : m.last_error ? `<span class="chip bad" title="${esc(m.last_error)}">连接失败</span>` : `<span class="chip ok">正常</span>`;
  $("#sp").innerHTML = `<h2>接收简历邮箱</h2>
    <div class="notice">把招聘网站（BOSS、智联、前程无忧等）发简历的邮箱绑定到这里，鉴聘会定时读取新简历，并按邮件主题归到对应职位。</div>
    <h3>能识别的招聘网站邮件模板</h3>
    <p class="faint small" style="margin:-4px 0 12px">这些网站转发简历的邮件格式已经适配过：能认出来自哪个网站、从邮件标题里读出应聘职位，附件和正文里的简历都能取出来。数字是已收到的份数</p>
    <div class="tiles">${meta.channels.map(c => `<div class="tile" title="${esc(c.domains.join("、"))}">${logo(c.k, c.name)}<span>${esc(c.name)}</span>${c.n ? `<em>${c.n}</em>` : ""}</div>`).join("")}</div>
    <div class="mtest"><b class="small">试一试</b><input id="mtS" placeholder="粘贴一封简历邮件的标题，例如：【BOSS直聘】张三 | 应聘行政专员"><input id="mtF" placeholder="发件人（选填）" style="max-width:260px"><button class="sm" id="mtGo">识别</button><span id="mtR" class="small"></span></div>
    <div class="spread" style="margin:44px 0 18px"><h3 style="margin:0">邮箱列表</h3><div class="row">${mbs.length ? `<button id="syncAll">${ic("download")}全部收取</button>` : ""}<button class="primary" id="addMb">${ic("plus")}添加邮箱</button></div></div>
    ${mbs.length ? `<table><thead><tr><th>邮箱</th><th>类型</th><th>状态</th><th>已收简历</th><th>上次收取</th><th class="r">操作</th></tr></thead><tbody>
      ${mbs.map(m => `<tr data-id="${m.id}"><td><b>${esc(m.user)}</b>${m.last_error ? `<div class="small danger-t">${esc(m.last_error)}</div>` : ""}</td><td class="muted"><span class="row" style="gap:8px">${pv(m).k ? `<span class="lgs">${logo(pv(m).k, m.provider_name)}</span>` : ""}${esc(m.provider_name)}</span></td>
        <td>${st(m)}</td><td class="num">${m.received}</td><td class="faint small">${when(m.last_check)}</td>
        <td class="r"><div class="ops"><button class="lk sy">立即收取</button><button class="lk im">导入历史</button><button class="lk ed">编辑</button>
          <button class="lk tg">${m.enabled ? "暂停" : "启用"}</button><button class="lk red rm">解绑</button></div></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty" style="border:1px dashed var(--line2);border-radius:var(--r)">还没有绑定邮箱<div><button class="primary" id="addMb2">${ic("plus")}添加邮箱</button></div></div>`}
    ${full.length ? `<h3 style="margin-top:44px">收到的简历自动放进哪个职位</h3>
      <div class="route-how">
        <div><b>1</b><span>鉴聘读邮件标题，例如<br><code>【BOSS直聘】王女士｜应聘 行政专员｜3年</code></span></div>
        <div><b>2</b><span>标题里有下表右边的词，就放进左边的职位，<b>自动初筛</b>。没填词时，默认用职位名去找（输入框里的灰字）。</span></div>
        <div><b>3</b><span>哪个职位都对不上的，先放进<a href="#/resumes?tab=inbox">「待分配」</a>（在简历库顶部）。你选好职位后才初筛，<b>不会自动扣点</b>。</span></div>
      </div>
      <div class="spread" style="margin:6px 0 10px"><span class="faint small">多个词用逗号隔开，如：行政, 前台, 文员</span>
        <a class="small" href="#/resumes?tab=inbox">待分配：${nInbox} 份 →</a></div>
      <table class="kwt"><thead><tr><th>职位</th><th>邮件标题里出现这些词，就放进这个职位</th><th></th></tr></thead><tbody>${full.map(j => `<tr data-j="${j.id}"><td style="width:30%"><b>${esc(j.title)}</b></td>
        <td><input class="kw" style="width:100%" value="${esc(j.mail_keywords || "")}" placeholder="默认：${esc(String(j.title).replace(/[（(].*?[）)]/g, "").trim())}"></td>
        <td class="r" style="width:80px"><button class="sm kws">保存</button></td></tr>`).join("")}</tbody></table>` : ""}`;
  [$("#addMb"), $("#addMb2")].forEach(b => b && (b.onclick = () => addMailbox()));
  $("#mtGo").onclick = async () => {
    const r = await api("/api/mail/test", {method: "POST", body: {subject: $("#mtS").value, sender: $("#mtF").value}});
    $("#mtR").innerHTML = `${r.channel ? `来自 <b>${esc(r.channel)}</b>` : `<span class="faint">没认出是哪个网站（不影响收取，渠道记为「邮箱」）</span>`}　
      ${r.job ? `会放进「<b>${esc(r.job)}</b>」并初筛` : `<span class="faint">没对上职位，会先放进「待分配」，可以在下面给职位加关键词</span>`}`;
  };
  if ($("#syncAll")) $("#syncAll").onclick = () => runSync({}, $("#syncAll"));
  $$("tr[data-id]").forEach(tr => {
    const m = mbs.find(x => x.id === tr.dataset.id);
    $(".sy", tr).onclick = e => runSync({id: m.id}, e.target);
    $(".im", tr).onclick = () => {
      openModal(`<h2>导入 ${esc(m.user)} 的历史简历</h2><label class="fi"><span>往前找多少天</span><select id="imD">${[7, 14, 30, 60, 90].map(n => `<option ${n === 30 ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        <p class="faint small" style="margin-top:12px">已经收过的不会重复收。能认出职位的会直接初筛（每份 ${PRICE.parse + PRICE.screen} 点），受每日上限 ${SET.daily_cap || "不限"} 份控制。</p>
        <div class="mfoot"><button data-x>取消</button><button class="primary" id="imGo">开始导入</button></div>`);
      $("#imGo").onclick = e => runSync({id: m.id, days: +$("#imD").value}, e.target);
    };
    $(".ed", tr).onclick = () => editMailbox(m);
    $(".tg", tr).onclick = async () => { await api(`/api/mailboxes/${m.id}`, {method: "PUT", body: {enabled: !m.enabled}}); setMail(); };
    $(".rm", tr).onclick = async () => {
      if (!confirm(`解绑 ${m.user}？已经收到的简历不受影响。`)) return;
      await api(`/api/mailboxes/${m.id}`, {method: "DELETE"}); toast("已解绑"); setMail();
    };
  });
  $$("tr[data-j]").forEach(tr => $(".kws", tr).onclick = async () => {
    await api(`/api/jobs/${tr.dataset.j}/meta`, {method: "PUT", body: {mail_keywords: $(".kw", tr).value}}); toast("已保存");
  });
}
async function runSync(body, btn) {
  const old = btn.textContent; btn.disabled = true; btn.textContent = "正在收取……";
  try {
    const r = await api("/api/mail/sync", {method: "POST", body});
    openModal(`<h2>收取完成</h2><div class="kv">
      <span>检查邮件</span><span>${r.scanned} 封</span><span>像简历的</span><span>${r.matched} 封，附件 ${r.found} 份</span>
      <span>新简历</span><span><b>${r.new}</b> 份${r.jobs.length ? "：" + r.jobs.map(j => `${esc(j.title)} ${j.n}`).join("，") : ""}</span>
      ${r.inbox ? `<span>待分配</span><span>${r.inbox} 份${r.capped ? `（其中 ${r.capped} 份超过每日上限）` : ""}</span>` : ""}
      ${r.duplicate ? `<span>重复</span><span>${r.duplicate} 份，已跳过</span>` : ""}${r.failed ? `<span>无法读取</span><span>${r.failed} 份</span>` : ""}
      ${r.errors.length ? `<span>出错</span><span class="danger-t">${r.errors.map(e => esc(e.user + "：" + e.error)).join("<br>")}</span>` : ""}</div>
      <div class="mfoot">${r.inbox ? `<a class="btn" href="#/resumes?tab=inbox">去分配</a>` : ""}<button class="primary" data-x>好的</button></div>`);
    $$("#modal [data-x]").forEach(b => b.addEventListener("click", () => setMail()));
    $("#modal a.btn")?.addEventListener("click", closeModal);
  } catch (e) { toast(e.message, 7000); btn.disabled = false; btn.textContent = old; }
}
function addMailbox(pre) {
  const P = META.providers;
  if (!pre) {
    openModal(`<h2>选择邮箱类型</h2><div class="tiles" style="grid-template-columns:repeat(3,1fr)">${P.map(p => `<button class="tile" data-p="${p.k}">${logo(p.k, p.name)}<span>${esc(p.name)}</span></button>`).join("")}</div>
      <p class="faint small" style="margin-top:16px">Outlook / Hotmail 只支持微软账号授权登录，暂时接不了。</p><div class="mfoot"><button data-x>取消</button></div>`, true);
    $$("#modal [data-p]").forEach(b => b.onclick = () => addMailbox(b.dataset.p));
    return;
  }
  const p = P.find(x => x.k === pre);
  openModal(`<h2>添加${esc(p.name)}</h2>
    <label class="fi"><span>邮箱地址</span><input id="mu" placeholder="${p.domains?.[0] ? "name@" + esc(p.domains[0]) : "hr@yourcompany.com"}" autocomplete="off"></label>
    <label class="fi" style="margin-top:16px"><span>授权码</span><input id="mp" type="password" placeholder="不是登录密码" autocomplete="new-password"></label>
    <div class="notice" style="margin-top:14px;line-height:1.8">${esc(p.how)}</div>
    <details ${pre === "other" ? "open" : ""}><summary class="small muted" style="cursor:pointer">服务器设置</summary>
      <div class="row" style="margin-top:10px"><input id="mh" value="${esc(p.host || "")}" placeholder="例如 imap.example.com" style="flex:1"><input id="mport" value="993" style="width:90px"></div></details>
    <div id="mst" class="small danger-t" style="margin-top:12px"></div>
    <div class="mfoot"><button id="mBack">返回</button><button class="primary" id="msave">测试连接并保存</button></div>`);
  $("#mBack").onclick = () => addMailbox();
  $("#mu").onblur = async () => {
    const u = $("#mu").value.trim(); if (!u.includes("@")) return;
    try { const d = await api("/api/mailboxes/detect", {method: "POST", body: {user: u}});
      if (d.error) $("#mst").textContent = d.error; else { $("#mst").textContent = ""; if (d.host && !$("#mh").dataset.touched) $("#mh").value = d.host; } } catch (e) {}
  };
  $("#mh").oninput = () => $("#mh").dataset.touched = 1;
  $("#msave").onclick = async () => {
    $("#msave").disabled = true; $("#msave").textContent = "正在登录测试……"; $("#mst").textContent = "";
    try {
      const m = await api("/api/mailboxes", {method: "POST", body: {user: $("#mu").value, password: $("#mp").value, provider: pre, host: $("#mh").value, port: +$("#mport").value || 993}});
      closeModal(); toast(`${m.user} 已连接，可以点「导入历史」把之前的简历收进来`, 5000); setMail();
    } catch (e) { $("#mst").textContent = e.message; $("#msave").disabled = false; $("#msave").textContent = "测试连接并保存"; }
  };
}
function editMailbox(m) {
  openModal(`<h2>编辑 ${esc(m.user)}</h2>
    <label class="fi"><span>授权码</span><input id="ep" type="password" placeholder="留空 = 不更换" autocomplete="new-password"></label>
    <div class="row" style="margin-top:16px"><label class="fi" style="flex:1"><span>服务器</span><input id="eh" value="${esc(m.host)}"></label><label class="fi" style="width:110px"><span>端口</span><input id="eport" value="${m.port}"></label></div>
    <div id="est" class="small danger-t" style="margin-top:12px"></div>
    <div class="mfoot"><button data-x>取消</button><button class="primary" id="esave">保存</button></div>`);
  $("#esave").onclick = async () => {
    $("#esave").disabled = true;
    try { await api(`/api/mailboxes/${m.id}`, {method: "PUT", body: {password: $("#ep").value, host: $("#eh").value, port: +$("#eport").value || 993}}); closeModal(); toast("已保存"); setMail(); }
    catch (e) { $("#est").textContent = e.message; $("#esave").disabled = false; }
  };
}
async function setAuto() {
  $("#sp").innerHTML = `<h2>自动收取</h2>
    <label class="switch"><input type="checkbox" id="auto" ${SET.auto_fetch ? "checked" : ""}><span></span>定时收取新简历</label>
    <div class="form2" style="margin-top:28px;max-width:640px">
      <label class="fi"><span>间隔</span><select id="intv">${[5, 10, 15, 30, 60, 120].map(m => `<option value="${m}" ${m === SET.interval_min ? "selected" : ""}>每 ${m} 分钟</option>`).join("")}</select></label>
      <label class="fi"><span>每个职位每天最多自动初筛</span><div class="pair"><input id="cap" type="number" min="0" value="${SET.daily_cap}" style="flex:1">份</div></label></div>
    <p class="faint small" style="margin-top:14px">超过上限的先放进「待分配」，由你决定要不要初筛。填 0 表示不限。这台电脑上的鉴聘开着才会收取。</p>
    <button class="primary" id="saveAuto" style="margin-top:24px">保存</button>`;
  $("#saveAuto").onclick = async () => {
    await api("/api/settings", {method: "PUT", body: {auto_fetch: $("#auto").checked, interval_min: +$("#intv").value, daily_cap: +$("#cap").value || 0}}); toast("已保存");
  };
}
async function setGeneral() {
  $("#sp").innerHTML = `<h2>基本信息</h2><div class="form2" style="max-width:640px">
    <label class="fi"><span>公司名称</span><input id="co" value="${esc(SET.company)}" placeholder="会显示在发给用人部门的页面上"></label>
    <label class="fi"><span>你的称呼</span><input id="un" value="${esc(SET.user_name)}"></label></div>
    <button class="primary" id="saveG" style="margin-top:24px">保存</button>`;
  $("#saveG").onclick = async () => { await api("/api/settings", {method: "PUT", body: {company: $("#co").value, user_name: $("#un").value}}); toast("已保存"); refreshBadges(); };
}
async function setBilling() {
  const b = await api("/api/billing"), N = Object.fromEntries(b.prices.map(x => [x.k, x.name]));
  $("#sp").innerHTML = `<h2>充值与用量</h2>
    <div class="stats" style="grid-template-columns:repeat(3,1fr);max-width:720px">${b.trial ? `<div><span>还能测试</span><b>${Math.max(0, b.trial.max - b.trial.used)} 份</b></div>`
      : `<div><span>剩余点数</span><b>${Math.max(0, b.balance)}</b></div>`}
      <div><span>近 30 天用掉</span><b>${b.month}</b></div><div><span>累计用掉</span><b>${b.used}</b></div></div>
    ${b.trial ? `<div class="notice" style="max-width:720px;margin-top:16px">这是测试账号：最多测试 ${b.trial.max} 份简历，已用 ${b.trial.used} 份。测试期间不收费，下面的点数只是让你看到正式使用时大概花多少。</div>` : ""}
    <h3>怎么收费</h3><p class="muted" style="max-width:720px">按点数计费，1 点 = 0.1 元。只按实际用到的功能扣点：<b>失败的不扣、重复的文件不扣</b>。一份简历从解析到出 A/B/C 结果一共 ${PRICE.parse + PRICE.screen} 点（${((PRICE.parse + PRICE.screen) * 0.1).toFixed(1)} 元）。</p>
    <table style="max-width:720px"><thead><tr><th>项目</th><th>说明</th><th class="r">每份</th></tr></thead><tbody>
      ${b.prices.map(x => `<tr><td><b>${esc(x.name)}</b></td><td class="muted">${esc(x.desc)}</td><td class="r num">${x.points ? `${x.points} 点` : "免费"}</td></tr>`).join("")}</tbody></table>
    <h3>充值</h3><div class="packs">${b.packs.map(x => `<div class="pack"><b>${esc(x.name)}</b><div class="pp">${x.pay ? `¥${x.pay}` : "免费"}</div>
      <div>${x.points.toLocaleString()} 点</div><div class="faint small">${esc(x.note)}</div>
      ${x.pay ? `<button class="sm pk" data-n="${esc(x.name)}">充值</button>` : ""}</div>`).join("")}</div>
    <p class="faint small" style="max-width:720px">点数不过期。企业需要发票或对公转账，请联系我们。为了防止意外花费，邮箱自动收到的简历每个职位每天最多初筛 ${SET.daily_cap || "不限"} 份，可以在「自动收取」里改。</p>
    <div class="spread" style="margin:36px 0 12px;max-width:720px"><h3 style="margin:0">最近的扣点记录</h3><a class="btn sm" href="/api/billing.csv">${ic("download")}导出明细</a></div>
    ${b.recent.length ? `<table style="max-width:720px"><thead><tr><th>时间</th><th>职位</th><th>项目</th><th class="r">点数</th></tr></thead><tbody>
      ${b.recent.map(x => `<tr><td class="faint small">${when(x.created)}</td><td>${esc(x.job || "（已删除）")}</td><td>${esc(N[x.action] || x.action)}</td><td class="r num">${x.points}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">还没有扣过点</div>`}`;
  $$(".pk").forEach(x => x.onclick = () => openModal(`<h2>充值 · ${esc(x.dataset.n)}</h2><p class="muted">在线充值还没开通。请联系提供试用的人开通，到账后点数会显示在这里。</p><div class="mfoot"><button class="primary" data-x>知道了</button></div>`));
}
async function setData() {
  const s = await api("/api/status");
  $("#sp").innerHTML = `<h2>数据与隐私</h2>
    <div class="kv" style="max-width:640px"><span>AI 服务</span><span>${s.mock ? "试用模式（不调用真实 AI）" : s.ai_ready ? "正常" : "未连接"}</span>
      <span>数据位置</span><span>${s.public ? "保存在提供试用的服务器上，只有拿到试用链接的人能看到" : "只保存在这台电脑上"}</span></div>
    <h3>AI 看到什么</h3><p class="muted" style="max-width:720px">判断时，简历里的姓名、性别、年龄、电话、邮箱会先去掉，性别、年龄、婚育、籍贯也不参与评分。你在界面上看到的是完整简历。</p>
    <h3>删除全部数据</h3><p class="muted">职位、简历原件、筛选结果、邮箱授权码都会删除，不能恢复。</p>
    <button class="red" id="wipe" style="margin-top:14px">删除全部数据</button>`;
  $("#wipe").onclick = () => {
    openModal(`<h2>删除全部数据</h2><p class="muted">请输入「删除」确认。</p><input id="wc" style="width:100%;margin-top:12px">
      <div class="mfoot"><button data-x>取消</button><button class="primary" id="wgo" style="background:var(--no);border-color:var(--no)">删除</button></div>`);
    $("#wgo").onclick = async () => { if ($("#wc").value.trim() !== "删除") return toast("请输入「删除」"); await api("/api/all", {method: "DELETE"}); closeModal(); toast("已全部删除"); location.hash = "#/jobs"; };
  };
}

// ------------------------------------------------------------------ 启动
(async () => {
  try { await checkAuth(); hideAuth(); await startApp(); }
  catch (e) { showAuth(); }
})();
