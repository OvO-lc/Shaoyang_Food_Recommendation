/* 邵阳美食个性化推荐系统 · 前端交互逻辑（原生 JS，无框架依赖） */
"use strict";

const CAT_COLORS = {
  "米粉": "#c0392b",
  "地方菜": "#e0802f",
  "小吃": "#c99a3f",
  "特产零售": "#3d8b5f",
  "其他": "#6b8fae",
};
const SPICY_OPTIONS = ["不限", "不辣", "微辣", "中辣", "重辣"];

const state = {
  meta: null,
  stores: [],
  storeMap: {},
  mapPoints: [],
  map: null,
  markerLayer: null,
  routeLayer: null,
  lastRec: null,
  spicy: "不限",
  tasteTags: new Set(),
  categories: new Set(),
  mapCats: new Set(),      // 地图品类筛选（空=全部）
  onlyRec: false,
  tableSearch: "",
  tableCat: "",
};

/* ---------------- 基础工具 ---------------- */
async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error("接口错误 " + res.status);
  return res.json();
}
function esc(s) {
  if (s === null || s === undefined) return "";
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function $(id) { return document.getElementById(id); }
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 2200);
}
function catColor(c) { return CAT_COLORS[c] || "#6b8fae"; }
function priceText(p) { return p === null || p === undefined ? "人均未公开" : "人均 ¥" + Math.round(p); }
function verifyPill(v) {
  if (v === "已核验") return '<span class="pill ok">已核验</span>';
  if (v === "部分核验") return '<span class="pill part">部分核验</span>';
  if (v === "无法核验") return '<span class="pill todo">无法核验</span>';
  return '<span class="pill todo">待核验</span>';
}

/* ---------------- 初始化 ---------------- */
async function init() {
  wireTabs();
  try {
    const [meta, mapData, storeData] = await Promise.all([
      api("/api/meta"), api("/api/map"), api("/api/stores"),
    ]);
    state.meta = meta;
    state.mapPoints = mapData.points;
    state.stores = storeData.stores;
    state.storeMap = {};
    state.stores.forEach((s) => (state.storeMap[s.store_id] = s));

    renderTopBadges();
    buildPrefControls();
    renderWeights(null);
    $("results-head").innerHTML =
      '<h2>推荐结果</h2><p class="muted">设置左侧偏好后点击「生成推荐」，结果按综合得分从高到低。</p>' +
      emptyState("🍜", "还没有推荐", "先选择你的口味偏好，再点击「生成推荐」");
  } catch (e) {
    console.error(e);
    $("app").innerHTML = '<div class="empty-state"><div class="big">⚠️</div>后端未连接，请先运行 <b>python run.py</b></div>';
  }
}

/* ---------------- 顶栏徽标 ---------------- */
function renderTopBadges() {
  const m = state.meta;
  const llm = m.llm_available
    ? '<span class="badge on">大模型: ' + esc(m.llm_model) + "</span>"
    : '<span class="badge off">大模型未配置 · 字段约束生成</span>';
  $("top-badges").innerHTML =
    '<span class="badge">' + esc(m.embedder) + "</span>" +
    '<span class="badge">样本 ' + m.stats.total + " 家</span>" +
    llm;
}

/* ---------------- 标签页切换 ---------------- */
function wireTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const name = btn.dataset.tab;
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      $("panel-" + name).classList.add("active");
      if (name === "map") ensureMap();
      if (name === "data") loadDataTab();
      if (name === "eval") loadEvalTab();
      if (name === "halluc") loadHallucTab();
      if (name === "about") loadAboutTab();
    });
  });
}

