/* 实验报告工作台前端：零依赖，全部数据走 /api。 */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const state = {
  task: "gen",
  files: {},          // field -> {name, data}
  job: null,
  cursor: 0,
  timer: null,
  busy: false,
};

/* ---------------- 启动 ---------------- */

async function boot() {
  bindTabs();
  bindDrops();
  bindButtons();
  bindViewer();
  await loadState();
  await restoreLast();
}

/* 上次跑过什么就摆出来，省得每次刷新都空着 */
async function restoreLast() {
  try {
    const { jobs } = await (await fetch("/api/jobs")).json();
    const last = jobs.find((j) => (j.files || []).length) || jobs[0];
    if (!last) return;
    state.job = last.id;
    state.cursor = 0;
    $("#cmdline").textContent = last.cmd;
    $("#cmdline").title = last.cmd;
    $("#log").textContent = "";
    $("#log").dataset.cleared = "1";
    logLine(`上次的任务（${last.status === "done" ? "已完成" : last.status}）：点「生成报告」可以再跑一次。`, "dim");
    const j = await (await fetch(`/api/job/${last.id}?after=0`)).json();
    (j.lines || []).forEach((l) => logLine(l, classify(l)));
    state.cursor = j.cursor || 0;
    renderFiles(j.files || []);
    readScore(j.lines || []);
  } catch { /* 没有历史就算了 */ }
}

async function loadState() {
  try {
    const s = await (await fetch("/api/state")).json();
    paintStatus(s);
    fillProfiles(s.profiles || {});
    fillSpecs(s.specs || []);
    fillMeta(s.meta || {});
    $("#foot-left").textContent = `LRG v${s.version} · Python ${s.python} · ${s.root}`;
  } catch (e) {
    logLine("无法连接服务端：" + e.message, "err");
  }
}

function paintStatus(s) {
  const dot = (k) => $(`.dot[data-k="${k}"]`);
  dot("llm").className = "dot " + (s.llm.ok ? "on" : "off");
  $("#st-llm").textContent = s.llm.ok ? "模型已连接" : "仅离线模式";
  dot("java").className = "dot " + (s.java.ok ? "on" : "off");
  $("#st-java").textContent = s.java.ok ? "Java 可用（能渲染 .circ）" : "无 Java（不能出电路图）";
  const fmts = Object.entries(s.formats || {}).filter(([, v]) => v).map(([k]) => k.toUpperCase());
  dot("fmt").className = "dot " + (fmts.length ? "on" : "off");
  $("#st-fmt").textContent = "格式 " + (fmts.join("/") || "无");
  $("#llm-desc").textContent = "当前模型：" + s.llm.desc;
}

function fillProfiles(profiles) {
  const opts = Object.entries(profiles).map(([k, v]) => {
    const label = typeof v === "string" ? v : (v.label || k);
    return `<option value="${k}">${label}</option>`;
  }).join("");
  $$("select[id^=profile]").forEach((sel) => { sel.innerHTML = `<option value="">自动判断</option>` + opts; });
}

function fillSpecs(specs) {
  $("#specs").innerHTML = specs.map((s) => `
    <div class="spec"><b>${s.id}</b><span>${escapeHtml(s.title)}</span></div>`).join("")
    || `<p class="hint">没有内置题库。</p>`;
}

function fillMeta(meta) {
  const map = { name: "m-name", sid: "m-sid", grade: "m-grade", klass: "m-klass", teacher: "m-teacher", course: "m-course" };
  for (const [k, id] of Object.entries(map)) $("#" + id).value = meta[k] || "";
}

/* ---------------- 交互 ---------------- */

function bindTabs() {
  $$(".tab").forEach((btn) => btn.addEventListener("click", () => {
    $$(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    state.task = btn.dataset.task;
    $$(".tabbody").forEach((el) => el.classList.add("hidden"));
    const pane = $("#tab-" + state.task);
    if (pane) pane.classList.remove("hidden");
  }));
}

function bindDrops() {
  $$(".drop").forEach((zone) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = zone.dataset.accept || "";
    input.style.display = "none";
    zone.appendChild(input);

    zone.addEventListener("click", () => input.click());
    input.addEventListener("change", () => input.files[0] && takeFile(zone, input.files[0]));

    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => {
      e.preventDefault(); zone.classList.add("hover");
    }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => {
      e.preventDefault(); zone.classList.remove("hover");
    }));
    zone.addEventListener("drop", (e) => {
      const f = e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) takeFile(zone, f);
    });
  });
}

