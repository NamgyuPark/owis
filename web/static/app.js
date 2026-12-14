const state = { lines: [], jobs: [], line: "Cajun", tab: "work", job: null, link: null };

const $ = (id) => document.getElementById(id);

function fmt(n) { return Number(n).toLocaleString("ko-KR"); }

function lineById(id) { return state.lines.find((x) => x.id === id); }

function supported(job, lineId) { return job.lines.includes(lineId); }

function linkKey(link) {
  if (!link) return "";
  return [link.mode, link.port, link.vin, link.vehicleId, link.pack, link.note].join("|");
}

function paintChip() {
  const link = state.link;
  const chip = $("link");
  if (!link) return;
  chip.title = link.note || "";
  if (link.mode === "live") {
    chip.textContent = "실차 연결 · " + (link.vehicleTitle || link.model);
    chip.className = "chip live";
  } else if (link.adapter && link.vin) {
    chip.textContent = "차 인식 · 팩 없음";
    chip.className = "chip car";
  } else if (link.adapter) {
    chip.textContent = "어댑터 연결 · 차량 응답 없음";
    chip.className = "chip car";
  } else {
    chip.textContent = link.cli ? "어댑터 없음 · 데모" : "어댑터 없음 · CLI 없음";
    chip.className = "chip wait";
  }
}

function applyLink(link) {
  const prevVin = state.link && state.link.vin;
  const prevKey = linkKey(state.link);
  state.link = link;
  paintChip();
  if (link.vehicleId && link.vin && link.vin !== prevVin) state.line = link.vehicleId;
  if (linkKey(link) !== prevKey && state.tab === "work" && !$("sheet").open) {
    renderLines();
    renderStage();
  }
}

async function refreshLink(fresh) {
  const url = fresh ? "/api/link?fresh=1" : "/api/link";
  applyLink(await fetch(url).then((r) => r.json()));
}

async function load() {
  const cat = await fetch("/api/catalog").then((r) => r.json());
  state.lines = cat.lines;
  state.jobs = cat.jobs;
  $("link").onclick = () => refreshLink(true);
  renderLines();
  renderStage();
  renderMatrix();
  await refreshLink(true);
  setInterval(() => refreshLink(false).catch(() => {}), 1000);
}

function renderLines() {
  const q = $("q").value.trim().toLowerCase();
  $("lines").innerHTML = "";
  state.lines.filter((line) => {
    const blob = (line.title + " " + line.years + " " + line.id + " " + line.vin.join(" ")).toLowerCase();
    return !q || blob.includes(q);
  }).forEach((line) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "line" + (line.id === state.line ? " on" : "");
    btn.innerHTML = "<strong>" + line.title + "</strong><span>" + line.years + " · 작업 " + line.jobs + "개</span>";
    btn.onclick = () => { state.line = line.id; renderLines(); renderStage(); };
    $("lines").appendChild(btn);
  });
}

function renderStage() {
  const line = lineById(state.line);
  const hero = $("hero");
  const sfd = line.sfd_line ? "코딩은 SFD 토큰" : (line.sfd_units ? "SFD 유닛 " + line.sfd_units : "SFD 없음");
  const linked = state.link && state.link.vin && state.link.vehicleId && state.link.vehicleId !== line.id
    ? " 연결된 차량은 " + state.link.vehicleTitle + " 입니다." : "";
  const scanLabel = state.link && state.link.mode === "live" && state.link.vehicleId === line.id ? "고장 스캔" : "고장 스캔 미리보기";
  hero.innerHTML =
    "<p class='kicker'>" + line.id + " · VIN " + (line.vin.join(", ") || "자동 선택 없음") + "</p>" +
    "<h1>" + line.title + "</h1>" +
    "<p class='note'>" + line.years + (line.note ? " · " + line.note : "") + linked + "</p>" +
    "<div class='stats'>" +
      "<span>제어기 " + line.ecu + "</span>" +
      "<span>기능 " + fmt(line.functions) + "</span>" +
      "<span>라이브 " + fmt(line.live) + "</span>" +
      "<span>루틴 " + fmt(line.routines) + "</span>" +
      "<span>코딩 " + fmt(line.coding) + "</span>" +
      "<span>고장코드 " + fmt(line.dtc) + "</span>" +
      "<span>버스 " + line.bus + "</span>" +
      "<span class='" + (line.sfd_line ? "bad" : "") + "'>" + sfd + "</span>" +
    "</div>" +
    "<div class='hero-actions'><button type='button' id='scan' class='primary'>" + scanLabel + "</button></div>";
  $("scan").onclick = () => openJob({ id: "scan", ko: "전체 고장 스캔", en: "Scan", desc: "모든 제어기의 고장 기억을 읽습니다. 어댑터가 없으면 이 차종에 정의된 규모만 보여 주고, Panamera 970만 시뮬레이터가 실제로 응답합니다.", steps: ["VIN 확인", "장착된 제어기 고장 기억 읽기"], safety: "점화 ON, 엔진 OFF. 데모에서는 차량에 요청하지 않습니다.", lines: state.lines.map((x) => x.id) });
  const showAll = $("all-jobs").checked;
  const box = $("jobs");
  box.innerHTML = "";
  state.jobs.forEach((job) => {
    const ok = supported(job, line.id);
    if (!ok && !showAll) return;
    const card = document.createElement("article");
    card.className = "job" + (ok ? "" : " off");
    card.innerHTML =
      "<div class='row'><h3>" + job.ko + "</h3><span class='badge'>" + (ok ? "지원" : "없음") + "</span></div>" +
      "<p>" + job.desc + "</p>" +
      "<div class='row'><span class='badge'>" + job.en + "</span><button type='button'" + (ok ? "" : " disabled") + ">" + (ok ? "실행" : "이 차종 아님") + "</button></div>";
    card.querySelector("button").onclick = () => openJob(job);
    box.appendChild(card);
  });
}