/* ---------------- 偏好控件 ---------------- */
function buildPrefControls() {
  // 辣度
  const seg = $("spicy-seg");
  seg.innerHTML = "";
  SPICY_OPTIONS.forEach((s) => {
    const b = document.createElement("button");
    b.textContent = s;
    if (s === state.spicy) b.classList.add("active");
    b.onclick = () => {
      state.spicy = s;
      [...seg.children].forEach((c) => c.classList.remove("active"));
      b.classList.add("active");
    };
    seg.appendChild(b);
  });
  // 口味标签
  const tc = $("taste-chips");
  tc.innerHTML = "";
  state.meta.taste_tags.forEach((t) => {
    const c = document.createElement("span");
    c.className = "chip";
    c.textContent = t;
    c.onclick = () => {
      if (state.tasteTags.has(t)) { state.tasteTags.delete(t); c.classList.remove("active"); }
      else { state.tasteTags.add(t); c.classList.add("active"); }
    };
    tc.appendChild(c);
  });
  // 品类
  const cc = $("category-chips");
  cc.innerHTML = "";
  state.meta.categories.forEach((t) => {
    const c = document.createElement("span");
    c.className = "chip";
    c.textContent = t;
    c.onclick = () => {
      if (state.categories.has(t)) { state.categories.delete(t); c.classList.remove("active"); }
      else { state.categories.add(t); c.classList.add("active"); }
    };
    cc.appendChild(c);
  });
  // 预算
  $("budget").oninput = (e) => {
    const v = Number(e.target.value);
    $("budget-val").textContent = v === 0 ? "不限" : "¥" + v;
  };
  // 性价比
  $("value-priority").oninput = (e) => {
    const v = Number(e.target.value);
    $("value-val").textContent = v <= 25 ? "重口味契合" : v >= 75 ? "重性价比" : "均衡(" + v + ")";
  };
  $("btn-recommend").onclick = doRecommend;
  $("btn-reset").onclick = resetPrefs;
}

function resetPrefs() {
  state.spicy = "不限";
  state.tasteTags.clear();
  state.categories.clear();
  buildPrefControls();
  $("budget").value = 0; $("budget-val").textContent = "不限";
  $("value-priority").value = 50; $("value-val").textContent = "均衡";
  $("free-text").value = "";
}

function emptyState(icon, title, sub) {
  return '<div class="empty-state"><div class="big">' + icon + '</div><b>' + esc(title) + "</b>" +
    '<p class="muted">' + esc(sub) + "</p></div>";
}