function takeFile(zone, file) {
  const field = zone.dataset.field;
  const reader = new FileReader();
  reader.onload = () => {
    state.files[field] = { name: file.name, data: String(reader.result) };
    zone.classList.add("has");
    let tag = zone.querySelector(".picked");
    if (!tag) { tag = document.createElement("div"); tag.className = "picked"; zone.appendChild(tag); }
    tag.textContent = `${file.name} · ${(file.size / 1024).toFixed(0)} KB`;
  };
  reader.readAsDataURL(file);
}

function bindButtons() {
  $$("[data-run]").forEach((btn) => btn.addEventListener("click", () => run(btn.dataset.run)));

  $("#copy-cmd").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("#cmdline").textContent);
      $("#copy-cmd").textContent = "已复制";
      setTimeout(() => ($("#copy-cmd").textContent = "复制命令"), 1200);
    } catch { /* 剪贴板被拒就静默 */ }
  });

  $("#save-meta").addEventListener("click", async () => {
    const meta = {};
    for (const [k, id] of Object.entries({ name: "m-name", sid: "m-sid", grade: "m-grade", klass: "m-klass", teacher: "m-teacher", course: "m-course" })) {
      meta[k] = $("#" + id).value.trim();
    }
    const r = await fetch("/api/meta", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ meta }) });
    const j = await r.json();
    logLine(j.ok ? `抬头信息已保存 → ${j.path}` : `保存失败：${j.error}`, j.ok ? "ok" : "err");
  });
}

function picked(id) {
  return $$(`#${id} input:checked`).map((c) => c.value);
}

/* ---------------- 提交作业 ---------------- */