function runLabel(job) {
  const link = state.link;
  if (link && link.mode === "live" && link.vehicleId === state.line) return "차량으로 실행";
  if (link && link.adapter) return "실차 확인";
  if (state.line === "G1" && (job.id === "oil_service_reset" || job.id === "scan") && link && link.cli) return "시뮬레이터로 실행";
  return "미리보기로 실행";
}

function openJob(job) {
  state.job = job;
  const line = lineById(state.line);
  $("sheet-kicker").textContent = line.title;
  $("sheet-title").textContent = job.ko;
  $("sheet-desc").textContent = job.desc;
  $("sheet-steps").innerHTML = job.steps.map((s) => "<li>" + s + "</li>").join("");
  $("sheet-safety").textContent = job.safety;
  const inputs = $("sheet-inputs");
  inputs.innerHTML = "";
  (job.inputs || []).forEach((field) => {
    const label = document.createElement("label");
    label.textContent = field.label;
    let el;
    if (field.type === "select") {
      el = document.createElement("select");
      field.options.forEach((opt) => {
        const o = document.createElement("option");
        o.textContent = opt;
        el.appendChild(o);
      });
    } else {
      el = document.createElement("input");
      el.type = field.type === "number" ? "number" : "text";
      if (field.type === "number") el.step = "any";
      el.value = field.value == null ? "" : field.value;
    }
    el.name = field.id;
    label.appendChild(el);
    inputs.appendChild(label);
  });
  const log = $("sheet-log");
  log.hidden = true;
  log.textContent = "";
  $("sheet-run").textContent = runLabel(job);
  $("sheet").showModal();
}

async function runJob(event) {
  event.preventDefault();
  const job = state.job;
  const data = new FormData(event.target);
  const inputs = {};
  (job.inputs || []).forEach((field) => { inputs[field.id] = data.get(field.id); });
  const button = $("sheet-run");
  button.disabled = true;
  const log = $("sheet-log");
  log.hidden = false;
  log.textContent = "실행 중…";
  try {
    const res = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ line: state.line, job: job.id, inputs }),
    });
    const body = await res.json();
    log.textContent = body.log || "(출력 없음)";
  } catch (err) {
    log.textContent = "화면에서 서버에 닿지 못했습니다.\n" + err;
  } finally {
    button.disabled = false;
  }
}

function renderMatrix() {
  const head = "<tr><th>작업</th>" + state.lines.map((l) => "<th>" + l.id + "</th>").join("") + "</tr>";
  const rows = state.jobs.map((job) =>
    "<tr><td>" + job.ko + "</td>" + state.lines.map((l) => "<td class='" + (supported(job, l.id) ? "yes" : "") + "'>" + (supported(job, l.id) ? "있음" : "") + "</td>").join("") + "</tr>"
  ).join("");
  $("matrix").innerHTML = "<table>" + head + rows + "</table>";
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.onclick = () => {
    state.tab = btn.dataset.tab;
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b === btn));
    $("work").classList.toggle("hidden", state.tab !== "work");
    $("matrix").classList.toggle("hidden", state.tab !== "matrix");
  };
});
$("q").addEventListener("input", renderLines);
$("all-jobs").addEventListener("change", renderStage);
$("sheet-close").onclick = () => $("sheet").close();
$("sheet-form").addEventListener("submit", runJob);
load();