/* ---------------- 推荐 ---------------- */
async function doRecommend() {
  const btn = $("btn-recommend");
  btn.disabled = true;
  btn.textContent = "计算中…";
  const payload = {
    spiciness: state.spicy,
    taste_tags: [...state.tasteTags],
    categories: [...state.categories],
    budget: Number($("budget").value),
    value_priority: Number($("value-priority").value) / 100,
    free_text: $("free-text").value.trim(),
    top_n: 12,
  };
  try {
    const data = await api("/api/recommend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.lastRec = data;
    renderResults(data);
    updateMapForRec(data);
    if (data.results.length) toast("已生成 " + data.results.length + " 条推荐");
    else toast("没有符合条件的门店，试试放宽预算或品类");
  } catch (e) {
    console.error(e);
    toast("推荐失败：" + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "生成推荐";
  }
}

function renderResults(data) {
  $("results-head").innerHTML =
    '<h2>推荐结果 <span class="muted small">（' + data.results.length + " 家 · 候选 " + data.candidates + " 家）</span></h2>" +
    '<p class="muted small">' + esc(data.query_text ? "偏好语义：" + data.query_text : "已按综合得分排序") +
    (data.excluded_over_budget ? " · 因超预算排除 " + data.excluded_over_budget + " 家" : "") +
    (data.excluded_category ? " · 因品类不符排除 " + data.excluded_category + " 家" : "") + "</p>";

  renderWeights(data.weights);
  const grid = $("result-grid");
  if (!data.results.length) {
    grid.innerHTML = emptyState("🥲", "没有匹配的门店", "试着放宽预算上限、减少品类限制或调整口味标签");
    return;
  }
  grid.innerHTML = data.results.map((it, idx) => storeCard(it, idx)).join("");
  grid.querySelectorAll("[data-culture]").forEach((b) => (b.onclick = () => openCulture(b.dataset.culture)));
  grid.querySelectorAll("[data-locate]").forEach((b) => (b.onclick = () => locateOnMap(b.dataset.locate)));
}

function storeCard(it, idx) {
  const c = it.components;
  const rank = idx + 1;
  const rankCls = rank === 1 ? "rank-badge top1" : "rank-badge";
  const priceTag = it.price_known
    ? '<span class="tag price">人均 ¥' + Math.round(it.price) + "</span>"
    : '<span class="tag warn">价格待核验</span>';
  const spicyTag = it.spiciness_level && it.spiciness_level !== "未知"
    ? '<span class="tag spicy">' + esc(it.spiciness_level) + "</span>" : "";
  const tags = (it.tags || []).slice(0, 4).map((t) => '<span class="tag">' + esc(t) + "</span>").join("");
  const reasons = (it.reasons || []).map((r) => "<li>" + esc(r) + "</li>").join("");
  return (
    '<div class="store-card">' +
      '<div class="' + rankCls + '">TOP ' + rank + "</div>" +
      '<div class="card-top">' +
        "<div>" +
          '<div class="card-title">' + esc(it.store_name) + "</div>" +
          '<div class="card-sub">' + esc(it.food_name || it.food_category) + " · " + esc(it.district_county) +
            " · " + esc(it.food_category) + "</div>" +
        "</div>" +
        '<div class="score-ring" style="--p:' + it.score + '"><span>' + Math.round(it.score) + "<small>综合分</small></span></div>" +
      "</div>" +
      '<div class="tag-row">' + priceTag + spicyTag + tags + verifyPill(it.verification_status) + "</div>" +
      '<div class="bars">' +
        barLine("口味", c.taste, "taste") +
        barLine("辣度", c.spicy, "spicy") +
        barLine("性价比", c.value, "value") +
        barLine("风土", c.culture, "culture") +
      "</div>" +
      '<ul class="reasons">' + reasons + "</ul>" +
      '<div class="card-actions">' +
        '<button class="primary" data-culture="' + esc(it.store_id) + '">风土文化</button>' +
        '<button data-locate="' + esc(it.store_id) + '">地图定位</button>' +
      "</div>" +
    "</div>"
  );
}

function barLine(label, val, cls) {
  const pct = Math.max(0, Math.min(100, Math.round(val * 100)));
  return (
    '<div class="bar-line"><span>' + label + '</span>' +
    '<div class="bar-track"><div class="bar-fill ' + cls + '" style="width:' + pct + '%"></div></div>' +
    "<span>" + pct + "</span></div>"
  );
}

function renderWeights(weights) {
  const box = $("weights-bar");
  if (!weights) {
    box.innerHTML = ["口味语义", "辣度匹配", "性价比", "风土指数"]
      .map((n) => '<span class="weight-pill">' + n + "</span>").join("");
    return;
  }
  const map = { taste: "口味语义", spicy: "辣度匹配", value: "性价比", culture: "风土指数" };
  box.innerHTML = Object.keys(map)
    .map((k) => '<span class="weight-pill">' + map[k] + "权重 <b>" + Math.round(weights[k] * 100) + "%</b></span>")
    .join("");
}

/* ---------------- 文化弹窗 ---------------- */
async function openCulture(storeId) {
  const mask = $("modal-mask");
  $("modal-body").innerHTML = '<p class="muted">加载风土文化…</p>';
  mask.classList.add("show");
  try {
    const data = await api("/api/culture?store_id=" + encodeURIComponent(storeId));
    if (data.error) { $("modal-body").innerHTML = '<p class="muted">' + esc(data.error) + "</p>"; return; }
    const s = data.store;
    $("modal-body").innerHTML =
      "<h2>" + esc(s.store_name) + "</h2>" +
      '<div class="m-sub">' + esc(s.food_name || "") + " · " + esc(s.district_county) + " · " + esc(s.food_category) + "</div>" +
      '<div class="m-block"><h4>美食文化介绍 <span class="muted small">(' + esc(data.source) + ")</span></h4>" +
        '<div class="m-text">' + esc(data.text) + "</div></div>" +
      '<div class="m-block"><h4>门店信息</h4>' +
        '<div class="m-text" style="font-size:13px">' +
        "地址：" + esc(s.detailed_address || "未公开") + "<br>" +
        "人均：" + priceText(s.price) + "<br>" +
        "辣度：" + esc(s.spiciness_level || "未知") + "　营业：" + esc(s.business_status || "未知") + "<br>" +
        "核验：" + esc(s.verification_status) + "（" + esc(s.verification_date) + "）" +
        "</div></div>" +
      (s.tags && s.tags.length ? '<div class="m-block"><h4>口味标签</h4><div class="m-tags">' +
        s.tags.map((t) => '<span class="tag">' + esc(t) + "</span>").join("") + "</div></div>" : "") +
      '<div class="m-block"><h4>数据来源</h4><div class="m-sources">' +
        esc(s.source_name) + "<br>" + esc((s.source_url || "").split("；").join("　")) +
        "</div></div>";
  } catch (e) {
    $("modal-body").innerHTML = '<p class="muted">加载失败：' + esc(e.message) + "</p>";
  }
}
window.openCulture = openCulture;

function closeModal() { $("modal-mask").classList.remove("show"); }

/* ---------------- 地图 ---------------- */
function ensureMap() {
  if (state.map) { setTimeout(() => state.map.invalidateSize(), 120); return; }
  if (!window.L) {
    $("leaflet-map").innerHTML = '<div class="empty-state" style="margin:20px">' +
      '<div class="big">🗺️</div>地图库未能从 CDN 加载（可能离线）。<br>推荐、数据、评估等功能不受影响。</div>';
    return;
  }
  const map = L.map("leaflet-map", { zoomControl: true }).setView([27.24, 111.46], 9);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18, attribution: "© OpenStreetMap contributors",
  }).addTo(map);
  state.map = map;
  state.markerLayer = L.layerGroup().addTo(map);
  state.routeLayer = L.layerGroup().addTo(map);
  buildMapCatChips();
  renderMapLegend();
  drawMarkers();
  renderMapList();
  $("filter-only-rec").onchange = (e) => { state.onlyRec = e.target.checked; drawMarkers(); };
}