async function run(task) {
  if (state.busy) { logLine("上一个任务还在跑，等它结束。", "dim"); return; }

  const body = { task, files: Object.entries(state.files).map(([field, f]) => ({ field, name: f.name, data: f.data })) };

  if (task === "gen") {
    body.goal = $("#goal").value.trim();
    body.profile = $("#profile").value;
    body.formats = picked("formats");
    body.audit = $("#do-audit").checked;
    body.offline = $("#offline").checked;
    body.out_name = ($("#outname").value.trim() || "报告.docx").replace(/\.docx$/i, "") + ".docx";
    if (!body.goal) { logLine("先写一句实验目标。", "err"); return; }
  }
  if (task === "audit") {
    body.profile = $("#profile-audit").value;
    if (!state.files.docx) { logLine("先上传要体检的 .docx。", "err"); return; }
  }
  if (task === "polish") {
    body.profile = $("#profile-polish").value;
    body.formats = picked("formats-polish");
    body.force = $("#force").checked;
    body.offline = $("#offline-polish").checked;
    if (!state.files.docx) { logLine("先上传要润色的 .docx。", "err"); return; }
  }
  if (task === "template") {
    body.profile = $("#profile-template").value;
    if (!state.files.template) { logLine("先上传模板 .docx。", "err"); return; }
  }
  if (task === "convert") {
    body.formats = picked("formats-convert");
    if (!state.files.docx) { logLine("先上传要转换的 .docx。", "err"); return; }
    if (!body.formats.length) { logLine("至少勾一种格式。", "err"); return; }
  }
  if (task === "llm" || task === "settings") {
    body.task = "llm";
  }

  setBusy(true);
  $("#log").textContent = "";
  $("#files").innerHTML = "";
  $("#score").hidden = true;
  logLine("提交中…", "dim");

  let res;
  try {
    res = await (await fetch("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  } catch (e) {
    logLine("提交失败：" + e.message, "err"); setBusy(false); return;
  }
  if (res.error) { logLine(res.error, "err"); setBusy(false); return; }

  state.job = res.job.id;
  state.cursor = 0;
  $("#cmdline").textContent = res.job.cmd;
  $("#cmdline").title = res.job.cmd;
  poll();
}

function poll() {
  clearTimeout(state.timer);
  state.timer = setTimeout(async () => {
    if (!state.job) return;
    let j;
    try {
      j = await (await fetch(`/api/job/${state.job}?after=${state.cursor}`)).json();
    } catch {
      state.timer = setTimeout(poll, 1200);
      return;
    }
    if (j.error) { logLine(j.error, "err"); setBusy(false); return; }

    (j.lines || []).forEach((l) => logLine(l, classify(l)));
    state.cursor = j.cursor || state.cursor;
    renderFiles(j.files || []);
    readScore(j.lines || []);

    if (j.status === "done" || j.status === "error") {
      setBusy(false);
      if (j.status === "error") logLine(`任务失败（退出码 ${j.exit}）`, "err");
      else {
        logLine("—— 完成 ——", "ok");
        if (!(j.files || []).length) {
          logLine("这次没有产出文件：离线体检只出分数和改法，上面就是结果。", "dim");
        }
      }
      return;
    }
    state.timer = setTimeout(poll, 550);
  }, 450);
}

function classify(line) {
  if (/^\s*\[x\]|错误|失败|Traceback|Error|error:/.test(line)) return "err";
  if (/已生成|已导出|完成|通过|✓|OK /.test(line)) return "ok";
  if (/^\s*\[|^\s*#|等待|提交/.test(line)) return "dim";
  return "";
}

function logLine(text, cls) {
  const box = $("#log");
  if (box.dataset.cleared !== "1") { box.textContent = ""; box.dataset.cleared = "1"; }
  const span = document.createElement("span");
  if (cls) span.className = cls;
  span.textContent = text + "\n";
  box.appendChild(span);
  box.scrollTop = box.scrollHeight;
}

function setBusy(b) {
  state.busy = b;
  $$("[data-run]").forEach((btn) => (btn.disabled = b));
}

/* ---------------- 结果 ---------------- */

function renderFiles(files) {
  const box = $("#files");
  box.innerHTML = files.map((f) => `
    <a class="file" href="${f.url}${f.kind === "docx" ? "?dl=1" : ""}"
       data-kind="${f.kind}" data-url="${f.url}" data-name="${escapeHtml(f.name)}">
      <span class="ft ${f.kind}">${f.kind}</span>
      <span class="fn">${escapeHtml(f.name)}</span>
      <span class="fs">${human(f.size)}</span>
    </a>`).join("");
  $$(".file", box).forEach((a) => a.addEventListener("click", (e) => openViewer(e, a)));
}

function human(n) {
  if (n < 1024) return n + " B";
  if (n < 1024 * 1024) return (n / 1024).toFixed(0) + " KB";
  return (n / 1048576).toFixed(1) + " MB";
}

function readScore(lines) {
  const text = lines.join("\n");
  const m = text.match(/参考得分\s*(\d+)\s*\/\s*100/);
  const words = text.match(/总字数\s*(\d+)\s*字/);
  if (!m && !words) return;
  const score = m ? +m[1] : 0;
  $("#score").hidden = false;
  $("#ring-num").textContent = m ? score : "—";
  const ring = $("#ring");
  ring.className = "ring " + (score >= 85 ? "good" : score >= 65 ? "mid" : "bad");
  ring.style.background = `conic-gradient(var(--${score >= 85 ? "ok" : score >= 65 ? "warn" : "err"}) ${score * 3.6}deg, #e5eaf3 0deg)`;
  $("#score-title").textContent = m ? `体检得分 ${score} / 100` : "体检结果";
  const bits = [];
  if (words) bits.push(`总字数 ${words[1]} 字`);
  const imgs = text.match(/图片数:\s*(\d+)/);
  if (imgs) bits.push(`图片 ${imgs[1]} 张`);
  $("#score-sum").textContent = bits.join(" · ");
}

/* ---------------- 预览 ---------------- */

function bindViewer() {
  const wrap = document.createElement("div");
  wrap.className = "viewer hidden";
  wrap.innerHTML = `<div class="box"><div class="bar"><b></b>
      <span><a class="mini" download>下载</a> <button class="mini close">关闭</button></span></div>
      <div class="body" style="flex:1;display:flex;overflow:auto"></div></div>`;
  document.body.appendChild(wrap);
  wrap.addEventListener("click", (e) => { if (e.target === wrap || e.target.classList.contains("close")) hideViewer(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideViewer(); });
}

async function openViewer(e, a) {
  const kind = a.dataset.kind;
  if (kind === "docx") return;               // docx 直接下载
  e.preventDefault();
  const wrap = $(".viewer");
  $(".viewer .bar b").textContent = a.dataset.name;
  const dl = $(".viewer .bar a"); dl.href = a.dataset.url + "?dl=1"; dl.setAttribute("download", a.dataset.name);
  const body = $(".viewer .body");
  body.innerHTML = "";
  if (kind === "png" || kind === "jpg" || kind === "jpeg") {
    const img = document.createElement("img"); img.src = a.dataset.url; body.appendChild(img);
  } else if (kind === "pdf") {
    const iframe = document.createElement("iframe"); iframe.src = a.dataset.url; body.appendChild(iframe);
  } else {
    const text = await (await fetch(a.dataset.url)).text();
    const pre = document.createElement("pre");
    pre.style.cssText = "margin:0;padding:18px 22px;font:13px/1.7 ui-monospace,Consolas,monospace;white-space:pre-wrap;width:100%";
    pre.textContent = text; body.appendChild(pre);
  }
  wrap.classList.remove("hidden");
}

function hideViewer() { $(".viewer").classList.add("hidden"); }

/* ---------------- 杂 ---------------- */

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

boot();