function buildMapCatChips() {
  const box = $("map-cat-chips");
  box.innerHTML = "";
  state.meta.categories.forEach((c) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = c;
    chip.style.borderColor = catColor(c);
    chip.onclick = () => {
      if (state.mapCats.has(c)) state.mapCats.delete(c); else state.mapCats.add(c);
      chip.classList.toggle("active");
      chip.style.background = state.mapCats.has(c) ? catColor(c) : "";
      chip.style.color = state.mapCats.has(c) ? "#fff" : "";
      drawMarkers();
    };
    box.appendChild(chip);
  });
}

function renderMapLegend() {
  $("map-legend").innerHTML = state.meta.categories
    .map((c) => '<span><i class="dot" style="background:' + catColor(c) + '"></i>' + esc(c) + "</span>")
    .join("");
}

function recIds() {
  return new Set((state.lastRec ? state.lastRec.results : []).map((r) => r.store_id));
}

function drawMarkers() {
  if (!state.map) return;
  state.markerLayer.clearLayers();
  const rec = recIds();
  const onlyRec = state.onlyRec && rec.size > 0;
  state.mapPoints.forEach((p) => {
    if (!p.has_coord) return;
    if (state.mapCats.size && !state.mapCats.has(p.category)) return;
    if (onlyRec && !rec.has(p.store_id)) return;
    const color = catColor(p.category);
    const isRec = rec.has(p.store_id);
    const marker = L.circleMarker([p.lat, p.lon], {
      radius: isRec ? 9 : 6,
      color: isRec ? "#b23a2e" : color,
      weight: isRec ? 3 : 1.5,
      fillColor: color,
      fillOpacity: isRec ? 0.9 : 0.65,
    });
    const price = p.price === null ? "人均未公开" : "人均 ¥" + Math.round(p.price);
    marker.bindPopup(
      '<div class="popup-title">' + esc(p.store_name) + "</div>" +
      '<div class="popup-row">' + esc(p.food_name || p.category) + " · " + esc(p.district) + "</div>" +
      '<div class="popup-row">' + price + " · 辣度 " + esc(p.spiciness_level) + "</div>" +
      '<div class="popup-row">' + esc(p.address || "") + "</div>" +
      '<div class="popup-row muted small">坐标：' + esc(p.coord_note) + "</div>" +
      '<div class="popup-row"><a href="#" onclick="openCulture(\'' + p.store_id + "');return false;\">查看风土文化 →</a></div>"
    );
    marker.addTo(state.markerLayer);
  });
}

function renderMapList() {
  const box = $("map-list");
  const rec = recIds();
  const list = state.mapPoints.slice().sort((a, b) => (rec.has(b.store_id) ? 1 : 0) - (rec.has(a.store_id) ? 1 : 0));
  box.innerHTML = list.map((p) => {
    const dis = p.has_coord ? "" : " no-coord";
    return '<div class="map-item' + dis + '" data-id="' + esc(p.store_id) + '">' +
      '<i class="mi-dot" style="background:' + catColor(p.category) + '"></i>' +
      '<div class="mi-body"><div class="mi-name">' + esc(p.store_name) + (rec.has(p.store_id) ? " ★" : "") + "</div>" +
      '<div class="mi-meta">' + esc(p.district) + " · " + esc(p.category) + (p.has_coord ? "" : " · 无坐标") + "</div></div></div>";
  }).join("");
  box.querySelectorAll(".map-item").forEach((el) => {
    el.onclick = () => {
      const id = el.dataset.id;
      const p = state.mapPoints.find((x) => x.store_id === id);
      if (p && p.has_coord && state.map) state.map.setView([p.lat, p.lon], 14);
      openCulture(id);
    };
  });
}

function locateOnMap(storeId) {
  document.querySelector('.tab[data-tab="map"]').click();
  setTimeout(() => {
    const p = state.mapPoints.find((x) => x.store_id === storeId);
    if (p && p.has_coord && state.map) state.map.setView([p.lat, p.lon], 15);
    else toast("该门店暂无坐标，无法在地图定位");
  }, 260);
}

function updateMapForRec(data) {
  renderMapList();
  if (state.map) drawMarkers();
  // 绘制路线
  const route = data.route;
  const rbox = $("route-box");
  if (!route || !route.ordered || route.ordered.length < 2) {
    if (state.routeLayer) state.routeLayer.clearLayers();
    rbox.innerHTML = '<p class="muted small">推荐门店中带坐标的不足两家，暂无法生成游览路线。</p>';
    return;
  }
  if (state.map && state.routeLayer) {
    state.routeLayer.clearLayers();
    const latlngs = route.ordered.map((o) => [o.lat, o.lon]);
    L.polyline(latlngs, { color: "#b23a2e", weight: 4, opacity: 0.75, dashArray: "8,7" }).addTo(state.routeLayer);
    route.ordered.forEach((o, i) => {
      L.marker([o.lat, o.lon], {
        icon: L.divIcon({ className: "", html: '<div class="route-tag">' + (i + 1) + "</div>", iconSize: [20, 20] }),
      }).addTo(state.routeLayer);
    });
    state.map.fitBounds(latlngs, { padding: [40, 40] });
  }
  rbox.innerHTML =
    '<h4 style="margin:0 0 6px;font-size:13px;color:var(--orange)">🍜 个性化游览路线</h4>' +
    '<p>串联 <b>' + route.ordered.length + "</b> 家带坐标的推荐门店，直线总里程约 " +
    '<span class="route-km">' + route.total_km + " 公里</span>。</p>" +
    '<p class="muted small">' + esc(route.note || "") + "</p>" +
    '<p class="small">建议顺序：' +
    route.ordered.map((o, i) => (i + 1) + ". " + esc(o.store_name)).join("　") + "</p>";
}

/* ---------------- 数据看板 ---------------- */
let dataLoaded = false;
function loadDataTab() {
  if (dataLoaded) return;
  dataLoaded = true;
  const st = state.meta.stats;
  $("kpi-row").innerHTML = [
    kpi(st.total, "收录门店", "覆盖 " + Object.keys(st.by_district).length + " 个区县"),
    kpi(st.by_category["米粉"] || 0, "米粉门店", "本地早餐/夜宵灵魂"),
    kpi(st.coverage.price.rate + "%", "人均价格覆盖率", st.coverage.price.count + " / " + st.total + " 家"),
    kpi(st.coverage.coord.rate + "%", "坐标覆盖率", st.coverage.coord.count + " / " + st.total + " 家"),
    kpi(st.coverage.culture.rate + "%", "风土背景覆盖率", st.coverage.culture.count + " / " + st.total + " 家"),
  ].join("");
  hbar("chart-category", st.by_category, "");
  hbar("chart-district", st.by_district, "blue");
  hbar("chart-verify", st.by_verification, "gold");
  const cov = {
    "人均价格": st.coverage.price.rate,
    "坐标": st.coverage.coord.rate,
    "风土背景": st.coverage.culture.rate,
  };
  hbar("chart-coverage", cov, "green", "%");
  buildTable();
}

function kpi(num, label, sub) {
  return '<div class="kpi"><div class="kpi-num">' + esc(num) + '</div><div class="kpi-label">' + esc(label) +
    '</div><div class="kpi-sub">' + esc(sub) + "</div></div>";
}

function hbar(id, obj, cls, suffix) {
  const entries = Object.entries(obj).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map((e) => e[1]));
  const rows = entries.map(([k, v]) => {
    const pct = Math.round((v / max) * 100);
    const label = suffix === "%" ? v + "%" : v;
    return '<div class="hbar-row"><span>' + esc(k) + '</span><div class="hbar-track">' +
      '<div class="hbar-fill ' + cls + '" style="width:' + pct + '%"></div></div><span>' + label + "</span></div>";
  }).join("");
  $(id).innerHTML = '<div class="hbar">' + rows + "</div>";
}

function buildTable() {
  const search = state.tableSearch.toLowerCase();
  const rows = state.stores.filter((s) => {
    if (state.tableCat && s.food_category !== state.tableCat) return false;
    if (!search) return true;
    return (s.store_name + s.district_county + s.food_name + s.signature_dishes + s.tags.join(""))
      .toLowerCase().includes(search);
  });
  const thead = "<tr><th>编号</th><th>门店</th><th>品类</th><th>区县</th><th>人均</th><th>辣度</th><th>代表菜品</th><th>核验</th></tr>";
  const tbody = rows.map((s) =>
    '<tr data-id="' + esc(s.store_id) + '"><td>' + esc(s.store_id) + "</td><td><b>" + esc(s.store_name) + "</b></td>" +
    '<td><span class="pill cat">' + esc(s.food_category) + "</span></td><td>" + esc(s.district_county) + "</td>" +
    "<td>" + (s.price === null ? "—" : "¥" + Math.round(s.price)) + "</td><td>" + esc(s.spiciness_level) + "</td>" +
    '<td style="max-width:220px;overflow:hidden;text-overflow:ellipsis">' + esc(s.food_name || s.signature_dishes || "—") + "</td>" +
    "<td>" + verifyPill(s.verification_status) + "</td></tr>"
  ).join("");
  const table = $("store-table");
  table.querySelector("thead").innerHTML = thead;
  table.querySelector("tbody").innerHTML = tbody || '<tr><td colspan="8" class="muted">无匹配记录</td></tr>';
  table.querySelectorAll("tbody tr[data-id]").forEach((tr) => (tr.onclick = () => openCulture(tr.dataset.id)));
  // 品类下拉
  const sel = $("table-cat");
  if (!sel.options.length) {
    sel.innerHTML = '<option value="">全部品类</option>' +
      state.meta.categories.map((c) => '<option value="' + c + '">' + c + "</option>").join("");
    sel.onchange = (e) => { state.tableCat = e.target.value; buildTable(); };
    $("table-search").oninput = (e) => { state.tableSearch = e.target.value; buildTable(); };
  }
}

/* ---------------- 对照实验 ---------------- */
let evalLoaded = false;
function loadEvalTab() {
  if (evalLoaded) return;
  evalLoaded = true;
  api("/api/evaluation").then((d) => {
    $("eval-metric").textContent = d.metric + "；共 " + d.query_count + " 组画像，K=" + d.k;
    renderEvalTable(d);
    renderEvalChart(d);
    $("eval-caveat").innerHTML = "<b>说明：</b>" + esc(d.caveat);
    renderPerQuery(d);
  }).catch((e) => ($("eval-metric").textContent = "加载失败：" + e.message));
}

function renderEvalTable(d) {
  const methods = Object.keys(d.summary);
  const thead = "<tr><th>方法</th><th>P@5</th><th>R@5</th><th>NDCG@5</th><th>MRR</th><th>Top5性价比</th><th>Top5风土</th></tr>";
  const tbody = methods.map((k) => {
    const s = d.summary[k];
    const hi = k === "full" ? 'style="background:#fdf0ec"' : "";
    return "<tr " + hi + "><td><b>" + esc(s.label) + "</b></td><td>" + s["P@5"] + "</td><td>" + s["R@5"] +
      "</td><td>" + s["NDCG@5"] + "</td><td>" + s["MRR"] + "</td><td>" + s.avg_value + "</td><td>" + s.avg_culture + "</td></tr>";
  }).join("");
  $("eval-table").querySelector("thead").innerHTML = thead;
  $("eval-table").querySelector("tbody").innerHTML = tbody;
}

function renderEvalChart(d) {
  const metrics = [["P@5", "P@5"], ["R@5", "R@5"], ["NDCG@5", "NDCG@5"], ["avg_value", "Top5性价比"], ["avg_culture", "Top5风土"]];
  const methods = ["keyword", "vector", "full", "random"];
  const colors = { keyword: "#6b8fae", vector: "#c99a3f", full: "#b23a2e", random: "#b8b0a4" };
  const legend = '<div class="eval-legend">' + methods.map((m) =>
    '<span><i class="dot" style="background:' + colors[m] + '"></i>' + esc(d.summary[m].label) + "</span>").join("") + "</div>";
  const groups = metrics.map(([mk, label]) => {
    const max = Math.max(1, ...methods.map((m) => d.summary[m][mk]));
    const rows = methods.map((m) => {
      const v = d.summary[m][mk];
      const pct = Math.round((v / max) * 100);
      return '<div class="hbar-row" style="grid-template-columns:80px 1fr 52px"><span>' + esc(d.summary[m].label.slice(0, 8)) +
        '</span><div class="hbar-track"><div class="hbar-fill" style="width:' + pct + "%;background:" + colors[m] +
        '"></div></div><span>' + v + "</span></div>";
    }).join("");
    return '<div class="group-block"><div class="group-title">' + label + "</div>" + rows + "</div>";
  }).join("");
  $("chart-eval").innerHTML = legend + '<div class="grouped-bars">' + groups + "</div>";
}

function renderPerQuery(d) {
  const box = $("eval-perquery");
  box.innerHTML = d.per_query.map((row) => {
    const methods = ["keyword", "vector", "full", "random"].map((m) => {
      const mm = row.methods[m];
      const names = mm.top5.map((id) => (state.storeMap[id] ? state.storeMap[id].store_name : id)).join("、");
      return "<tr><td>" + esc(mm.label) + "</td><td>" + mm["P@5"] + "</td><td>" + mm["NDCG@5"] +
        '</td><td style="white-space:normal">' + esc(names) + "</td></tr>";
    }).join("");
    return '<details class="query-item"><summary>' + esc(row.id) + " · " + esc(row.desc) +
      '（相关 ' + row.relevant_count + " 家）</summary>" +
      '<div class="q-detail"><table><thead><tr><th>方法</th><th>P@5</th><th>NDCG@5</th><th>Top5 门店</th></tr></thead><tbody>' +
      methods + "</tbody></table></div></details>";
  }).join("");
}

/* ---------------- 幻觉校验 ---------------- */
let hallucLoaded = false;
function loadHallucTab() {
  if (hallucLoaded) return;
  hallucLoaded = true;
  api("/api/hallucination").then((d) => {
    $("halluc-def").textContent = d.definition + " 综合风险等级：" + d.overall_risk_level + "。";
    const colors = { "低": "#3d8b5f", "中": "#c99a3f", "高": "#b23a2e" };
    $("risk-row").innerHTML = d.scenarios.map((s) => {
      const c = colors[s.level] || "#b23a2e";
      return '<div class="risk-card"><h3>' + esc(s.name) + "</h3>" +
        '<div class="gauge-wrap"><div class="gauge" style="--gp:' + s.risk_rate + ";--gc:" + c + '">' +
        '<div class="gv">' + s.risk_rate + '%<small>幻觉率</small></div></div>' +
        '<div class="risk-info">风险等级：<span class="level-tag level-' + s.level + '">' + s.level + "</span><br>" +
        "陈述总数 " + s.claims_total + "，无依据 " + s.unsupported + " 条。<br><span class=\"muted\">" + esc(s.note) + "</span></div></div></div>";
    }).join("");
    $("scheme-list").innerHTML = d.validation_scheme
      .map((s) => "<li><b>" + esc(s.name) + "</b>：" + esc(s.detail) + "</li>").join("");
    const thead = "<tr><th>门店</th><th>陈述</th><th>类型</th><th>校验依据</th><th>判定</th></tr>";
    const tbody = d.sample_claims.map((c) =>
      "<tr><td>" + esc(c.store_name) + "</td><td>" + esc(c.claim) + "</td><td>" + esc(c.type) +
      "</td><td>" + esc(c.evidence) + "</td><td>" +
      (c.supported ? '<span class="pill ok">' + esc(c.verdict) + "</span>" : '<span class="pill todo">' + esc(c.verdict) + "</span>") +
      "</td></tr>").join("");
    $("claim-table").querySelector("thead").innerHTML = thead;
    $("claim-table").querySelector("tbody").innerHTML = tbody;
  }).catch((e) => ($("halluc-def").textContent = "加载失败：" + e.message));
}

/* ---------------- 关于 ---------------- */
let aboutLoaded = false;
function loadAboutTab() {
  if (aboutLoaded) return;
  aboutLoaded = true;
  $("about-tech").innerHTML = [
    "<b>向量嵌入：</b>" + esc(state.meta.embedder) + "；中文单字+二元组 TF-IDF 特征哈希，可选接入开源 bge 中文模型。",
    "<b>匹配打分：</b>口味语义相似度 + 辣度匹配 + 性价比 + 风土指数加权，权重随「性价比优先」动态调整。",
    "<b>风土保留：</b>风土指数奖励有真实文化背景的门店，抑制缺乏依据的「网红流水」推荐。",
    "<b>大模型：</b>" + (state.meta.llm_available ? "已接入 " + esc(state.meta.llm_model) : "未配置，使用字段约束模板生成（可离线）") + "。",
    "<b>幻觉校验：</b>逐条 claim 与数据集字段对齐，量化幻觉率并提供七步校验方案。",
  ].map((x) => "<li>" + x + "</li>").join("");
  api("/api/references").then((d) => {
    $("ref-list").innerHTML = d.references.map((r) =>
      '<li><span class="ref-type">' + esc(r.type) + "</span>" +
      (r.url ? '<a href="' + esc(r.url) + '" target="_blank" rel="noopener">' + esc(r.title) + "</a>" : esc(r.title)) +
      (r.note ? '<span class="muted"> — ' + esc(r.note) + "</span>" : "") + "</li>").join("");
  });
}

/* ---------------- 事件绑定 ---------------- */
document.addEventListener("DOMContentLoaded", () => {
  $("modal-close").onclick = closeModal;
  $("modal-mask").onclick = (e) => { if (e.target === $("modal-mask")) closeModal(); };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
  init();
});
