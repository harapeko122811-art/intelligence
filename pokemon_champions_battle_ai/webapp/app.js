/* PCBI web app: UI layer. All calculation runs in the pcbi Python package (Pyodide) via call(). */
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x, d = 0) => (x == null || isNaN(x) ? "-" : (x * 100).toFixed(d) + "%");
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
// Pyodide 0.27.7 is served from this artifact's own files (py/): the frame blocks fetch() to CDNs.
const PYO = new URL("py/", location.href).href;
const KEY = "pcbi.v1";
const APP_URL = "https://claude.ai/artifact/HQrRAPrxCk7WtZreXWLo16"; // this artifact's own page, for opening in an outside browser
const STAT_KEYS = ["hp", "atk", "def", "spa", "spd", "spe"];
const STAT_JA = { hp: "H", atk: "A", def: "B", spa: "C", spd: "D", spe: "S" };
const BOOST_JA = { atk: "攻撃", def: "防御", spa: "特攻", spd: "特防", spe: "素早" };
const STATUS = { "": "なし", brn: "やけど", par: "まひ", psn: "どく", tox: "もうどく", slp: "ねむり", frz: "こおり" };
const WEATHER = { "": "なし", Sun: "にほんばれ", Rain: "あめ", Sand: "すなあらし", Snow: "ゆき" };
const TERRAIN = { "": "なし", Electric: "エレキフィールド", Grassy: "グラスフィールド", Psychic: "サイコフィールド", Misty: "ミストフィールド" };
const STYLES = { balance: "バランス", offense: "攻撃的", defense: "防御的", hyper: "高速展開", cycle: "サイクル", anti_meta: "環境上位対策" };
const SCORE_JA = { type: "タイプ相性", offense: "攻撃", defense: "耐久", speed: "素早さ", synergy: "相互補完", meta: "対環境" };
const EVENTS = {
  crit_mine: "自分の急所", crit_received: "相手の急所", miss_mine: "自分の技が外れた", miss_opp: "相手の技が外れた",
  full_para_mine: "自分がしびれて動けない", full_para_opp: "相手がしびれて動けない",
  secondary_mine: "自分の追加効果発動", secondary_opp: "相手の追加効果発動", roll_high_opp: "相手の高乱数", roll_low_mine: "自分の低乱数",
};
const SIDE_KEYS = { reflect: "リフレクター", light_screen: "ひかりのかべ", aurora_veil: "オーロラベール", tailwind: "おいかぜ", stealth_rock: "ステルスロック", sticky_web: "ねばねばネット" };
const TYPE_COLOR = { Normal: "#8f918f", Fire: "#e62829", Water: "#2980ef", Electric: "#d9a400", Grass: "#3fa129", Ice: "#2fb3d6", Fighting: "#e07000",
  Poison: "#9141cb", Ground: "#915121", Flying: "#5d97d6", Psychic: "#ef4179", Bug: "#87961a", Rock: "#968e63", Ghost: "#704170",
  Dragon: "#5060e1", Dark: "#624d4e", Steel: "#4f8ea5", Fairy: "#d455d4", Stellar: "#40b5a5" };

// ------------------------------------------------------------------ app state (persisted locally)
const blankState = () => ({ tab: "team", more: "dex", team: [null, null, null, null, null, null], style: "balance", variants: [],
  opp6: ["", "", "", "", "", ""], sel: null, battle: null, dmg: { att: null, def: null, ac: { hp: 100, boosts: {} }, dc: { hp: 100, boosts: {} }, field: {} } });
let S = blankState();
try { const x = JSON.parse(localStorage.getItem(KEY) || "null"); if (x) S = Object.assign(blankState(), x); } catch (e) { /* storage unavailable */ }
function save() { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* ignore quota */ } }

// ------------------------------------------------------------------ backend (Pyodide worker / main thread / test HTTP)
const BE = { mode: "", worker: null, seq: 0, pending: new Map(), api: null };
const BOOT = { note: "", t0: Date.now(), lastStep: Date.now() };
function blog(t) {
  BOOT.lastStep = Date.now();
  const el = document.getElementById("bootlog"); if (!el) return;
  el.textContent += `${((Date.now() - BOOT.t0) / 1000).toFixed(1)}s ${t}\n`; el.scrollTop = el.scrollHeight;
}
document.addEventListener("securitypolicyviolation", (e) => blog("ブロック: " + e.violatedDirective + " " + e.blockedURI));
let G = null; // init metadata
function bootProgress(frac, msg) {
  const b = $("#bootbar"); if (b) b.style.width = Math.round(clamp(frac, 0.02, 1) * 100) + "%";
  if (msg) { const m = $("#bootmsg"); if (m) m.textContent = msg; }
}
function onProgress(p) {
  BOOT.lastStep = Date.now();
  const mb = (n) => (n / 1048576).toFixed(1);
  if (p.label === "Python 実行環境") bootProgress(0.12, "Python 実行環境を読み込んでいます…");
  else if (p.label === "SQLite") bootProgress(0.4, "データベース機能を読み込んでいます…");
  else if (p.label === "ゲームデータ") bootProgress(0.45 + 0.4 * Math.min(1, p.got / (p.total || 4.2e6)), `ゲームデータ ${mb(p.got)}${p.total ? " / " + mb(p.total) : ""} MB`);
  else if (p.label === "計算エンジン") bootProgress(0.9, "計算エンジンを展開しています…");
  else if (p.label === "構築") bootProgress(0.94, "データベースを組み立てています…");
}
function bootWorker(base) {
  return new Promise((resolve, reject) => {
    let w;
    blog("バックグラウンド起動を開始");
    try { w = new Worker(new URL("worker.js", location.href)); } catch (e) { blog("Worker 作成失敗: " + e.message); reject(e); return; }
    // The worker sends a heartbeat every few seconds. iOS can kill a memory-heavy worker without any
    // error event, so silence means it is gone: fall back to running on the page itself.
    let last = Date.now(), done = false;
    const watch = setInterval(() => {
      if (Date.now() - last > 75000) fail(new Error("計算エンジン（バックグラウンド）が応答しません"));
      else if (Date.now() - BOOT.lastStep > 90000) fail(new Error("バックグラウンドでの起動が90秒進みません"));
    }, 5000);
    const fail = (e) => { if (done) return; done = true; blog("中断: " + (e.message || e)); clearInterval(watch); w.terminate(); BE.worker = null; reject(e); };
    w.onerror = (e) => { blog("Worker エラー: " + (e.message || "?")); fail(new Error(e.message || "worker error")); };
    w.onmessage = (e) => {
      last = Date.now();
      const d = e.data;
      if (d.beat) return;
      if (d.log) { blog(d.log); return; }
      if (d.progress) { BOOT.lastStep = Date.now(); onProgress(d.progress); return; }
      const p = BE.pending.get(d.id);
      if (!p) return;
      BE.pending.delete(d.id);
      d.error ? p.reject(new Error(d.error)) : p.resolve(d.result);
    };
    BE.worker = w; BE.mode = "worker";
    const id = ++BE.seq;
    BE.pending.set(id, { resolve: (r) => { done = true; clearInterval(watch); resolve(r); }, reject: fail });
    w.postMessage({ id, type: "boot", indexURL: PYO, base });
  });
}
async function fetchBytes(url, label) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(label + " の取得に失敗しました (" + r.status + ")");
  const total = Number(r.headers.get("Content-Length")) || 0;
  if (!r.body || !r.body.getReader) return new Uint8Array(await r.arrayBuffer());
  const reader = r.body.getReader(); const chunks = []; let got = 0;
  for (;;) { const { done, value } = await reader.read(); if (done) break; chunks.push(value); got += value.length; onProgress({ label, got, total }); }
  const out = new Uint8Array(got); let o = 0; for (const c of chunks) { out.set(c, o); o += c.length; }
  return out;
}
async function bootMain(base) {
  BE.mode = "main";
  blog("通常モードで起動を開始");
  onProgress({ label: "Python 実行環境" });
  window.PCBI_PY.install(PYO, blog);
  if (!window.loadPyodide) await new Promise((res, rej) => { const s = document.createElement("script"); s.src = PYO + "pyodide.js"; s.onload = res; s.onerror = () => rej(new Error("Pyodide を読み込めませんでした（通信を確認してください）")); document.head.appendChild(s); });
  blog("M: pyodide.js 完了 → 実行環境を起動中");
  const py = await window.loadPyodide({ indexURL: PYO, stdout: (t) => blog("py: " + t), stderr: (t) => blog("py err: " + t) });
  blog("M: 実行環境 起動完了 " + py.version);
  onProgress({ label: "SQLite" });
  await py.loadPackage("sqlite3", { messageCallback: (t) => blog("pkg: " + t), errorCallback: (t) => blog("pkg err: " + t) });
  blog("M: sqlite3 完了");
  const db = await fetchBytes(base + "pcbi_db.json", "ゲームデータ");
  const src = JSON.parse(new TextDecoder().decode(await fetchBytes(base + "pcbi_src.json", "計算エンジン")));
  const dir = "/home/pyodide/app";
  py.FS.mkdirTree(dir + "/pcbi");
  py.FS.writeFile(dir + "/pcbi_db.json", db);
  for (const [path, text] of Object.entries(src)) py.FS.writeFile(dir + "/" + path, text);
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide/app')");
  BE.api = py.pyimport("pcbi.webapi");
  onProgress({ label: "構築" });
  await new Promise((r) => setTimeout(r, 30));
  return JSON.parse(BE.api.call("init_json", JSON.stringify([dir + "/pcbi_db.json", dir + "/pcbi.sqlite"])));
}
async function bootBackend() {
  if (window.PCBI_TEST_API) { BE.mode = "http"; return call("init"); }
  const base = new URL(".", location.href).href;
  try { return await bootWorker(base); }
  catch (e) {
    console.warn("worker unavailable, using main thread:", e);
    bootProgress(0.1, "別の方法で起動し直しています…（" + (e.message || e) + "）");
    BOOT.note = "通常モードで起動中（画面が一時的に止まることがあります）";
    BOOT.lastStep = Date.now();
    return Promise.race([bootMain(base), new Promise((_, rej) => {
      const iv = setInterval(() => { if (Date.now() - BOOT.lastStep > 150000) { clearInterval(iv); rej(new Error("通常モードでも150秒進みません")); } }, 5000);
    })]);
  }
}
async function call(name, ...args) {
  if (BE.mode === "http") {
    const r = await fetch(window.PCBI_TEST_API, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, args }) });
    const d = await r.json(); if (d.error) throw new Error(d.error); return d.result;
  }
  if (BE.mode === "worker") {
    return new Promise((resolve, reject) => { const id = ++BE.seq; BE.pending.set(id, { resolve, reject }); BE.worker.postMessage({ id, name, args }); });
  }
  await new Promise((r) => setTimeout(r, 30)); // let the busy indicator paint before blocking
  try { return JSON.parse(BE.api.call(name, JSON.stringify(args))); } catch (e) { throw new Error(String(e.message || e).split("\n").slice(-3).join(" ")); }
}
let busyN = 0, busyT = null;
async function run(msg, name, ...args) {
  busyN++; const t0 = Date.now(); $("#busy").classList.add("on");
  const tick = () => { $("#busymsg").textContent = `${msg}（${Math.round((Date.now() - t0) / 1000)}秒）`; };
  tick(); clearInterval(busyT); busyT = setInterval(tick, 1000);
  try { return await call(name, ...args); } catch (e) { toast(e.message || String(e), true); return null; }
  finally { if (--busyN <= 0) { busyN = 0; clearInterval(busyT); $("#busy").classList.remove("on"); } }
}
function toast(msg, bad) {
  const d = document.createElement("div"); d.className = bad ? "err" : "okbox"; d.setAttribute("role", "alert");
  d.style.cssText = "position:fixed;left:12px;right:12px;top:calc(64px + env(safe-area-inset-top));z-index:60;box-shadow:0 6px 20px rgba(0,0,0,.2)";
  d.textContent = msg; document.body.appendChild(d); setTimeout(() => d.remove(), bad ? 6000 : 2500);
}

// ------------------------------------------------------------------ saved records: per-user db capability, else this device
const Store = {
  db: null, uid: null, ready: null,
  init() {
    this.ready = (async () => {
      try {
        if (!window.claude || !window.claude.use) return;
        const [db, user] = await Promise.all([window.claude.use("db"), window.claude.use("user")]);
        const id = db && user ? await user.id() : null;
        if (db && id) { this.db = db; this.uid = id; }
      } catch (e) { this.db = null; }
    })();
    return this.ready;
  },
  where() { return this.db ? "アカウント（どの端末からでも同じデータ）" : "この端末のブラウザ内"; },
  col() { return this.db.collection("data/users/" + this.uid); },
  local() { try { return JSON.parse(localStorage.getItem(KEY + ".saved") || "{}"); } catch (e) { return {}; } },
  async list(prefix) {
    await this.ready;
    if (this.db) {
      try { const s = await this.col().get(); return s.docs.filter((d) => d.id.startsWith(prefix)).map((d) => ({ id: d.id, ...d.data() })).sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || "")); }
      catch (e) { toast("保存データを読み込めませんでした: " + (e.message || e.code), true); return []; }
    }
    const all = this.local();
    return Object.entries(all).filter(([k]) => k.startsWith(prefix)).map(([id, v]) => ({ id, ...v })).sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || ""));
  },
  async put(id, obj) {
    await this.ready;
    obj = { ...obj, saved_at: new Date().toISOString() };
    if (this.db) {
      try { await this.col().doc(id).set(JSON.parse(JSON.stringify(obj))); return true; }
      catch (e) { toast("保存できませんでした: " + (e.code === "quota_exceeded" ? "保存容量の上限です。古い記録を削除してください" : e.message || e.code), true); return false; }
    }
    const all = this.local(); all[id] = obj;
    try { localStorage.setItem(KEY + ".saved", JSON.stringify(all)); return true; } catch (e) { toast("端末の保存容量が不足しています", true); return false; }
  },
  async del(id) {
    await this.ready;
    if (this.db) { try { await this.col().doc(id).delete(); } catch (e) { toast("削除できませんでした", true); } return; }
    const all = this.local(); delete all[id]; localStorage.setItem(KEY + ".saved", JSON.stringify(all));
  },
};

// ------------------------------------------------------------------ name lookups
const N = { sp: {}, spBy: new Map(), item: {}, itemBy: new Map(), moveBy: new Map(), abilBy: new Map(), nat: {}, natBy: new Map(), learn: {} };
function indexMeta() {
  for (const s of G.species) { N.sp[s.id] = s; N.spBy.set(s.name, s.id); if (s.en) N.spBy.set(s.en.toLowerCase(), s.id); N.spBy.set(s.id, s.id); }
  for (const i of G.items) { N.item[i.id] = i; N.itemBy.set(i.name, i.id); if (i.en) N.itemBy.set(i.en.toLowerCase(), i.id); N.itemBy.set(i.id, i.id); }
  for (const [id, m] of Object.entries(G.moves)) { N.moveBy.set(m.name, id); if (m.en) N.moveBy.set(m.en.toLowerCase(), id); N.moveBy.set(id, id); }
  for (const [id, a] of Object.entries(G.abilities)) { N.abilBy.set(a, id); N.abilBy.set(id, id); }
  for (const n of G.natures) { N.nat[n.id] = n; N.natBy.set(n.name, n.id); N.natBy.set(n.id, n.id); }
  const dl = (id, opts) => { const d = document.createElement("datalist"); d.id = id; d.innerHTML = opts.map((o) => `<option value="${esc(o)}">`).join(""); document.body.appendChild(d); };
  dl("dl-species", G.species.filter((s) => !s.mega).sort((a, b) => (a.rank || 999) - (b.rank || 999)).map((s) => s.name));
  dl("dl-items", G.items.filter((i) => i.legal).map((i) => i.name));
  dl("dl-moves", Object.values(G.moves).filter((m) => m.legal).map((m) => m.name).sort());
}
// exact name first, then the same name ignoring katakana/hiragana, full/half width, case and spaces
function lookup(map, t) {
  if (t == null || t === "") return null; const x = String(t).trim();
  const d = map.get(x) || map.get(x.toLowerCase()); if (d) return d;
  if (!map.loose) { map.loose = new Map(); for (const [n, id] of map) if (!map.loose.has(kana(n))) map.loose.set(kana(n), id); }
  return map.loose.get(kana(x)) || null;
}
const spId = (t) => lookup(N.spBy, t);
const itemId = (t) => lookup(N.itemBy, t);
const moveId = (t) => lookup(N.moveBy, t);
const abilId = (t) => lookup(N.abilBy, t);
const natId = (t) => lookup(N.natBy, t);
const spName = (id) => (N.sp[id] ? N.sp[id].name : id || "");
const itemName = (id) => (N.item[id] ? N.item[id].name : id || "");
const moveName = (id) => (G.moves[id] ? G.moves[id].name : id || "");
const abilName = (id) => G.abilities[id] || id || "";
const natName = (id) => (N.nat[id] ? N.nat[id].name : id || "");
const typeChip = (t) => `<span class="chip" style="background:${TYPE_COLOR[t] || "#777"}">${esc(G.types[t] || t)}</span>`;
const chips = (types) => (types || []).map(typeChip).join("");
async function learnset(sid) { if (!N.learn[sid]) N.learn[sid] = (await call("learnset", sid)) || []; return N.learn[sid]; }
function setLine(s) {
  if (!s) return "";
  return [s.item ? itemName(s.item) : "持ち物なし", natName(s.nature), (s.moves || []).map(moveName).join("・")].filter(Boolean).join(" / ");
}
function spLine(sp) { return STAT_KEYS.map((k) => (sp && sp[k] ? STAT_JA[k] + sp[k] : "")).filter(Boolean).join(" ") || "SP未設定"; }
function meter(v, color) { const c = color || (v >= 0.6 ? "var(--ok)" : v >= 0.4 ? "var(--mid)" : "var(--bad)"); return `<div class="meter" role="img" aria-label="${pct(v)}"><i style="width:${clamp(v || 0, 0, 1) * 100}%;background:${c}"></i></div>`; }
function hpBar(p, lo, hi) {
  const c = p > 50 ? "var(--ok)" : p > 20 ? "var(--mid)" : "var(--bad)";
  let s = `<div class="hp" role="img" aria-label="HP ${Math.round(p)}%"><i style="width:${clamp(p, 0, 100)}%;background:${c}"></i>`;
  if (lo != null) { const a = clamp(p - hi, 0, 100), b = clamp(p - lo, 0, 100); s += `<s style="left:${a}%;width:${Math.max(0, b - a)}%"></s>`; }
  return s + "</div>";
}

// ------------------------------------------------------------------ input suggestions (datalist is unreliable on iOS)
// Normalises for matching: full/half width, case, katakana -> hiragana, spaces and middle dots ignored.
const kana = (t) => String(t || "").normalize("NFKC").toLowerCase()
  .replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60)).replace(/[\s・]/g, "");
const SG = { learn: [], box: null, input: null, items: [], idx: -1 };
function sgSource(kind, input) {
  if (kind === "species") return G.species.filter((s) => !s.mega).map((s) => ({ v: s.name, keys: [s.name, s.en || ""], sub: (s.rank ? `使用率${s.rank}位 ` : "") + s.types.map((t) => G.types[t] || t).join("/"), w: s.rank || 999, bad: !s.legal }));
  if (kind === "items") return G.items.filter((i) => i.legal).map((i) => ({ v: i.name, keys: [i.name, i.en || ""], sub: i.mega ? "メガストーン" : i.choice ? "こだわり系" : "", w: i.mega ? 600 : 500 }));
  const sid = input.dataset.sid;
  const ids = kind === "learn" && SG.learn.length ? SG.learn : sid && N.learn[sid] ? N.learn[sid] : Object.keys(G.moves).filter((m) => G.moves[m].legal);
  return ids.filter((m) => G.moves[m]).map((m) => { const x = G.moves[m]; return { v: x.name, keys: [x.name, x.en || ""], sub: `${x.cat === "Physical" ? "物理" : x.cat === "Special" ? "特殊" : "変化"}${x.power ? " 威力" + x.power : ""}`, w: 500, t: x.type }; });
}
function sgShow(input) {
  const kind = input.dataset.sg, q = kana(input.value);
  let list = sgSource(kind, input);
  if (q) {
    list = list.map((o) => {
      const ks = o.keys.map(kana), pre = ks.some((k) => k.startsWith(q)), inc = ks.some((k) => k.includes(q));
      return pre || inc ? { ...o, score: (pre ? 0 : 1000) + o.w } : null;
    }).filter(Boolean).sort((a, b) => a.score - b.score || a.v.length - b.v.length);
  } else if (kind === "species") list.sort((a, b) => a.w - b.w);
  else if (kind !== "learn" && !input.dataset.sid) list = []; // items / all moves: wait for the first letter
  list = list.slice(0, 8);
  if (!list.length || (list.length === 1 && list[0].v === input.value)) { sgHide(); return; }
  if (!SG.box) {
    SG.box = document.createElement("div"); SG.box.className = "sg"; SG.box.setAttribute("role", "listbox");
    document.body.appendChild(SG.box);
    SG.box.addEventListener("pointerdown", (e) => e.preventDefault()); // keep the input focused
    SG.box.addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) sgPick(b.dataset.v); });
  }
  SG.input = input; SG.items = list; SG.idx = -1;
  SG.box.innerHTML = list.map((o, i) => `<div role="option" data-v="${esc(o.v)}" id="sg-${i}"${o.bad ? ' class="bad"' : ""}>${o.t ? typeChip(o.t) : ""}<b>${esc(o.v)}</b><span>${esc(o.sub || "")}${o.bad ? " ・使用不可" : ""}</span></div>`).join("");
  const r = input.getBoundingClientRect(), below = window.innerHeight - r.bottom;
  SG.box.style.cssText = `display:block;left:${Math.max(8, Math.min(r.left, window.innerWidth - Math.max(r.width, 260) - 8))}px;width:${Math.max(r.width, 260)}px;` +
    (below > 280 || below > r.top ? `top:${r.bottom + 4}px;max-height:${Math.max(160, below - 16)}px` : `bottom:${window.innerHeight - r.top + 4}px;max-height:${Math.max(160, r.top - 16)}px`);
  input.setAttribute("aria-expanded", "true");
}
function sgHide() { if (SG.box) SG.box.style.display = "none"; if (SG.input) SG.input.setAttribute("aria-expanded", "false"); SG.input = null; }
function sgPick(v) { const inp = SG.input; if (!inp) return; inp.value = v; sgHide(); inp.dispatchEvent(new Event("change", { bubbles: true })); }
document.addEventListener("input", (e) => { if (e.target.dataset && e.target.dataset.sg) sgShow(e.target); });
document.addEventListener("focusin", (e) => {
  const t = e.target; if (!t.dataset || !t.dataset.sg) return;
  t.setAttribute("autocomplete", "off"); t.setAttribute("role", "combobox"); t.setAttribute("aria-autocomplete", "list");
  if (t.dataset.sid && !N.learn[t.dataset.sid]) learnset(t.dataset.sid).then(() => { if (document.activeElement === t) sgShow(t); });
  sgShow(t);
});
document.addEventListener("focusout", (e) => { if (e.target === SG.input) setTimeout(() => { if (SG.input && document.activeElement !== SG.input) sgHide(); }, 150); });
document.addEventListener("keydown", (e) => {
  if (!SG.input || e.target !== SG.input || !SG.box || SG.box.style.display === "none") return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault(); SG.idx = (SG.idx + (e.key === "ArrowDown" ? 1 : -1) + SG.items.length) % SG.items.length;
    $$(".sg [role=option]").forEach((o, i) => o.classList.toggle("on", i === SG.idx));
    SG.input.setAttribute("aria-activedescendant", "sg-" + SG.idx);
  } else if (e.key === "Enter" && SG.idx >= 0) { e.preventDefault(); sgPick(SG.items[SG.idx].v); }
  else if (e.key === "Escape") sgHide();
});
window.addEventListener("scroll", (e) => { if (SG.input && !(SG.box && SG.box.contains(e.target))) sgShow(SG.input); }, true);

// ------------------------------------------------------------------ sheet (modal)
let sheetClose = null;
function openSheet(html, onClose) {
  $("#sheetbox").innerHTML = html; $("#sheet").classList.add("on"); sheetClose = onClose || null;
  const f = $("#sheetbox input, #sheetbox select, #sheetbox button"); if (f) setTimeout(() => f.focus(), 30);
}
function closeSheet() { $("#sheet").classList.remove("on"); $("#sheetbox").innerHTML = ""; if (sheetClose) { const f = sheetClose; sheetClose = null; f(); } }
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#sheet").classList.contains("on")) closeSheet(); });
$("#sheet").addEventListener("click", (e) => { if (e.target.id === "sheet") closeSheet(); });

// in-page confirmation (window.confirm is blocked in the artifact frame)
function ask(msg, okLabel = "続ける") {
  return new Promise((resolve) => {
    const d = document.createElement("div"); d.className = "sheet on"; d.style.zIndex = 80; d.setAttribute("role", "alertdialog"); d.setAttribute("aria-modal", "true");
    d.innerHTML = `<div class="box" style="max-width:520px"><p style="white-space:pre-wrap;margin-top:0"></p><div class="row"><button class="ghost" data-a="0">やめる</button><button class="pri" data-a="1"></button></div></div>`;
    d.querySelector("p").textContent = msg; d.querySelector('[data-a="1"]').textContent = okLabel;
    const done = (v) => { d.remove(); resolve(v); };
    d.addEventListener("click", (e) => { if (e.target === d) done(false); else if (e.target.dataset.a) done(e.target.dataset.a === "1"); });
    document.body.appendChild(d); d.querySelector('[data-a="1"]').focus();
  });
}

// ------------------------------------------------------------------ set editor
function natureOptions(sel) {
  return G.natures.map((n) => `<option value="${esc(n.id)}"${n.id === sel ? " selected" : ""}>${esc(n.name)}${n.plus ? `（${STAT_JA[n.plus]}↑${STAT_JA[n.minus]}↓）` : ""}</option>`).join("");
}
function openSetEditor(set, title, onSave, extra) {
  set = JSON.parse(JSON.stringify(set || { species: "", ability: "", item: null, nature: "hardy", sp: {}, moves: [] }));
  openSheet(`<h2>${esc(title)}</h2>
  <div class="row"><div><label for="se-sp">ポケモン</label><input id="se-sp" data-sg="species" autocomplete="off" value="${esc(spName(set.species))}" placeholder="名前を入力（例: ガブリアス）"></div></div>
  <div id="se-info" class="muted" style="margin:6px 0"></div>
  <div class="row"><button id="se-likely" type="button">使用率上位の型を入れる</button></div>
  <div class="row" style="margin-top:8px">
    <div><label for="se-ab">特性</label><select id="se-ab"></select></div>
    <div><label for="se-it">持ち物</label><input id="se-it" data-sg="items" autocomplete="off" value="${esc(set.item ? itemName(set.item) : "")}" placeholder="なし"></div>
    <div><label for="se-na">性格</label><select id="se-na">${natureOptions(set.nature || "hardy")}</select></div>
  </div>
  <h3>SP（合計66・各32まで）<span id="se-spt" class="muted"></span></h3>
  <div class="sp-grid">${STAT_KEYS.map((k) => `<label for="se-s-${k}" class="sp-l">${STAT_JA[k]}</label><input type="range" id="se-r-${k}" min="0" max="32" step="1" value="${(set.sp || {})[k] || 0}" aria-label="${STAT_JA[k]} のSP"><input id="se-s-${k}" type="number" inputmode="numeric" min="0" max="32" value="${(set.sp || {})[k] || 0}">`).join("")}</div>
  <h3>技</h3><datalist id="dl-learn"></datalist>
  <div class="row">${[0, 1, 2, 3].map((i) => `<div><label for="se-m${i}">技${i + 1}</label><input id="se-m${i}" data-sg="learn" autocomplete="off" value="${esc(set.moves && set.moves[i] ? moveName(set.moves[i]) : "")}"></div>`).join("")}</div>
  <div id="se-stats" class="muted" style="margin:10px 0"></div><div id="se-err"></div>
  <div class="row" style="margin-top:12px">${extra ? `<button type="button" id="se-extra">${esc(extra.label)}</button>` : ""}<button type="button" class="ghost" id="se-cancel">閉じる</button><button type="button" class="pri" id="se-save">保存</button></div>`);
  const fillSpecies = async (sid, keepAbility) => {
    const s = N.sp[sid];
    if (!s) { $("#se-info").textContent = ""; $("#se-ab").innerHTML = ""; return; }
    $("#se-info").innerHTML = `${chips(s.types)} 種族値 ${STAT_KEYS.map((k) => STAT_JA[k] + s.base[k]).join(" ")}${s.rank ? ` ・使用率 ${s.rank}位` : ""}${s.legal ? "" : ' <b style="color:var(--bad)">現レギュで使用不可</b>'}`;
    $("#se-ab").innerHTML = s.abilities.map((a) => `<option value="${esc(a)}"${a === keepAbility ? " selected" : ""}>${esc(abilName(a))}</option>`).join("");
    const ls = await learnset(sid);
    SG.learn = ls;
    $("#dl-learn").innerHTML = ls.map((m) => `<option value="${esc(moveName(m))}">`).join("");
  };
  const read = () => {
    const errs = [];
    const sid = spId($("#se-sp").value);
    if (!sid) errs.push("ポケモン名を候補から選んでください");
    const it = $("#se-it").value.trim(); const iid = it ? itemId(it) : null;
    if (it && !iid) errs.push(`持ち物「${it}」が見つかりません`);
    const sp = {}; let tot = 0;
    for (const k of STAT_KEYS) { const v = parseInt($("#se-s-" + k).value, 10) || 0; sp[k] = v; tot += v; if (v < 0 || v > 32) errs.push(`${STAT_JA[k]} のSPは0〜32です`); }
    if (tot > 66) errs.push(`SP合計が66を超えています（${tot}）`);
    const moves = [];
    for (let i = 0; i < 4; i++) { const t = $("#se-m" + i).value.trim(); if (!t) continue; const m = moveId(t); if (!m) errs.push(`技「${t}」が見つかりません`); else if (moves.includes(m)) errs.push(`技「${t}」が重複しています`); else moves.push(m); }
    if (sid && N.learn[sid] && moves.some((m) => !N.learn[sid].includes(m))) errs.push("覚えない技が含まれています（ルール確認で違反になります）");
    return { set: { species: sid, ability: $("#se-ab").value || null, item: iid, nature: $("#se-na").value, sp, moves }, errs, tot };
  };
  const refresh = async () => {
    const { set: s, errs, tot } = read();
    $("#se-spt").textContent = ` 現在 ${tot}`;
    $("#se-err").innerHTML = errs.map((e) => `<div class="warn">${esc(e)}</div>`).join("");
    if (s.species) {
      const r = await call("stats", s).catch(() => null);
      if (r) $("#se-stats").innerHTML = `実数値 ${STAT_KEYS.map((k) => STAT_JA[k] + r.stats[k]).join("-")}${r.mega ? `<br>メガ ${esc(r.mega.name)} ${STAT_KEYS.map((k) => STAT_JA[k] + r.mega.stats[k]).join("-")}（${esc(r.mega.ability)}）` : ""}`;
    }
  };
  // SP: slider and number stay in step; a slider cannot push the total past 66
  const spOthers = (k) => STAT_KEYS.filter((x) => x !== k).reduce((t, x) => t + (parseInt($("#se-s-" + x).value, 10) || 0), 0);
  for (const k of STAT_KEYS) {
    $("#se-r-" + k).addEventListener("input", (e) => { const v = Math.min(+e.target.value, 66 - spOthers(k)); e.target.value = v; $("#se-s-" + k).value = v; $("#se-spt").textContent = ` 現在 ${spOthers(k) + v}`; });
    $("#se-r-" + k).addEventListener("change", () => refresh());
    $("#se-s-" + k).addEventListener("input", (e) => { $("#se-r-" + k).value = clamp(parseInt(e.target.value, 10) || 0, 0, 32); });
  }
  $("#se-sp").addEventListener("change", async () => { const sid = spId($("#se-sp").value); if (sid) await fillSpecies(sid); refresh(); });
  $$("#sheetbox input, #sheetbox select").forEach((el) => el.id !== "se-sp" && el.addEventListener("change", refresh));
  $("#se-likely").onclick = async () => {
    const sid = spId($("#se-sp").value); if (!sid) { toast("先にポケモンを選んでください", true); return; }
    const x = await run("型を推定中", "likely_set", sid, {}); if (!x || !$("#se-it")) return;
    await fillSpecies(sid, x.ability);
    $("#se-it").value = x.item ? itemName(x.item) : ""; $("#se-na").innerHTML = natureOptions(x.nature);
    for (const k of STAT_KEYS) { $("#se-s-" + k).value = (x.sp || {})[k] || 0; $("#se-r-" + k).value = (x.sp || {})[k] || 0; }
    for (let i = 0; i < 4; i++) $("#se-m" + i).value = x.moves[i] ? moveName(x.moves[i]) : "";
    toast(x.moves.length ? "使用率データ上位の組み合わせを入れました（推定）" : "このポケモンの使用率データがありません", !x.moves.length);
    refresh();
  };
  $("#se-cancel").onclick = closeSheet;
  $("#se-save").onclick = async () => { const { set: s, errs } = read(); if (!s.species) { refresh(); return; } if (errs.length && !(await ask("注意:\n" + errs.join("\n") + "\nこのまま保存しますか？", "保存する"))) return; onSave(s); closeSheet(); };
  if (extra) $("#se-extra").onclick = () => { const { set: s } = read(); if (s.species) extra.fn(s); };
  if (set.species) fillSpecies(set.species, set.ability).then(refresh);
}

// ------------------------------------------------------------------ navigation
const ICON = {
  team: '<path d="M4 6h16M4 12h16M4 18h10" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/>',
  sel: '<circle cx="7" cy="8" r="3" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="17" cy="8" r="3" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="17" r="3" fill="currentColor"/>',
  battle: '<path d="M5 19L19 5M14 5h5v5M5 5l5 5M14 14l5 5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/>',
  dmg: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/>',
  more: '<circle cx="5" cy="12" r="2" fill="currentColor"/><circle cx="12" cy="12" r="2" fill="currentColor"/><circle cx="19" cy="12" r="2" fill="currentColor"/>',
};
const TABS = [["team", "構築"], ["sel", "選出"], ["battle", "対戦"], ["dmg", "ダメ計"], ["more", "その他"]];
function renderTabs() {
  $("#tabs").innerHTML = TABS.map(([k, l]) => `<a href="#${k}" data-tab="${k}" class="${S.tab === k ? "on" : ""}"${S.tab === k ? ' aria-current="page"' : ""}><svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>${l}</a>`).join("");
  $$("#tabs a").forEach((a) => (a.onclick = (e) => { e.preventDefault(); go(a.dataset.tab); }));
}
function go(tab) { S.tab = tab; save(); renderTabs(); render(); window.scrollTo(0, 0); }
function render() { ({ team: pageTeam, sel: pageSel, battle: pageBattle, dmg: pageDmg, more: pageMore })[S.tab](); }
const view = () => $("#view");
const teamSets = () => S.team.filter((s) => s && s.species);

// ------------------------------------------------------------------ 構築
function pageTeam() {
  const v = view();
  v.innerHTML = `<h2>パーティ</h2><p class="sub">6体を登録します。タップで編集。対戦は6体から3体を選出（Lv50）。</p>
  <div class="grid2"><div id="slots"></div><div>
    <div class="card"><div class="row"><div><label for="style">構築の方針</label><select id="style">${Object.entries(STYLES).filter(([k]) => k !== "anti_meta").map(([k, l]) => `<option value="${k}"${S.style === k ? " selected" : ""}>${l}</option>`).join("")}</select></div></div>
      <div class="row" style="margin-top:8px"><button id="b-check">ルール確認</button><button class="pri" id="b-eval">評価する</button></div>
      <div id="t-out"></div></div>
    ${shotBox("shot-team", "パーティ・ボックス・ポケモン詳細のスクショから登録できます（読み取り結果は確認してから反映）")}
    <div class="card"><h3 style="margin-top:0">自動構築</h3><p class="muted">使用率上位の型の中から、方針・軸に合う6体を組みます（約10〜40秒）。</p><button id="b-build">条件を指定して組む</button></div>
    <div class="card" id="cmp"></div>
    <div class="card"><h3 style="margin-top:0">保存した構築</h3><div class="row"><div><label for="t-name">名前</label><input id="t-name" placeholder="例: 対面構築 v2"></div><button id="b-tsave" style="flex:0 0 auto;align-self:flex-end">保存</button></div><div id="t-list" class="muted" style="margin-top:8px">読み込み中…</div>
      <details style="margin-top:8px"><summary>テキストで書き出し・読み込み</summary><textarea id="t-json" rows="4" style="margin-top:6px"></textarea><div class="row" style="margin-top:6px"><button id="b-jout">書き出す</button><button id="b-jin">読み込む</button></div></details></div>
  </div></div>`;
  const slots = $("#slots");
  slots.innerHTML = S.team.map((s, i) => {
    const sp = s && N.sp[s.species];
    return `<div class="slot" data-i="${i}" role="button" tabindex="0" aria-label="${i + 1}体目を編集"><span class="n">${i + 1}</span><div style="flex:1">${sp ? `<b>${esc(sp.name)}</b> ${chips(sp.types)}<small>${esc(abilName(s.ability))} / ${esc(setLine(s))}</small><small>${esc(spLine(s.sp))}</small>` : '<b style="color:var(--mute)">＋ ポケモンを追加</b>'}</div>${sp ? `<button class="ghost" data-clear="${i}" aria-label="外す">×</button>` : ""}</div>`;
  }).join("");
  $$(".slot", slots).forEach((el) => {
    const open = () => { const i = +el.dataset.i; openSetEditor(S.team[i], `${i + 1}体目`, (s) => { S.team[i] = s; save(); pageTeam(); }, { label: "比較リストに追加", fn: (s) => { S.variants.push({ label: `${spName(s.species)} 案${S.variants.length + 1}`, set: s }); save(); renderCompare(); toast("比較リストに追加しました"); } }); };
    el.onclick = (e) => { if (e.target.dataset.clear) return; open(); };
    el.onkeydown = (e) => { if (e.key === "Enter") open(); };
  });
  $$("[data-clear]", slots).forEach((b) => (b.onclick = () => { S.team[+b.dataset.clear] = null; save(); pageTeam(); }));
  $("#style").onchange = (e) => { S.style = e.target.value; save(); };
  $("#b-check").onclick = async () => {
    const r = await run("ルールを確認中", "check_team", teamSets()); if (!r || !$("#t-out")) return;
    $("#t-out").innerHTML = r.length ? r.map((x) => `<div class="err">${esc(typeof x === "string" ? x : x.message || JSON.stringify(x))}</div>`).join("") : `<div class="okbox">${esc(G.regulation.name)} のルールに適合しています。</div>`;
  };
  $("#b-eval").onclick = async () => {
    if (teamSets().length < 3) { toast("3体以上登録してください", true); return; }
    const r = await run("パーティを評価中", "evaluate", teamSets(), S.style); if (r && $("#t-out")) $("#t-out").innerHTML = evalHtml(r);
  };
  $("#b-build").onclick = openBuild;
  renderCompare();
  $("#b-tsave").onclick = async () => {
    if (!teamSets().length) { toast("ポケモンが登録されていません", true); return; }
    const name = $("#t-name").value.trim() || teamSets().map((s) => spName(s.species)).join("・");
    if (await Store.put("team_" + Date.now(), { name, team: S.team })) { toast("保存しました"); loadTeams(); }
  };
  $("#b-jout").onclick = () => { $("#t-json").value = JSON.stringify(teamSets()); $("#t-json").select(); };
  $("#b-jin").onclick = () => {
    try { const arr = JSON.parse($("#t-json").value); if (!Array.isArray(arr)) throw 0; const ok = arr.filter((s) => s && N.sp[s.species]).slice(0, 6); S.team = [...ok, ...Array(6 - ok.length).fill(null)]; save(); pageTeam(); toast(`${ok.length}体を読み込みました`); }
    catch (e) { toast("読み込めない形式です", true); }
  };
  loadTeams();
  bindShot("shot-team", readTeamShot);
}
async function loadTeams() {
  const list = await Store.list("team_"); const el = $("#t-list"); if (!el) return;
  el.innerHTML = list.length ? list.map((t) => `<div class="row" style="border-bottom:1px solid var(--line);padding:6px 0"><div style="flex:3 1 160px"><b style="color:var(--ink)">${esc(t.name)}</b><br><span>${esc((t.team || []).filter(Boolean).map((s) => spName(s.species)).join("・"))}</span></div><button data-load="${esc(t.id)}" style="flex:0 0 auto">読込</button><button class="ghost" data-del="${esc(t.id)}" style="flex:0 0 auto" aria-label="削除">削除</button></div>`).join("") + `<p class="muted">保存先: ${esc(Store.where())}</p>`
    : `まだありません。保存先: ${esc(Store.where())}`;
  $$("[data-load]", el).forEach((b) => (b.onclick = () => { const t = list.find((x) => x.id === b.dataset.load); const arr = (t.team || []).slice(0, 6); S.team = [...arr, ...Array(6 - arr.length).fill(null)]; save(); pageTeam(); toast("読み込みました"); }));
  $$("[data-del]", el).forEach((b) => (b.onclick = async () => { if (await ask("この構築を削除しますか？", "削除")) { await Store.del(b.dataset.del); loadTeams(); } }));
}
function evalHtml(r) {
  return `<div style="display:flex;align-items:baseline;gap:10px;margin-top:12px"><span class="big">${r.total}</span><span class="muted">/ 100 総合</span></div>
  <table style="margin-top:8px">${Object.entries(r.scores).map(([k, v]) => `<tr><td style="width:6em">${esc(SCORE_JA[k] || k)}</td><td>${meter(v / 100)}</td><td class="num">${v}</td></tr>`).join("")}</table>
  ${r.strengths.length ? `<h3>強み</h3>${r.strengths.map((x) => `<div class="okbox">${esc(x)}</div>`).join("")}` : ""}
  ${r.issues.length ? `<h3>課題</h3>${r.issues.map((x) => `<div class="warn">${esc(x)}</div>`).join("")}` : ""}
  <h3>役割</h3>${r.members.map((m) => `<div><b>${esc(m.name)}</b> ${chips(m.types)} <span class="muted">素早さ ${m.speed}</span><br>${m.roles.map((x) => `<span class="pill">${esc(x)}</span>`).join("")}</div>`).join("")}
  <h3>環境上位への1対1勝率（推定）</h3><div class="scroll"><table class="stack"><thead><tr><th>相手</th><th class="num">順位</th><th>最も勝てる味方</th><th class="num">勝率</th></tr></thead><tbody>${r.threats.map((t) => `<tr><td>${esc(t.name)}</td><td class="num">${t.rank ?? "-"}</td><td>${esc(t.best || "-")}</td><td class="num" style="color:${t.p_win < 0.4 ? "var(--bad)" : "inherit"}">${pct(t.p_win)}</td></tr>`).join("")}</tbody></table></div>
  <details><summary>タイプ別の受け</summary><div class="scroll"><table><thead><tr><th>タイプ</th><th class="num">弱点</th><th class="num">4倍</th><th class="num">半減</th><th class="num">無効</th></tr></thead><tbody>${r.type_rows.map((t) => `<tr${t.unanswered ? ' style="color:var(--bad);font-weight:700"' : ""}><td>${esc(t.type)}</td><td class="num">${t.weak}</td><td class="num">${t.quad}</td><td class="num">${t.resist}</td><td class="num">${t.immune}</td></tr>`).join("")}</tbody></table></div></details>
  <p class="muted">勝率は使用率上位の型を相手にした1対1のダメージレースの推定です（変化技・交代は簡略化）。</p>`;
}
function renderCompare() {
  const el = $("#cmp"); if (!el) return;
  el.innerHTML = `<h3 style="margin-top:0">型の比較（技・持ち物・SP）</h3>${S.variants.length ? S.variants.map((v, i) => `<div class="row" style="padding:4px 0"><div style="flex:3 1 160px"><b>${esc(v.label)}</b><br><span class="muted">${esc(setLine(v.set))} / ${esc(spLine(v.set.sp))}</span></div><button class="ghost" data-vdel="${i}" style="flex:0 0 auto">外す</button></div>`).join("") : '<p class="muted">ポケモンの編集画面の「比較リストに追加」で案を追加します。同じポケモンの型違いを2つ以上入れて比べます。</p>'}
  <div class="row" style="margin-top:6px"><button id="b-cmp"${S.variants.length < 2 ? " disabled" : ""}>比較する</button></div><div id="cmp-out"></div>`;
  $$("[data-vdel]", el).forEach((b) => (b.onclick = () => { S.variants.splice(+b.dataset.vdel, 1); save(); renderCompare(); }));
  $("#b-cmp").onclick = async () => {
    const r = await run("型を比較中", "compare_variants", S.variants); if (!r || !$("#cmp-out")) return;
    const labels = r.rows.map((x) => x["案"]);
    $("#cmp-out").innerHTML = `<div class="scroll"><table class="stack"><thead><tr>${Object.keys(r.rows[0]).map((k) => `<th>${esc(k)}</th>`).join("")}</tr></thead><tbody>${r.rows.map((x) => `<tr>${Object.values(x).map((v) => `<td>${esc(typeof v === "number" && v <= 1 && v > 0 && !Number.isInteger(v) ? pct(v, 1) : v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    <details><summary>相手ごとの勝率</summary><div class="scroll"><table><thead><tr><th>相手</th>${labels.map((l) => `<th class="num">${esc(l)}</th>`).join("")}</tr></thead><tbody>${r.threats.map((t) => `<tr><td>${esc(t)}</td>${labels.map((l) => `<td class="num">${pct(r.per_threat[l][t])}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details><p class="muted">${esc(r.note)}</p>`;
  };
}
function openBuild() {
  openSheet(`<h2>自動構築</h2><div class="row"><div><label for="bd-style">方針</label><select id="bd-style">${Object.entries(STYLES).map(([k, l]) => `<option value="${k}"${S.style === k ? " selected" : ""}>${l}</option>`).join("")}</select></div><div><label for="bd-n">候補数</label><select id="bd-n"><option>1</option><option selected>2</option><option>3</option></select></div></div>
  <div class="row" style="margin-top:8px"><div><label for="bd-core">必ず入れるポケモン（読点区切り）</label><input id="bd-core" placeholder="例: ガブリアス、アシレーヌ" value="${esc(teamSets().slice(0, 1).map((s) => spName(s.species)).join("、"))}"></div></div>
  <div class="row" style="margin-top:8px"><div><label for="bd-ex">使わないポケモン（読点区切り）</label><input id="bd-ex"></div></div>
  <div class="row" style="margin-top:12px"><button class="ghost" id="bd-x">閉じる</button><button class="pri" id="bd-go">組む</button></div><div id="bd-out"></div>`);
  const ids = (t) => t.split(/[、,，\s]+/).filter(Boolean).map((x) => ({ x, id: spId(x) }));
  $("#bd-x").onclick = closeSheet;
  $("#bd-go").onclick = async () => {
    const core = ids($("#bd-core").value), ex = ids($("#bd-ex").value);
    const bad = [...core, ...ex].filter((c) => !c.id); if (bad.length) { toast("見つからない名前: " + bad.map((b) => b.x).join("、"), true); return; }
    const r = await run("パーティを組んでいます", "build", $("#bd-style").value, core.map((c) => c.id), [], ex.map((c) => c.id), [], +$("#bd-n").value); if (!r) return;
    if (!r.length) { $("#bd-out").innerHTML = '<div class="warn">条件に合う構築が見つかりませんでした。</div>'; return; }
    $("#bd-out").innerHTML = r.map((p, i) => `<div class="card" style="margin-top:12px"><div class="row"><div><b>案${i + 1}</b> 総合 <span style="font:800 22px Archivo">${p.report.total}</span></div><button class="pri" data-use="${i}" style="flex:0 0 auto">この6体を使う</button></div>
      ${p.team.map((s) => `<div style="margin:6px 0"><b>${esc(spName(s.species))}</b> ${chips(N.sp[s.species]?.types)}<br><span class="muted">${esc(abilName(s.ability))} / ${esc(setLine(s))}</span>${p.notes && p.notes[s.species] ? `<br><span class="muted">${esc(p.notes[s.species])}</span>` : ""}</div>`).join("")}
      ${(p.win || []).length ? `<h3>勝ち筋</h3>${p.win.map((x) => `<div>・${esc(x)}</div>`).join("")}` : ""}${(p.loss || []).length ? `<h3>負け筋</h3>${p.loss.map((x) => `<div>・${esc(x)}</div>`).join("")}` : ""}
      ${(p.selections || []).length ? `<h3>基本選出</h3>${p.selections.map((x) => `<div>${esc(x.names.join("・"))} <span class="muted">${pct(x.score)}</span></div>`).join("")}` : ""}</div>`).join("");
    $$("[data-use]").forEach((b) => (b.onclick = () => { S.team = r[+b.dataset.use].team.slice(0, 6); while (S.team.length < 6) S.team.push(null); save(); closeSheet(); pageTeam(); toast("パーティを置き換えました"); }));
  };
}

// ------------------------------------------------------------------ 選出
function pageSel() {
  const v = view();
  const my = teamSets();
  v.innerHTML = `<h2>選出</h2><p class="sub">相手の6体を入れると、自分の3体の組み合わせ20通りと先発を比べます。</p>
  ${my.length < 3 ? '<div class="warn">先に「構築」で3体以上登録してください。</div>' : ""}
  <div class="grid2"><div class="card"><h3 style="margin-top:0">相手の6体（見せ合い）</h3><div class="row">${S.opp6.map((o, i) => `<div style="flex:1 1 45%"><label for="o${i}">${i + 1}</label><input id="o${i}" data-sg="species" autocomplete="off" value="${esc(o ? spName(o) : "")}"></div>`).join("")}</div>
    ${shotBox("shot-sel", "見せ合い画面のスクショから相手の6体を入れられます")}
    <div class="row" style="margin-top:10px"><button class="ghost" id="o-clear">クリア</button><button class="pri" id="o-go"${my.length < 3 ? " disabled" : ""}>選出を分析</button></div><p class="muted">約5〜20秒。相手の型は使用率データからの推定です。</p></div>
  <div id="sel-out">${S.sel ? selHtml(S.sel) : ""}</div></div>`;
  const read = () => S.opp6.map((_, i) => spId($("#o" + i).value));
  $$("[id^=o]").forEach((el) => el.tagName === "INPUT" && el.addEventListener("change", () => { S.opp6 = read().map((x) => x || ""); save(); }));
  $("#o-clear").onclick = () => { S.opp6 = ["", "", "", "", "", ""]; S.sel = null; save(); pageSel(); };
  $("#o-go").onclick = async () => {
    const ids = read(); const bad = S.opp6.map((_, i) => $("#o" + i).value.trim()).filter((t, i) => t && !ids[i]);
    if (bad.length) { toast("見つからない名前: " + bad.join("、"), true); return; }
    const opp = ids.filter(Boolean); if (opp.length < 3) { toast("相手を3体以上入れてください", true); return; }
    const r = await run("選出を分析中", "selection", my, opp, {}); if (!r) return;
    S.sel = { ...r, opp, team: my }; save(); if (S.tab === "sel") pageSel();
  };
  bindSel();
  bindShot("shot-sel", (f) => readPreviewShot(f, (ids) => { S.opp6 = ids; S.sel = null; save(); if (S.tab === "sel") pageSel(); }));
}
function selHtml(r) {
  const t = r.trios[0];
  return `<div class="rec"><div class="muted">おすすめの選出</div><div class="head">${esc(t.names.join("・"))}</div><div>先発: <b>${esc(t.lead || "-")}</b></div>
    <div style="display:flex;gap:10px;align-items:center;margin-top:8px"><span class="big">${pct(t.score)}</span><div style="flex:1">${meter(t.score)}<div class="muted">期待 ${pct(t.expected)}・最悪 ${pct(t.worst)}</div></div></div>
    ${t.reasons.length ? `<dl><dt>理由（相手 → 対応）</dt><dd>${t.reasons.map((x) => esc(x)).join("<br>")}</dd></dl>` : ""}${t.risks.length ? `<dl><dt>危険</dt><dd>${t.risks.map((x) => esc(x)).join("<br>")}</dd></dl>` : ""}
    <button class="pri" data-start="0" style="margin-top:8px;width:100%">この選出で対戦を始める</button></div>
  <div class="card"><h3 style="margin-top:0">選出候補</h3><div class="scroll"><table><thead><tr><th>3体（先発）</th><th class="num">評価</th><th class="num">最悪</th><th></th></tr></thead><tbody>${r.trios.map((x, i) => `<tr><td>${esc(x.names.join("・"))}${x.lead ? `<br><span class="muted">先発 ${esc(x.lead)}</span>` : ""}</td><td class="num">${pct(x.score)}</td><td class="num">${pct(x.worst)}</td><td>${i ? `<button data-start="${i}" style="min-height:36px;padding:0 10px">対戦へ</button>` : ""}</td></tr>`).join("")}</tbody></table></div></div>
  <div class="card"><h3 style="margin-top:0">相手の選出予想</h3>${r.opp_trios.slice(0, 6).map(({ names: n, p }) => `<div class="row" style="margin:4px 0"><div style="flex:2 1 160px">${esc(n.join("・"))}</div><div style="flex:1 1 80px">${meter(p, "var(--acc)")}</div><div class="num" style="flex:0 0 44px;text-align:right">${pct(p)}</div></div>`).join("")}</div>
  <div class="card"><h3 style="margin-top:0">1対1の勝率表</h3><p class="muted">行=自分、列=相手。自分から見た推定勝率。</p><div class="scroll"><table class="mx"><thead><tr><th></th>${r.opp_names.map((n) => `<th class="num">${esc(n)}</th>`).join("")}</tr></thead><tbody>${r.my_names.map((n, i) => `<tr><td>${esc(n)}</td>${r.matrix[i].map((x) => `<td class="num" style="background:${x >= 0.65 ? "rgba(33,163,90,.18)" : x < 0.35 ? "rgba(216,57,43,.16)" : "transparent"}">${pct(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
  <details><summary>想定した相手の型</summary>${r.opp_names.map((n, i) => `<div style="margin:6px 0"><b>${esc(n)}</b>${(r.opp_sets[i] || []).map((s) => `<div class="muted">${pct(s.w)} ${esc(s.item || "持ち物不明")} / ${esc(s.moves.join("・"))}</div>`).join("")}</div>`).join("")}</details>
  <details><summary>前提</summary>${r.assumptions.map((a) => `<div class="muted">・${esc(a)}</div>`).join("")}</details></div>`;
}
function bindSel() {
  $$("[data-start]").forEach((b) => (b.onclick = () => {
    const r = S.sel; const t = r.trios[+b.dataset.start];
    const order = [...t.members].sort((a, b2) => (r.my_names[b2] === t.lead) - (r.my_names[a] === t.lead));
    S.pending = { picks: order.map((i) => r.team[i]), opp: r.opp, store: r.store }; save(); go("battle");
  }));
}

// ------------------------------------------------------------------ 対戦
function pageBattle() { S.battle ? battleView() : battleSetup(); }
function battleSetup() {
  const my = teamSets(); const pend = S.pending || {};
  const picks = pend.picks || my.slice(0, 3);
  const opp = pend.opp || S.opp6.filter(Boolean);
  const opts = (sel) => `<option value="">-</option>` + my.map((s, i) => `<option value="${i}"${sel && sel.species === s.species ? " selected" : ""}>${esc(spName(s.species))}</option>`).join("");
  view().innerHTML = `<h2>対戦サポート</h2><p class="sub">選出と相手の6体を入れて開始します。対戦中はHPや判明した情報を入力し、「局面を分析」で行動を比べます。</p>
  ${my.length < 3 ? '<div class="warn">先に「構築」で3体以上登録してください。</div>' : ""}
  <div class="grid2"><div class="card"><h3 style="margin-top:0">自分の選出（1番目が先発）</h3><div class="row">${[0, 1, 2].map((i) => `<div><label for="p${i}">${i ? i + 1 + "体目" : "先発"}</label><select id="p${i}">${opts(picks[i])}</select></div>`).join("")}</div></div>
  <div class="card"><h3 style="margin-top:0">相手の6体</h3><div class="row">${[0, 1, 2, 3, 4, 5].map((i) => `<div style="flex:1 1 45%"><label for="q${i}">${i + 1}</label><input id="q${i}" data-sg="species" autocomplete="off" value="${esc(opp[i] ? spName(opp[i]) : "")}"></div>`).join("")}</div>
    ${shotBox("shot-start", "見せ合い画面のスクショから相手の6体を入れられます")}
    <div style="margin-top:10px"><div class="muted" id="q-lead-l">相手の先発（わかったらタップ）</div><div class="row lead-pick" id="q-lead" role="radiogroup" aria-labelledby="q-lead-l"></div></div></div></div>
  <div class="row"><button class="pri" id="b-start"${my.length < 3 ? " disabled" : ""}>対戦を開始</button></div>
  ${pend.store ? '<p class="muted">選出分析の結果を記録に添えます（振り返りで選出の判断も評価）。</p>' : ""}`;
  let leadId = null;
  const renderLead = () => {
    const ids = [...new Set([0, 1, 2, 3, 4, 5].map((i) => spId($("#q" + i).value)).filter(Boolean))];
    if (!ids.includes(leadId)) leadId = null;
    $("#q-lead").innerHTML = ids.length
      ? [["", "わからない"], ...ids.map((id) => [id, spName(id)])].map(([id, l]) => `<button type="button" role="radio" aria-checked="${(leadId || "") === id}" data-lead="${esc(id)}"${(leadId || "") === id ? ' class="pri"' : ""}>${esc(l)}</button>`).join("")
      : '<span class="muted">上に相手の6体を入れると、ここから選べます</span>';
    $$("[data-lead]").forEach((b) => (b.onclick = () => { leadId = b.dataset.lead || null; renderLead(); }));
  };
  for (let i = 0; i < 6; i++) { $("#q" + i).addEventListener("change", renderLead); $("#q" + i).addEventListener("input", () => { if (spId($("#q" + i).value)) renderLead(); }); }
  renderLead();
  $("#b-start").onclick = async () => {
    const idx = [0, 1, 2].map((i) => $("#p" + i).value).filter((x) => x !== "");
    if (new Set(idx).size !== idx.length || !idx.length) { toast("自分の選出が重複しているか空です", true); return; }
    const ids = [0, 1, 2, 3, 4, 5].map((i) => spId($("#q" + i).value)).filter(Boolean);
    if (!ids.length) { toast("相手のポケモンを入れてください", true); return; }
    const lead = leadId && ids.includes(leadId) ? leadId : null;
    const pickSets = idx.map((i) => my[+i]);
    const st = await run("対戦を準備中", "battle_start", pickSets, ids, lead); if (!st) return;
    S.battle = { state: st, store: pend.store || null, analysis: null, started: new Date().toISOString() }; S.pending = null; save(); if (S.tab === "battle") battleView();
  };
  bindShot("shot-start", (f) => readPreviewShot(f, (ids) => { ids.forEach((id, i) => { const el = $("#q" + i); if (el) el.value = id ? spName(id) : ""; }); if ($("#q-lead")) renderLead(); }));
}
function mon(side) { const s = S.battle.state[side]; return s.active == null ? null : s.team[s.active]; }
function battleView() {
  const B = S.battle, st = B.state;
  const me = mon("me"), op = mon("opp");
  const card = (m, side) => {
    if (!m) return `<div class="card"><b>${side === "me" ? "自分" : "相手"}</b>: 場のポケモンを選んでください</div>`;
    const sp = N.sp[m.species] || { name: m.species, types: [] };
    const bo = Object.entries(m.boosts || {}).filter(([, v]) => v).map(([k, v]) => `${BOOST_JA[k] || k}${v > 0 ? "+" : ""}${v}`).join(" ");
    return `<div class="card" style="border-left:4px solid ${side === "me" ? "var(--ok)" : "var(--acc)"}"><div class="row"><div style="flex:3 1 160px"><span class="muted">${side === "me" ? "自分" : "相手"}</span><br><b style="font-size:20px">${esc(sp.name)}</b>${m.mega ? ' <span class="pill">メガ</span>' : ""} ${chips(sp.types)}</div><div class="num" style="flex:0 0 auto;font:800 24px Archivo">${Math.round(m.hp_pct)}%${m.hp_abs != null && m.max_hp ? `<div class="muted" style="font:500 13px inherit;text-align:right">${m.hp_abs}/${m.max_hp}</div>` : ""}</div></div>
      ${hpBar(m.hp_pct)}<div class="muted" style="margin-top:4px">${m.status ? `<span class="pill">${esc(STATUS[m.status])}</span>` : ""}${bo ? `<span class="pill">${esc(bo)}</span>` : ""}${side === "opp" ? `持ち物 ${esc(m.item_known ? itemName(m.item) || "なし" : "不明")}・特性 ${esc(m.ability_known ? abilName(m.ability) : "不明")}・技 ${esc((m.moves || []).map(moveName).join("・") || "未判明")}` : esc(setLine(m))}</div>
      <button style="margin-top:8px" data-edit="${side}">状態を編集</button></div>`;
  };
  view().innerHTML = `<div class="row"><h2 style="flex:3 1 auto">ターン ${st.turn}</h2><button class="ghost" id="b-end" style="flex:0 0 auto">対戦終了</button></div>
  <p class="sub">${fieldLine(st) || "場の状態: 特になし"} <button class="ghost" id="b-field" style="min-height:32px;padding:0 10px">場を編集</button></p>
  <div class="grid2"><div>${card(op, "opp")}${card(me, "me")}
    <div class="row"><button class="pri" id="b-analyze">局面を分析</button></div>
    ${shotBox("shot-battle", "対戦画面のスクショから、場のポケモン・HP・状態異常・天候などを読み取れます")}
    <p class="muted">分析は数秒〜十数秒ほどかかります（端末の性能による）。</p>
    <div class="card"><h3 style="margin-top:0">このターンの行動を記録</h3><div class="row"><div><label for="r-my">自分の行動</label><select id="r-my">${actionOptions()}</select></div><div><label for="r-op">相手の行動（技名や「交代」）</label><input id="r-op" data-sg="moves" data-sid="${esc(op ? op.species : "")}" autocomplete="off"></div></div>
      <details style="margin-top:6px"><summary>運の要素（あれば）</summary><div class="row">${Object.entries(EVENTS).map(([k, l]) => `<label style="display:flex;gap:6px;align-items:center;flex:1 1 45%;color:var(--ink);font-size:14px"><input type="checkbox" value="${k}" class="r-ev">${esc(l)}</label>`).join("")}</div></details>
      <button id="b-turn" style="margin-top:8px;width:100%">記録して次のターンへ</button><p class="muted">記録後、HPや交代を入力し直してください。分析結果も一緒に保存され、振り返りに使われます。</p></div>
  </div><div id="an-out">${B.analysis ? analysisHtml(B.analysis) : '<div class="card muted">「局面を分析」を押すと、推奨行動・理由・相手の想定行動・危険性を表示します。</div>'}
    ${st.log.length ? `<div class="card"><h3 style="margin-top:0">記録したターン</h3>${st.log.map((t) => `<div>T${t.turn}: ${esc(labelOf(t))} / 相手 ${esc(t.opp_action || "-")}${(t.events || []).length ? ` <span class="muted">(${esc(t.events.map((e) => EVENTS[e] || e).join("、"))})</span>` : ""}</div>`).join("")}</div>` : ""}</div></div>`;
  $$("[data-edit]").forEach((b) => (b.onclick = () => editSide(b.dataset.edit)));
  $("#b-field").onclick = editField;
  $("#b-analyze").onclick = async () => {
    const w = await call("battle_validate", st).catch(() => []);
    if (w && w.length && !(await ask("入力に注意点があります:\n" + w.join("\n") + "\nこのまま分析しますか？", "分析する"))) return;
    const t0 = performance.now();
    const r = await run("局面を分析中", "battle_analyze", st); if (!r) return;
    r.secs = Math.round((performance.now() - t0) / 100) / 10;
    if (S.battle !== B) return; B.analysis = r; save(); if (S.tab === "battle") { battleView(); $("#an-out").scrollIntoView({ behavior: "smooth", block: "start" }); } else toast("局面の分析が終わりました（対戦タブ）");
  };
  $("#b-turn").onclick = async () => {
    const my = $("#r-my").value, opa = $("#r-op").value.trim();
    const ev = $$(".r-ev").filter((c) => c.checked).map((c) => c.value);
    const rec = B.analysis ? { recommended: B.analysis.recommended, value: B.analysis.value, options: B.analysis.options, unranked: B.analysis.unranked, opp_expected: B.analysis.opp_expected, assumptions: B.analysis.assumptions } : null;
    const ns = await run("記録中", "battle_next_turn", st, my || null, opa || null, ev, rec); if (!ns) return;
    if (S.battle !== B) return; B.state = ns; B.analysis = null; save(); if (S.tab === "battle") battleView(); toast(`ターン${ns.turn - 1}を記録しました`);
  };
  $("#b-end").onclick = finishBattle;
  bindShot("shot-battle", readShot);
}
function fieldLine(st) {
  const p = [];
  if (st.weather) p.push(WEATHER[st.weather]); if (st.terrain) p.push(TERRAIN[st.terrain]); if (st.trick_room) p.push("トリックルーム"); if (st.gravity) p.push("じゅうりょく");
  for (const [side, nm] of [["me", "自分"], ["opp", "相手"]]) {
    const s = st[side].side || {}; const x = Object.entries(SIDE_KEYS).filter(([k]) => s[k]).map(([, l]) => l);
    if (s.spikes) x.push("まきびし" + s.spikes); if (s.toxic_spikes) x.push("どくびし" + s.toxic_spikes);
    if (x.length) p.push(nm + ": " + x.join("・"));
  }
  return esc(p.join(" / "));
}
function optionLabel(key, rec) {
  const o = rec && [...(rec.options || []), ...(rec.unranked || [])].find((x) => x.key === key); if (o) return o.label;
  const [k, v] = String(key).split(":");
  if (k === "move") return moveName(v); if (k === "switch") { const m = S.battle.state.me.team[+v]; return m ? spName(m.species) + "に交代" : key; }
  return key;
}
function labelOf(t) { return t.my_action ? optionLabel(t.my_action, t.recommendation) : "-"; }
function actionOptions() {
  const B = S.battle; const me = mon("me"); const out = [];
  if (B.analysis) for (const o of [...B.analysis.options, ...(B.analysis.unranked || [])]) out.push([o.key, o.label]);
  else if (me) {
    for (const m of me.moves || []) out.push(["move:" + m, moveName(m)]);
    B.state.me.team.forEach((m, i) => { if (i !== B.state.me.active && m.hp_pct > 0) out.push(["switch:" + i, spName(m.species) + "に交代"]); });
  }
  return `<option value="">（選択）</option>` + out.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("");
}
function analysisHtml(a) {
  const rec = a.options.find((o) => o.key === a.recommended) || a.options[0];
  const lines = (a.text || "").split("\n").map((l) => l.match(/^【(.+?)】(.*)$/)).filter(Boolean);
  return `${(a.warnings || []).map((w) => `<div class="warn">${esc(w)}</div>`).join("")}
  <div class="rec"><div class="muted">推奨行動</div><div class="head">${esc(rec ? rec.label : "-")}</div>
    <div style="display:flex;gap:10px;align-items:center;margin-top:8px"><span class="big">${pct(rec && rec.score)}</span><div style="flex:1">${meter(rec && rec.score)}<div class="muted">推定勝率（相手の想定行動で平均 ${pct(rec && rec.likely)}・最善対応で ${pct(rec && rec.worst)}）</div></div></div>
    <dl>${lines.filter((m) => m[1] !== "推奨行動").map((m) => `<dt>${esc(m[1])}</dt><dd>${esc(m[2])}</dd>`).join("")}</dl></div>
  <div class="card"><h3 style="margin-top:0">行動の比較</h3><div class="scroll"><table class="stack"><thead><tr><th>行動</th><th class="num">評価</th><th class="num">最悪</th><th>理由・危険</th></tr></thead><tbody>${a.options.map((o) => `<tr${o.key === a.recommended ? ' style="font-weight:700"' : ""}><td>${esc(o.label)}</td><td class="num">${pct(o.score)}</td><td class="num">${pct(o.worst)}</td><td><span class="muted">${esc([...o.reasons, ...o.risks.map((r) => "⚠ " + r)].join(" / "))}</span></td></tr>`).join("")}${(a.unranked || []).map((o) => `<tr><td>${esc(o.label)}</td><td class="num">-</td><td class="num">-</td><td class="muted">${esc((o.reasons || []).join(" / "))}（数値評価の対象外）</td></tr>`).join("")}</tbody></table></div></div>
  <div class="card"><h3 style="margin-top:0">与えるダメージ</h3>${dmgList(a.my_attacks, mon("opp"), true)}<h3>受けるダメージ（推定）</h3>${dmgList(a.opp_attacks, mon("me"), false)}
    ${a.speed ? `<p class="muted">素早さ: 自分 ${a.speed.mine} / 相手 ${a.speed.opp_range ? `${a.speed.opp_range.min}〜${a.speed.opp_range.max}（スカーフなら${a.speed.opp_range.max_scarf}）` : "-"}・自分が先に動く確率 ${pct(a.speed.p_faster)}</p>` : ""}</div>
  <details class="card"><summary>相手の型の仮説</summary>${(a.hypotheses || []).map((h) => `<div style="margin:6px 0"><b>${pct(h.w)}</b> ${esc(h.item || "持ち物不明")}・${esc(h.ability)}・${esc(h.nature)} <span class="muted">${esc(spLine(h.sp))}</span><br>${esc(h.moves.join("・"))}<br><span class="muted">${esc(h.note)}</span></div>`).join("")}</details>
  <details class="card"><summary>前提と限界</summary>${a.assumptions.map((x) => `<div class="muted">・${esc(x)}</div>`).join("")}</details>
  ${a.secs != null ? `<p class="muted">分析にかかった時間: ${a.secs}秒</p>` : ""}`;
}
function dmgList(rows, target, mine) {
  if (!rows || !rows.length) return '<p class="muted">なし</p>';
  const hp = target ? target.hp_pct : 100;
  return rows.map((r) => `<div style="margin:6px 0"><div class="row" style="gap:4px"><b style="flex:2 1 120px">${esc(r.name)}</b><span class="num" style="flex:0 0 auto">${r.min}〜${r.max}%</span></div>${hpBar(hp, r.min, r.max)}<div class="muted">${mine ? esc(r.ko_text) + "・" : ""}このターン倒す確率 ${pct(r.ko)}${r.basis ? "・" + esc(r.basis) : ""}</div></div>`).join("");
}
function editSide(side) {
  const st = S.battle.state, sd = st[side], m = mon(side);
  const team = sd.team;
  const opts = team.map((x, i) => `<option value="${i}"${i === sd.active ? " selected" : ""}>${esc(spName(x.species))}${x.hp_pct <= 0 ? "（ひんし）" : ""}</option>`).join("");
  const sp = m ? N.sp[m.species] : null;
  openSheet(`<h2>${side === "me" ? "自分" : "相手"}の状態</h2>
  <div class="row"><div><label for="e-act">場のポケモン（交代）</label><select id="e-act">${sd.active == null ? '<option value="">-</option>' : ""}${opts}</select></div>${side === "opp" ? `<div><label for="e-new">見せ合いにいないポケモン</label><input id="e-new" data-sg="species" autocomplete="off"></div>` : ""}</div>
  ${m ? `<h3>HP</h3><div class="row"><div><label for="e-hp">残りHP（%）</label><input id="e-hp" type="number" inputmode="decimal" min="0" max="100" step="0.1" value="${Math.round(m.hp_pct * 10) / 10}"></div>${side === "me" && m.max_hp ? `<div><label for="e-hpa">実数値（最大 ${m.max_hp}）</label><input id="e-hpa" type="number" inputmode="numeric" min="0" max="${m.max_hp}" value="${m.hp_abs ?? ""}"></div>` : ""}</div>
  <input type="range" id="e-hpr" min="0" max="100" step="1" value="${Math.round(m.hp_pct)}" aria-label="HP%" style="margin-top:6px">
  <div class="row" style="margin-top:8px"><div><label for="e-st">状態異常</label><select id="e-st">${Object.entries(STATUS).map(([k, l]) => `<option value="${k}"${(m.status || "") === k ? " selected" : ""}>${l}</option>`).join("")}</select></div>
  <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input type="checkbox" id="e-mega"${m.mega ? " checked" : ""}>メガシンカ済み</label>
  <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input type="checkbox" id="e-used"${m.item_consumed ? " checked" : ""}>持ち物を消費（タスキ等）</label></div>
  <h3>能力ランク</h3><div class="steps">${Object.keys(BOOST_JA).map((k) => `<div class="step"><span>${BOOST_JA[k]}</span><b id="bo-${k}">${m.boosts[k] || 0}</b><div><button type="button" data-bo="${k}" data-d="-1" aria-label="${BOOST_JA[k]}を下げる">−</button><button type="button" data-bo="${k}" data-d="1" aria-label="${BOOST_JA[k]}を上げる">＋</button></div></div>`).join("")}</div>
  ${side === "opp" ? `<h3>判明した情報</h3><div class="row"><div><label for="e-item">持ち物</label><input id="e-item" data-sg="items" autocomplete="off" value="${esc(m.item_known ? itemName(m.item) : "")}" placeholder="不明"></div><div><label for="e-ab">特性</label><select id="e-ab"><option value="">不明</option>${(sp ? sp.abilities : []).map((a) => `<option value="${esc(a)}"${m.ability_known && m.ability === a ? " selected" : ""}>${esc(abilName(a))}</option>`).join("")}</select></div></div>
    <div class="row" style="margin-top:6px">${[0, 1, 2, 3].map((i) => `<div><label for="e-m${i}">判明した技${i + 1}</label><input id="e-m${i}" data-sg="moves" data-sid="${esc(m.species)}" autocomplete="off" value="${esc(m.moves[i] ? moveName(m.moves[i]) : "")}"></div>`).join("")}</div>` : ""}` : ""}
  <div class="row" style="margin-top:14px"><button class="ghost" id="e-x">閉じる</button><button class="pri" id="e-ok">反映</button></div>`);
  const boosts = m ? { ...m.boosts } : {};
  $$("[data-bo]").forEach((b) => (b.onclick = () => { const k = b.dataset.bo; boosts[k] = clamp((boosts[k] || 0) + +b.dataset.d, -6, 6); $("#bo-" + k).textContent = boosts[k]; }));
  if (m) {
    $("#e-hpr").oninput = (e) => { $("#e-hp").value = e.target.value; if ($("#e-hpa")) $("#e-hpa").value = Math.round(m.max_hp * e.target.value / 100); };
    $("#e-hp").oninput = (e) => { $("#e-hpr").value = e.target.value; if ($("#e-hpa")) $("#e-hpa").value = Math.round(m.max_hp * e.target.value / 100); };
    if ($("#e-hpa")) $("#e-hpa").oninput = (e) => { const p = Math.round(1000 * clamp(+e.target.value, 0, m.max_hp) / m.max_hp) / 10; $("#e-hp").value = p; $("#e-hpr").value = Math.round(p); };
  }
  $("#e-x").onclick = closeSheet;
  $("#e-ok").onclick = async () => {
    let state = JSON.parse(JSON.stringify(st));
    const nm = side === "opp" && $("#e-new").value.trim();
    const actVal = $("#e-act").value;
    if (m) {
      const t = state[side].team[sd.active];
      const abs = $("#e-hpa") && $("#e-hpa").value !== "" ? +$("#e-hpa").value : null;
      if (abs != null && abs !== m.hp_abs) { t.hp_abs = clamp(abs, 0, m.max_hp); t.hp_pct = Math.round(1000 * t.hp_abs / m.max_hp) / 10; }
      else { t.hp_pct = clamp(+$("#e-hp").value || 0, 0, 100); if (t.max_hp) t.hp_abs = Math.round(t.max_hp * t.hp_pct / 100); }
      t.status = $("#e-st").value || null; t.mega = $("#e-mega").checked; t.item_consumed = $("#e-used").checked; t.boosts = { ...t.boosts, ...boosts };
      if (side === "opp") {
        const it = $("#e-item").value.trim();
        if (it) { const id = itemId(it); if (!id) { toast(`持ち物「${it}」が見つかりません`, true); return; } t.item = id; t.item_known = true; } else { t.item_known = false; t.item = null; }
        const ab = $("#e-ab").value; t.ability = ab || null; t.ability_known = !!ab;
        const mv = []; for (let i = 0; i < 4; i++) { const x = $("#e-m" + i).value.trim(); if (!x) continue; const id = moveId(x); if (!id) { toast(`技「${x}」が見つかりません`, true); return; } if (!mv.includes(id)) mv.push(id); }
        t.moves = mv;
      }
    }
    if (nm) {
      const id = spId(nm); if (!id) { toast(`「${nm}」が見つかりません`, true); return; }
      const r = await setOppBySpecies(state, id); if (!r) return; state = r;
    } else if (actVal !== "" && +actVal !== sd.active) {
      const r = await run("交代を反映中", "battle_set_active", state, side, +actVal); if (!r) return; state = r;
    }
    S.battle.state = state; S.battle.analysis = null; save(); closeSheet(); battleView();
  };
}
async function setOppBySpecies(state, id) {
  const s = JSON.parse(JSON.stringify(state));
  if (!s.opp.team.some((x) => x.species === id)) s.opp.team.push({ species: id, hp_pct: 100, hp_abs: null, max_hp: null, status: null, boosts: { atk: 0, def: 0, spa: 0, spd: 0, spe: 0, accuracy: 0, evasion: 0 }, mega: false, item: null, item_known: false, item_consumed: false, ability: null, ability_known: false, moves: [], nature: null, sp: null, revealed: true, last_move: null, notes: [] });
  return call("battle_set_active", s, "opp", s.opp.team.findIndex((x) => x.species === id)).catch((e) => { toast("交代を反映できませんでした: " + e.message, true); return null; });
}
function editField() {
  const st = S.battle.state;
  const sideHtml = (side, nm) => { const s = st[side].side || {}; return `<h3>${nm}の場</h3><div class="row">${Object.entries(SIDE_KEYS).map(([k, l]) => `<label style="display:flex;gap:6px;align-items:center;flex:1 1 45%;color:var(--ink);font-size:14px"><input type="checkbox" data-side="${side}" data-k="${k}"${s[k] ? " checked" : ""}>${l}</label>`).join("")}
    <div style="flex:1 1 45%"><label>まきびし</label><select data-side="${side}" data-k="spikes">${[0, 1, 2, 3].map((n) => `<option${(s.spikes || 0) === n ? " selected" : ""}>${n}</option>`).join("")}</select></div><div style="flex:1 1 45%"><label>どくびし</label><select data-side="${side}" data-k="toxic_spikes">${[0, 1, 2].map((n) => `<option${(s.toxic_spikes || 0) === n ? " selected" : ""}>${n}</option>`).join("")}</select></div></div>`; };
  openSheet(`<h2>場の状態</h2><div class="row"><div><label for="f-w">天候</label><select id="f-w">${Object.entries(WEATHER).map(([k, l]) => `<option value="${k}"${(st.weather || "") === k ? " selected" : ""}>${l}</option>`).join("")}</select></div><div><label for="f-t">フィールド</label><select id="f-t">${Object.entries(TERRAIN).map(([k, l]) => `<option value="${k}"${(st.terrain || "") === k ? " selected" : ""}>${l}</option>`).join("")}</select></div></div>
  <div class="row" style="margin-top:8px"><label style="display:flex;gap:6px;align-items:center;color:var(--ink)"><input type="checkbox" id="f-tr"${st.trick_room ? " checked" : ""}>トリックルーム</label><label style="display:flex;gap:6px;align-items:center;color:var(--ink)"><input type="checkbox" id="f-g"${st.gravity ? " checked" : ""}>じゅうりょく</label></div>
  ${sideHtml("me", "自分")}${sideHtml("opp", "相手")}<div class="row" style="margin-top:14px"><button class="ghost" id="f-x">閉じる</button><button class="pri" id="f-ok">反映</button></div>`);
  $("#f-x").onclick = closeSheet;
  $("#f-ok").onclick = () => {
    st.weather = $("#f-w").value || null; st.terrain = $("#f-t").value || null; st.trick_room = $("#f-tr").checked; st.gravity = $("#f-g").checked;
    $$("[data-side]").forEach((el) => { const s = st[el.dataset.side].side; s[el.dataset.k] = el.type === "checkbox" ? el.checked : +el.value; });
    S.battle.analysis = null; save(); closeSheet(); battleView();
  };
}
async function finishBattle() {
  openSheet(`<h2>対戦終了</h2><p class="sub">結果を選んで保存します。勝敗ではなく、各ターンの判断を記録した分析と比べて振り返ります。</p>
  <div class="row"><div><label for="x-res">結果</label><select id="x-res"><option value="win">勝ち</option><option value="loss">負け</option><option value="unknown">不明</option></select></div></div>
  <div class="row" style="margin-top:8px"><div><label for="x-memo">メモ</label><input id="x-memo" placeholder="任意"></div></div>
  <div class="row" style="margin-top:14px"><button class="ghost" id="x-discard">保存せずに終了</button><button class="ghost" id="x-x">戻る</button><button class="pri" id="x-ok">保存して振り返る</button></div>`);
  $("#x-x").onclick = closeSheet;
  $("#x-discard").onclick = async () => { if (!(await ask("この対戦の記録を破棄しますか？", "破棄する"))) return; S.battle = null; save(); closeSheet(); battleSetup(); };
  $("#x-ok").onclick = async () => {
    const B = S.battle, st = B.state;
    const rec = {
      result: $("#x-res").value, memo: $("#x-memo").value.trim(), started_at: B.started,
      my_pick: st.me.team.map((m) => m.species), opp_pick: st.opp.team.filter((m) => m.revealed).map((m) => m.species), opp_preview: st.opp_preview,
      names: { me: st.me.team.map((m) => spName(m.species)), opp: st.opp.team.filter((m) => m.revealed).map((m) => spName(m.species)) },
      selection: B.store, turns: st.log.map((t) => ({ turn: t.turn, my_action: t.my_action, my_label: labelOf(t), opp_action: t.opp_action, events: t.events || [], recommendation: t.recommendation })),
    };
    const rv = await run("振り返りを作成中", "review", rec); if (rv) rec.review = rv;
    if (await Store.put("battle_" + Date.now(), rec)) { S.battle = null; save(); closeSheet(); S.more = "hist"; S.openReview = rec; go("more"); }
  };
}
async function readShot(file) {
  if (!S.battle) return;
  const st = S.battle.state; const me = mon("me"), op = mon("opp");
  const prompt = `これは「Pokémon Champions」(ポケモンのシングルバトル) の対戦画面のスクリーンショットです。画面に実際に表示されている情報だけを読み取り、次のJSONだけを返してください（説明文なし）。読めない・表示されていない項目は null にしてください。推測で埋めないでください。
{"opp_species": "相手の場のポケモン名(日本語)", "opp_form": "相手の姿・フォルムの表記（「アローラのすがた」など。表示があれば）", "opp_hp_pct": 相手のHPバーの残り割合0-100, "opp_status": "やけど/まひ/どく/もうどく/ねむり/こおり または null",
 "my_species": "自分の場のポケモン名", "my_form": "自分の姿・フォルムの表記", "my_hp": 自分の現在HP(数値), "my_max_hp": 自分の最大HP(数値), "my_status": "...",
 "weather": "にほんばれ/あめ/すなあらし/ゆき または null", "terrain": "エレキフィールド/グラスフィールド/サイコフィールド/ミストフィールド または null",
 "opp_move": "メッセージ欄に出ている相手の技名 または null", "messages": ["画面のメッセージ文"]}
参考: 自分の選出は ${st.me.team.map((m) => spName(m.species)).join("、")}、相手の見せ合いは ${(st.opp_preview || []).map(spName).join("、")}、現在の場は 自分=${me ? spName(me.species) : "-"} 相手=${op ? spName(op.species) : "-"}。`;
  const out = await readImage(file, prompt);
  if (!out || !S.battle) return;
  const rev = (k) => Object.entries(k).reduce((a, [x, y]) => ((a[y] = x), a), {});
  // a name without its form label: prefer the form already known in this battle (team / team preview)
  const known = (name, form, pool) => { const p = pickForm(name, { form }); if (!p.id) return null; const n = N.sp[p.id].num; return (!unk(form) && pool.find((id) => N.sp[id] && N.sp[id].num === n)) || p.id; };
  const oppId = known(out.opp_species, out.opp_form, [...(st.opp_preview || []), ...st.opp.team.map((x) => x.species)]);
  const myId = known(out.my_species, out.my_form, st.me.team.map((x) => x.species));
  const stR = rev(STATUS), wR = rev(WEATHER), tR = rev(TERRAIN);
  const items = [
    ["opp_species", "相手の場のポケモン", out.opp_species, oppId ? spName(oppId) : null],
    ["opp_hp_pct", "相手のHP%", out.opp_hp_pct, typeof out.opp_hp_pct === "number" && out.opp_hp_pct >= 0 && out.opp_hp_pct <= 100 ? out.opp_hp_pct : null],
    ["opp_status", "相手の状態異常", out.opp_status, out.opp_status && stR[out.opp_status] ? out.opp_status : null],
    ["my_species", "自分の場のポケモン", out.my_species, myId && st.me.team.some((m) => m.species === myId) ? spName(myId) : null],
    ["my_hp", "自分の残りHP（実数値）", out.my_hp, typeof out.my_hp === "number" && out.my_hp >= 0 ? out.my_hp : null],
    ["my_status", "自分の状態異常", out.my_status, out.my_status && stR[out.my_status] ? out.my_status : null],
    ["weather", "天候", out.weather, out.weather && wR[out.weather] ? out.weather : null],
    ["terrain", "フィールド", out.terrain, out.terrain && tR[out.terrain] ? out.terrain : null],
    ["opp_move", "相手の技", out.opp_move, moveId(out.opp_move) ? moveName(moveId(out.opp_move)) : null],
  ].filter((x) => x[2] != null && x[2] !== "");
  openSheet(`<h2>読み取り結果の確認</h2><p class="sub">すべて<b>未確定</b>です。辞書と一致した項目にはチェックを入れてあります。違う項目はチェックを外すか直してから反映してください。</p>
  ${items.length ? items.map(([k, l, raw, val]) => `<div class="row" style="margin:6px 0"><label style="flex:0 0 auto;display:flex;align-items:center"><input type="checkbox" class="sh-ok" data-k="${k}"${val != null ? " checked" : ""} aria-label="${esc(l)}を反映"></label><div style="flex:3 1 200px"><label for="sh-${k}">${esc(l)}${val == null ? '（<span style="color:var(--bad)">辞書と一致しません</span>）' : ""}</label><input id="sh-${k}" value="${esc(val ?? raw)}"></div></div>`).join("") : '<div class="warn">読み取れた項目がありません。</div>'}
  ${(out.messages || []).length ? `<details><summary>読み取ったメッセージ</summary>${out.messages.map((m) => `<div class="muted">${esc(m)}</div>`).join("")}</details>` : ""}
  <div class="row" style="margin-top:14px"><button class="ghost" id="sh-x">閉じる</button><button class="pri" id="sh-ok">チェックした項目を反映</button></div>`);
  $("#sh-x").onclick = closeSheet;
  $("#sh-ok").onclick = async () => {
    let state = JSON.parse(JSON.stringify(S.battle.state)); const errs = [];
    const val = (k) => $("#sh-" + k).value.trim();
    const on = new Set($$(".sh-ok").filter((c) => c.checked).map((c) => c.dataset.k));
    if (on.has("opp_species")) { const id = spId(val("opp_species")); if (!id) errs.push("相手のポケモン名"); else { const r = await setOppBySpecies(state, id); if (r) state = r; } }
    if (on.has("my_species")) { const id = spId(val("my_species")); const i = state.me.team.findIndex((m) => m.species === id); if (i < 0) errs.push("自分のポケモン名"); else if (i !== state.me.active) { const r = await call("battle_set_active", state, "me", i).catch(() => null); if (r) state = r; } }
    const om = state.opp.team[state.opp.active], mm = state.me.team[state.me.active];
    if (on.has("opp_hp_pct") && om) { const v = +val("opp_hp_pct"); if (isNaN(v) || v < 0 || v > 100) errs.push("相手のHP%"); else om.hp_pct = v; }
    if (on.has("my_hp") && mm) { const v = +val("my_hp"); if (isNaN(v) || v < 0 || v > mm.max_hp) errs.push("自分のHP"); else { mm.hp_abs = v; mm.hp_pct = Math.round(1000 * v / mm.max_hp) / 10; } }
    if (on.has("opp_status") && om) { const v = stR[val("opp_status")]; if (v == null) errs.push("相手の状態異常"); else om.status = v || null; }
    if (on.has("my_status") && mm) { const v = stR[val("my_status")]; if (v == null) errs.push("自分の状態異常"); else mm.status = v || null; }
    if (on.has("weather")) { const v = wR[val("weather")]; if (v == null) errs.push("天候"); else state.weather = v || null; }
    if (on.has("terrain")) { const v = tR[val("terrain")]; if (v == null) errs.push("フィールド"); else state.terrain = v || null; }
    if (on.has("opp_move") && om) { const id = moveId(val("opp_move")); if (!id) errs.push("相手の技"); else if (!om.moves.includes(id) && om.moves.length < 4) om.moves.push(id); }
    if (errs.length) { toast("次の項目は値が正しくないため反映しませんでした: " + errs.join("、"), true); }
    S.battle.state = state; S.battle.analysis = null; save(); closeSheet(); battleView();
  };
}
function parseJson(t) { if (!t) return null; const m = t.match(/\{[\s\S]*\}/); if (!m) return null; try { return JSON.parse(m[0]); } catch (e) { return null; } }
async function shrink(file) {
  try {
    const bmp = await createImageBitmap(file); const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas"); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return await new Promise((r) => c.toBlob((b) => r(b || file), "image/jpeg", 0.88));
  } catch (e) { return file; }
}

// ------------------------------------------------------------------ screenshot input (pick a file, or paste)
// Reading needs the "sample" capability with images. Every value read is shown for confirmation before it is used.
const SHOT = { sample: undefined, active: null };
async function shotSample() {
  if (SHOT.sample !== undefined) return SHOT.sample;
  let c = null;
  try { c = window.claude && window.claude.use ? await window.claude.use("sample") : null; } catch (e) { c = null; }
  if (c && c.limits) { try { const lim = await c.limits(); if (!lim.images) c = null; } catch (e) { /* assume images are allowed */ } }
  return (SHOT.sample = c);
}
function shotBox(id, title) {
  return `<div class="shot" id="${id}" hidden><div class="muted" style="margin-bottom:6px">${esc(title)}</div>
    <div class="row"><button type="button" data-shot="pick">画像を選ぶ</button><button type="button" data-shot="clip">貼り付け</button></div>
    <div class="shot-paste" contenteditable="true" inputmode="none" role="textbox" aria-label="スクリーンショットの貼り付け欄">コピーしたスクショは、ここを長押し →「ペースト」でも入れられます</div>
    <input type="file" accept="image/*" hidden></div>`;
}
const clipImage = (dt) => { for (const it of (dt && dt.items) || []) if (it.kind === "file" && it.type.startsWith("image/")) return it.getAsFile(); return null; };
// Shows the box once reading is available and routes picked, pasted or clipboard images to handler(file).
async function bindShot(id, handler) {
  const c = await shotSample(); const box = $("#" + id);
  if (!c || !box || !box.isConnected) return;
  box.hidden = false; SHOT.active = { box, handler };
  const file = $("input[type=file]", box), area = $(".shot-paste", box), text = area.textContent;
  $('[data-shot="pick"]', box).onclick = () => file.click();
  file.onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) handler(f); };
  $('[data-shot="clip"]', box).onclick = async () => {
    try {
      for (const it of await navigator.clipboard.read()) { const t = it.types.find((x) => x.startsWith("image/")); if (t) { handler(await it.getType(t)); return; } }
      toast("クリップボードに画像がありません。スクショを撮って「コピー」してから押してください", true);
    } catch (e) { toast("この画面では直接読めませんでした。下の欄を長押し →「ペースト」で入れてください", true); area.focus(); }
  };
  area.addEventListener("paste", (e) => { e.preventDefault(); e.stopPropagation(); const f = clipImage(e.clipboardData); if (f) handler(f); else toast("画像ではないようです", true); });
  area.addEventListener("input", () => { area.textContent = text; }); // never keeps typed text or pasted HTML
}
// Pasting anywhere outside a text field (a computer's Ctrl+V / ⌘V) goes to the box on the current screen.
document.addEventListener("paste", (e) => {
  const t = e.target; if (t && (t.closest("input, textarea, [contenteditable]"))) return;
  const a = SHOT.active; if (!a || !a.box.isConnected || a.box.hidden) return;
  const f = clipImage(e.clipboardData); if (f) { e.preventDefault(); a.handler(f); }
});
// Sends one image with a prompt and returns the parsed JSON, or null after telling the user why.
async function readImage(file, prompt) {
  const sample = await shotSample(); if (!sample) { toast("この環境では画像を読み取れません", true); return null; }
  const blob = await shrink(file);
  busyN++; $("#busy").classList.add("on"); $("#busymsg").textContent = "画像を読み取り中…";
  try { const r = await sample(prompt, { images: [blob] }); const out = parseJson(r && r.text); if (!out) toast("読み取り結果を解釈できませんでした", true); return out; }
  catch (e) { toast(e.code === "not_granted" ? "画像読み取りが許可されていません" : e.code === "rate_limited" ? "混み合っています。少し待ってから試してください" : "読み取りに失敗しました: " + (e.message || e), true); return null; }
  finally { busyN = 0; $("#busy").classList.remove("on"); }
}
const unk = (v) => (v == null || v === "" || v === "null" ? null : v);

// Regional forms and other formes can share the name shown on screen (キュウコン / キュウコン（アローラのすがた）).
// The form label, the types, the ability and the dex number narrow the candidates; each filter applies only if something is left.
const typeIdOf = (t) => { t = unk(t); if (!t) return null; if (G.types[t]) return t; const k = kana(t); return Object.keys(G.types).find((id) => kana(G.types[id]) === k) || null; };
function pickForm(name, opt = {}) {
  name = unk(name); const form = unk(opt.form);
  const exact = spId(name), direct = form && name ? spId(`${name}（${form}）`) || spId(name + form) : null;
  if (direct) return { id: direct, cands: [direct], by: "表記" };
  const num = exact ? N.sp[exact].num : Number.isInteger(opt.num) ? opt.num : null;
  let c = num == null ? [] : G.species.filter((x) => x.num === num && !x.mega);
  if (c.length <= 1) return { id: exact || (c[0] && c[0].id) || null, cands: c.map((x) => x.id), by: null };
  const by = [];
  const keep = (label, f) => { const x = c.filter(f); if (x.length && x.length < c.length) { c = x; by.push(label); } };
  if (form) { const k = kana(form).replace(/のすがた|すがた|ふぉるむ/g, ""); if (k) keep("表記", (x) => kana(x.name).includes(k)); }
  const types = (Array.isArray(opt.types) ? opt.types : []).map(typeIdOf).filter(Boolean);
  if (types.length) keep("タイプ", (x) => x.types.length === types.length && types.every((t) => x.types.includes(t)));
  if (opt.ability) { const a = abilId(opt.ability); if (a) keep("特性", (x) => x.abilities.includes(a)); }
  const id = c.length === 1 ? c[0].id : (c.find((x) => x.id === exact) || c[0]).id;
  return { id, cands: c.map((x) => x.id), by: by.join("・") || null };
}

// 構築: party / box / summary screens -> up to 6 sets
async function readTeamShot(file) {
  const out = await readImage(file, `これは「Pokémon Champions」(ポケモンのシングルバトル) のスクリーンショットです（パーティ・ボックス・ポケモンの詳細（個別設定）などの画面）。画面に実際に表示されている自分のポケモンの情報だけを読み取り、次のJSONだけを返してください（説明文なし）。
表示されていない・読めない項目は null にしてください。推測で埋めないでください。名前は画面の表記（日本語）のまま書いてください。
{"mons":[{"species":"ポケモン名","form":"「アローラのすがた」などの姿・フォルムの表記","types":["タイプ名"],"num":図鑑番号,"item":"持ち物","ability":"特性","nature":"性格名（「能力補正」などの欄に出ている名前）","nature_up":"上昇補正の矢印が付いた能力のキー","nature_down":"下降補正の矢印が付いた能力のキー","marks_visible":true,"moves":["技名"],"stats":{"hp":実数値,"atk":実数値,"def":実数値,"spa":実数値,"spd":実数値,"spe":実数値},"sp":{"hp":数値,"atk":数値,"def":数値,"spa":数値,"spd":数値,"spe":数値}}]}
能力のキー: hp=HP, atk=こうげき, def=ぼうぎょ, spa=とくこう, spd=とくぼう, spe=すばやさ。
詳細画面の能力一覧は、各行が「能力名・補正の矢印（あれば）・実数値・バー・能力ポイント」の順です。実数値を stats に、行の右端の数字（能力ポイント、0〜32）を sp に入れてください。
補正の矢印: 赤・ピンクの上向きの矢印が付いた能力が nature_up、青の下向きの矢印が付いた能力が nature_down です。
能力一覧が表示されていて矢印が1つも無ければ marks_visible を true、nature_up と nature_down を null に。能力一覧が表示されていない画面では marks_visible・stats・sp を null に。
姿・フォルムの表記（図鑑番号の横など）とタイプが表示されていれば、必ず form と types に入れてください。species には表記を含めず名前だけを入れてください。
mons は画面の並び順で最大6体。`);
  if (!out || !Array.isArray(out.mons)) { if (out) toast("ポケモンを読み取れませんでした", true); return; }
  const STAT_FULL = { hp: "HP", atk: "こうげき", def: "ぼうぎょ", spa: "とくこう", spd: "とくぼう", spe: "すばやさ" };
  const int = (x) => (typeof x === "number" ? x : typeof x === "string" && /^\s*\d+\s*$/.test(x) ? parseInt(x, 10) : null);
  const six = (o, ok) => { if (!o || typeof o !== "object") return null; const v = STAT_KEYS.map((k) => int(o[k])); return v.every((x) => Number.isInteger(x) && ok(x)) ? Object.fromEntries(STAT_KEYS.map((k, i) => [k, v[i]])) : null; };
  const statKey = (x) => (STAT_KEYS.includes(x) && x !== "hp" ? x : Object.keys(STAT_FULL).find((k) => k !== "hp" && STAT_FULL[k] === x) || null);
  const rows = [];
  for (const m of out.mons.slice(0, 6)) {
    const it = unk(m.item), iid = it ? itemId(it) : null;
    const ab = unk(m.ability), aid = ab ? abilId(ab) : null;
    const na = unk(m.nature), nid = na ? natId(na) : null;
    const mv = (Array.isArray(m.moves) ? m.moves : []).map(unk).filter(Boolean).slice(0, 4);
    const mids = mv.map((x) => moveId(x));
    let sp = six(m.sp, (x) => x >= 0 && x <= 32); if (sp && STAT_KEYS.reduce((t, k) => t + sp[k], 0) > 66) sp = null;
    const seen = six(m.stats, (x) => x > 0 && x < 1000);
    const up = statKey(unk(m.nature_up)), down = statKey(unk(m.nature_down));
    const neutral = m.marks_visible === true && !up && !down;
    const note = [], info = [], warn = [];
    const pf = pickForm(m.species, { form: m.form, types: m.types, num: int(m.num), ability: ab });
    let sid = pf.id;
    const forms = sid ? G.species.filter((x) => x.num === N.sp[sid].num && !x.mega).map((x) => x.id) : [];
    if (seen && forms.length > 1) {
      // try every form with this dex number against the stat values
      const all = forms;
      const fit = [];
      for (const id of all) { const r = await call("infer_stats", id, seen, up, down, neutral, nid, sp).catch(() => null); if (r && r.verified) fit.push(id); }
      const inC = fit.filter((id) => pf.cands.includes(id));
      if (inC.length === 1 && (inC[0] !== sid || pf.cands.length > 1)) { sid = inC[0]; pf.by = (pf.by ? pf.by + "・" : "") + "実数値"; }
      else if (!inC.length && fit.length === 1) { warn.push(`${spName(sid)} では実数値が合わず、${spName(fit[0])} なら一致するため、そちらにしました`); sid = fit[0]; pf.by = "実数値"; }
    }
    if (forms.length > 1) {
      if (pf.by) info.push(`姿: ${pf.by}から判定`);
      else warn.push(`${N.sp[sid].name} には別の姿があります。姿が読み取れなかったので、違っていたら各枠で直してください`);
    }
    const s = N.sp[sid];
    if (it && !iid) note.push(`持ち物「${it}」`); if (ab && !(aid && s && s.abilities.includes(aid))) note.push(`特性「${ab}」`); if (na && !nid) note.push(`性格「${na}」`);
    mv.forEach((x, i) => { if (!mids[i]) note.push(`技「${x}」`); });
    let nature = nid, ok = false;
    if (sid && (seen || (up && down) || neutral || nid)) {
      const r = await call("infer_stats", sid, seen, up, down, neutral, nid, sp).catch(() => null);
      if (r) {
        nature = r.nature || nid;
        if (r.source === "marks") info.push(up ? `↑${STAT_FULL[up]} ↓${STAT_FULL[down]} から判定` : "補正の矢印なし（無補正）");
        else if (r.source === "name") info.push("性格名から");
        else if (r.source === "stats") info.push("実数値から逆算");
        if (r.verified === true) { ok = true; info.push("実数値と一致"); }
        else if (r.verified === false) warn.push(`実数値と合いません（実数値から計算すると ${r.stats_natures.length ? r.stats_natures.map(natName).join("・") : "該当する性格なし。読み取りの誤りの可能性"}）`);
        if (r.name_conflict) warn.push(`画面の性格名「${na}」と矢印が食い違っています（矢印を優先）`);
        if (r.sp) { if (r.sp_from_stats && !sp) info.push("SPは実数値から逆算"); sp = r.sp; }
        if (r.sp_mismatch.length) warn.push(`SP（${r.sp_mismatch.map((k) => STAT_FULL[k]).join("・")}）の読み取りが実数値と合わないため、実数値から計算した値にしました`);
        if (r.sp_ambiguous.length) info.push(`${r.sp_ambiguous.map((k) => STAT_FULL[k]).join("・")}のSPは実数値だけでは1つに決まらないため小さい方`);
      }
    }
    const set = sid ? { species: sid, ability: aid && s.abilities.includes(aid) ? aid : null, item: iid, nature, sp, moves: [...new Set(mids.filter(Boolean))] } : null;
    rows.push({ raw: unk(m.species) || "（名前なし）", set, note, info, warn, ok });
  }
  if (!rows.length) { toast("ポケモンを読み取れませんでした", true); return; }
  const missing = (s) => [!s.ability && "特性", !s.item && "持ち物", !s.nature && "性格", !s.sp && "SP", s.moves.length < 4 && "技"].filter(Boolean);
  openSheet(`<h2>読み取り結果の確認</h2><p class="sub">画面に表示されていた分だけ読み取りました。<b>未確定</b>なので、確認してから反映してください。辞書と一致しない項目は反映しません。</p>
    ${rows.map((r, i) => `<div class="card" style="margin:8px 0"><label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:16px"><input type="checkbox" class="tr-ok" data-i="${i}"${r.set ? " checked" : " disabled"}><span><b>${esc(r.set ? spName(r.set.species) : r.raw)}</b> ${r.set ? chips(N.sp[r.set.species].types) : '<span style="color:var(--bad)">名前が辞書と一致しません</span>'}</span></label>
      ${r.set ? `<div class="muted">${esc(r.set.ability ? abilName(r.set.ability) : "特性 -")} / ${esc(r.set.item ? itemName(r.set.item) : "持ち物 -")} / ${esc(r.set.nature ? natName(r.set.nature) : "性格 -")}${r.info.length ? `（${esc(r.info.join("、"))}）` : ""}${r.ok ? ' <b style="color:var(--ok)">✓</b>' : ""}<br>技 ${esc(r.set.moves.map(moveName).join("・") || "-")}<br>${r.set.sp ? esc(spLine(r.set.sp)) : "SP -"}</div>
        ${missing(r.set).length ? `<div class="muted">読み取れなかった項目: ${esc(missing(r.set).join("・"))}</div>` : ""}` : ""}
      ${r.warn.map((w) => `<div class="warn">${esc(w)}</div>`).join("")}
      ${r.note.length ? `<div class="warn">辞書と一致せず反映しない: ${esc(r.note.join("、"))}</div>` : ""}</div>`).join("")}
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink);font-size:15px;margin:10px 0"><input type="checkbox" id="tr-fill"><span>読み取れなかった項目を使用率上位の型で補う（<b>推定</b>）</span></label>
    <div class="row"><div><label for="tr-where">入れる場所</label><select id="tr-where"><option value="empty">空いている枠に追加</option><option value="replace">今のパーティと置き換え</option></select></div></div>
    <div class="row" style="margin-top:14px"><button class="ghost" id="tr-x">閉じる</button><button class="pri" id="tr-go">反映</button></div>`);
  $("#tr-x").onclick = closeSheet;
  $("#tr-go").onclick = async () => {
    const pick = $$(".tr-ok").filter((c) => c.checked).map((c) => rows[+c.dataset.i].set);
    if (!pick.length) { toast("反映するポケモンを選んでください", true); return; }
    const fill = $("#tr-fill").checked, sets = [];
    for (const s0 of pick) {
      const s = { ...s0, sp: s0.sp || {}, moves: [...s0.moves] };
      if (fill) {
        const x = await run("型を推定中", "likely_set", s.species, {});
        if (x) {
          if (!s.ability) s.ability = x.ability; if (!s.item) s.item = x.item; if (!s.nature) s.nature = x.nature; if (!s0.sp) s.sp = x.sp || {};
          for (const m of x.moves || []) if (s.moves.length < 4 && !s.moves.includes(m)) s.moves.push(m);
        }
      }
      if (!s.ability) s.ability = N.sp[s.species].abilities[0]; if (!s.nature) s.nature = "hardy";
      sets.push(s);
    }
    let team;
    if ($("#tr-where").value === "replace") team = [...sets, ...Array(6).fill(null)].slice(0, 6);
    else { team = [...S.team]; for (const s of sets) { const i = team.findIndex((x) => !x || !x.species); if (i < 0) break; team[i] = s; } }
    const placed = team.filter((x) => sets.includes(x)).length;
    S.team = team; save(); closeSheet(); if (S.tab === "team") pageTeam();
    toast(`${placed}体を入れました${placed < sets.length ? `（枠が足りず${sets.length - placed}体は入れていません）` : ""}${fill ? "。補った項目は推定です" : ""}。特性・性格が読めなかった場合は仮の値なので、各枠で確認してください`);
  };
}

// 選出・対戦開始: team preview -> the opponent's 6
async function readPreviewShot(file, apply) {
  // The team-preview screen shows the opponent only as small figures with type icons, no names.
  // Types are easy to read reliably, so they constrain the names: candidates must have exactly those types.
  const pool = G.species.filter((s) => s.legal && !s.mega).sort((a, b) => (a.rank || 999) - (b.rank || 999));
  const out = await readImage(file, `これは「Pokémon Champions」(ポケモンのシングルバトル) の見せ合い（選出）画面のスクリーンショットです。
画面の左側の名前付きの一覧は自分のポケモンです。相手のポケモンは画面の右側の縦の列に6体並んでいて、名前は表示されず、小さな姿と、その右上の1〜2個のタイプアイコンだけが出ています（右側に名前が出ている場合は、それを読んでください）。
相手の6体それぞれについて、上から順に次のJSONだけを返してください（説明文なし）。
{"opp":[{"types":["タイプ名(日本語)"],"candidates":["姿から考えられるポケモン名(日本語)を可能性の高い順に最大3つ"],"form":"リージョンフォームなどの姿（例: アローラのすがた。分かる場合だけ）","from":"look"}],"mine":["左側の自分のポケモン名"]}
types はタイプアイコンの色と図柄から読み取ってください（例: かくとう=橙に拳、こおり=水色に雪の結晶、みず=青にしずく、エスパー=ピンクの花形、どく=紫、あく=黒っぽい顔、じめん=茶色の地層、いわ=灰白の岩）。読めないアイコンは入れないでください。
candidates は、読み取ったタイプと矛盾しないポケモンから選んでください。参考: このルールで使えるポケモン（使用率順）: ${pool.slice(0, 220).map((s) => s.name).join("、")}
名前が文字で表示されていて、それを読んだ場合だけ from を "text" にしてください。判断できない欄は candidates を空にしてください。`);
  if (!out || !Array.isArray(out.opp)) { if (out) toast("相手のポケモンを読み取れませんでした", true); return; }
  const sameTypes = (id, ts) => { const t = N.sp[id].types; return t.length === ts.length && ts.every((x) => t.includes(x)); };
  const rows = out.opp.slice(0, 6).map((o) => {
    o = typeof o === "string" ? { candidates: [o], from: "text" } : o || {};
    const names = [...(Array.isArray(o.candidates) ? o.candidates : []), o.name].map(unk).filter(Boolean);
    const types = [...new Set((Array.isArray(o.types) ? o.types : []).map(typeIdOf).filter(Boolean))].slice(0, 2);
    const read = [...new Set(names.map((n) => pickForm(n, { form: o.form, types }).id).filter(Boolean))];
    // with types read: keep only candidates of exactly those types, then add the most used legal ones that fit
    const fit = types.length ? read.filter((id) => sameTypes(id, types)) : read;
    const more = types.length ? pool.filter((s) => sameTypes(s.id, types) && !fit.includes(s.id)).map((s) => s.id) : [];
    const opts = [...fit, ...more].slice(0, 6);
    return { raw: names[0] || null, id: opts[0] || null, types, opts, look: o.from !== "text",
      dropped: read.filter((id) => !fit.includes(id)), byType: !fit.length && more.length > 0 };
  });
  while (rows.length < 6) rows.push({ raw: null, id: null, types: [], opts: [], look: false, dropped: [] });
  openSheet(`<h2>相手の6体（読み取り結果）</h2><p class="sub"><b>未確定</b>です。この画面には相手の名前が出ないため、姿とタイプアイコンからの<b>推定</b>です。タイプが読めた欄は、そのタイプのポケモンだけを候補にしています。下の候補をタップするか、名前を直してから反映してください。</p>
    ${rows.map((r, i) => `<div class="card" style="margin:8px 0;padding:10px 12px"><label for="pv${i}">${i + 1}${r.types.length ? " " + chips(r.types) : ' <span class="muted">タイプ不明</span>'}${r.byType ? ' <span style="color:var(--mid)">（姿で決まらず、タイプと使用率から）</span>' : ""}</label>
      <input id="pv${i}" data-sg="species" autocomplete="off" value="${esc(r.id ? spName(r.id) : "")}" placeholder="${esc(r.raw || "名前を入力")}">
      ${r.opts.length > 1 ? `<div class="row" style="margin-top:6px;gap:6px">${r.opts.map((id) => `<button type="button" class="pv-c" data-i="${i}" data-v="${esc(spName(id))}" style="flex:0 1 auto;min-height:34px;padding:0 10px;font-size:13px">${esc(spName(id))}</button>`).join("")}</div>` : ""}
      ${r.dropped.length ? `<div class="muted" style="margin-top:6px">タイプが合わないため外した候補: ${esc(r.dropped.map(spName).join("、"))}（タイプの読み違いならタップ） ${r.dropped.map((id) => `<button type="button" class="pv-c ghost" data-i="${i}" data-v="${esc(spName(id))}" style="min-height:30px;padding:0 8px;font-size:12px">${esc(spName(id))}</button>`).join(" ")}</div>` : ""}</div>`).join("")}
    <div class="row" style="margin-top:14px"><button class="ghost" id="pv-x">閉じる</button><button class="pri" id="pv-go">反映</button></div>`);
  $$(".pv-c").forEach((b) => (b.onclick = () => { $("#pv" + b.dataset.i).value = b.dataset.v; }));
  $("#pv-x").onclick = closeSheet;
  $("#pv-go").onclick = () => {
    const txt = rows.map((_, i) => $("#pv" + i).value.trim()), ids = txt.map((t) => spId(t));
    const bad = txt.filter((t, i) => t && !ids[i]); if (bad.length) { toast("見つからない名前: " + bad.join("、"), true); return; }
    closeSheet(); apply(ids.map((x) => x || "")); toast("相手の6体を入れました");
  };
}

// ------------------------------------------------------------------ ダメ計
function pageDmg() {
  const D = S.dmg;
  const side = (k, c, title) => {
    const s = D[k]; const sp = s && N.sp[s.species];
    return `<div class="card"><div class="muted">${title}</div>${sp ? `<b style="font-size:19px">${esc(sp.name)}</b> ${chips(sp.types)}<div class="muted">${esc(abilName(s.ability))} / ${esc(setLine(s))}<br>${esc(spLine(s.sp))}</div>` : '<b style="color:var(--mute)">未設定</b>'}
    <div class="row" style="margin-top:8px"><button data-set="${k}">${sp ? "型を編集" : "ポケモンを選ぶ"}</button><select data-team="${k}" aria-label="パーティから"><option value="">パーティから…</option>${teamSets().map((t, i) => `<option value="${i}">${esc(spName(t.species))}</option>`).join("")}</select></div>
    <div class="row" style="margin-top:8px"><div><label for="${c}-hp">HP%</label><input id="${c}-hp" type="number" inputmode="decimal" min="1" max="100" value="${D[c].hp ?? 100}"></div><div><label for="${c}-st">状態</label><select id="${c}-st">${Object.entries(STATUS).map(([x, l]) => `<option value="${x}"${(D[c].status || "") === x ? " selected" : ""}>${l}</option>`).join("")}</select></div>
    <label style="display:flex;gap:6px;align-items:center;color:var(--ink)"><input type="checkbox" id="${c}-mega"${D[c].mega !== false ? " checked" : ""}>メガシンカ</label></div>
    <div class="steps" style="margin-top:8px">${Object.keys(BOOST_JA).map((b) => `<div class="step"><span>${BOOST_JA[b]}</span><b id="${c}-b-${b}">${D[c].boosts[b] || 0}</b><div><button type="button" data-c="${c}" data-b="${b}" data-d="-1" aria-label="${BOOST_JA[b]}を下げる">−</button><button type="button" data-c="${c}" data-b="${b}" data-d="1" aria-label="${BOOST_JA[b]}を上げる">＋</button></div></div>`).join("")}</div></div>`;
  };
  const F = D.field;
  view().innerHTML = `<h2>ダメージ計算</h2><p class="sub">Lv50・Champions のSP式。両方向の技を一度に計算します。</p>
  <div class="grid2">${side("att", "ac", "こちら")}${side("def", "dc", "相手")}</div>
  <details class="card"><summary>場の状態</summary><div class="row"><div><label for="df-w">天候</label><select id="df-w">${Object.entries(WEATHER).map(([k, l]) => `<option value="${k}"${(F.weather || "") === k ? " selected" : ""}>${l}</option>`).join("")}</select></div><div><label for="df-t">フィールド</label><select id="df-t">${Object.entries(TERRAIN).map(([k, l]) => `<option value="${k}"${(F.terrain || "") === k ? " selected" : ""}>${l}</option>`).join("")}</select></div></div>
    <div class="row" style="margin-top:6px">${[["df-tr", "trick_room", "トリックルーム"], ["df-g", "gravity", "じゅうりょく"]].map(([id, k, l]) => `<label style="display:flex;gap:6px;align-items:center;color:var(--ink)"><input type="checkbox" id="${id}"${F[k] ? " checked" : ""}>${l}</label>`).join("")}</div>
    <div class="row" style="margin-top:6px">${[["atk_side", "こちら"], ["def_side", "相手"]].map(([s, nm]) => ["reflect", "light_screen", "aurora_veil", "tailwind"].map((k) => `<label style="display:flex;gap:6px;align-items:center;color:var(--ink);font-size:14px;flex:1 1 45%"><input type="checkbox" class="df-side" data-s="${s}" data-k="${k}"${(F[s] || {})[k] ? " checked" : ""}>${nm}の${SIDE_KEYS[k]}</label>`).join("")).join("")}</div></details>
  <div class="row"><button class="ghost" id="d-swap">左右を入れ替え</button><button class="pri" id="d-go">計算</button></div><div id="d-out"></div>`;
  const readCond = () => {
    for (const c of ["ac", "dc"]) { D[c].hp = clamp(+$(`#${c}-hp`).value || 100, 1, 100); D[c].status = $(`#${c}-st`).value || null; D[c].mega = $(`#${c}-mega`).checked; }
    F.weather = $("#df-w").value || null; F.terrain = $("#df-t").value || null; F.trick_room = $("#df-tr").checked; F.gravity = $("#df-g").checked;
    F.atk_side = {}; F.def_side = {}; $$(".df-side").forEach((el) => { F[el.dataset.s][el.dataset.k] = el.checked; });
    save();
  };
  $$("[data-set]").forEach((b) => (b.onclick = () => { readCond(); const k = b.dataset.set; openSetEditor(D[k], k === "att" ? "こちら" : "相手", (s) => { D[k] = s; save(); pageDmg(); }); }));
  $$("[data-team]").forEach((sel) => (sel.onchange = () => { if (sel.value === "") return; readCond(); D[sel.dataset.team] = JSON.parse(JSON.stringify(teamSets()[+sel.value])); save(); pageDmg(); }));
  $$("[data-b]").forEach((b) => (b.onclick = () => { const c = b.dataset.c, k = b.dataset.b; D[c].boosts[k] = clamp((D[c].boosts[k] || 0) + +b.dataset.d, -6, 6); $(`#${c}-b-${k}`).textContent = D[c].boosts[k]; save(); }));
  $("#d-swap").onclick = () => { readCond(); [D.att, D.def] = [D.def, D.att]; [D.ac, D.dc] = [D.dc, D.ac]; [F.atk_side, F.def_side] = [F.def_side, F.atk_side]; save(); pageDmg(); };
  $("#d-go").onclick = async () => {
    readCond(); if (!D.att || !D.def) { toast("両方のポケモンを設定してください", true); return; }
    const r = await run("計算中", "damage", D.att, D.def, D.ac, D.dc, F); if (!r || !$("#d-out")) return;
    const tbl = (rows, X, Y) => rows.length ? rows.map((m) => m.immune ? `<div style="margin:8px 0"><b>${esc(m.move)}</b> ${typeChip(m.type)} <span class="muted">${esc(m.immune)}</span></div>` :
      `<div style="margin:10px 0"><div class="row" style="gap:4px"><b style="flex:2 1 130px">${esc(m.move)} ${typeChip(m.type)}</b><span class="num" style="flex:0 0 auto;font-weight:700">${m.min_pct}〜${m.max_pct}%</span></div>${hpBar(100 * Y.hp / Y.max_hp, m.min_pct, m.max_pct)}
      <div class="muted">${m.min}〜${m.max}（${esc(m.ko)}）・急所 ${m.crit_min_pct}〜${m.crit_max_pct}%・命中 ${pct(m.acc)}・1回で倒す確率 ${pct(m.ko1, 1)}${m.eff !== 1 ? `・相性×${m.eff}` : ""}${m.notes.length ? "・" + esc(m.notes.join("、")) : ""}</div>
      <details><summary class="muted" style="min-height:28px;font-weight:500">乱数16段階</summary><div class="muted" style="font-variant-numeric:tabular-nums">${m.rolls.join(", ")}</div></details></div>`).join("") : '<p class="muted">攻撃技がありません</p>';
    const head = (X) => `<b>${esc(X.name)}</b> <span class="muted">${STAT_KEYS.map((k) => STAT_JA[k] + X.stats[k]).join("-")}・素早さ ${X.speed}・${esc(X.ability)}</span>`;
    const faster = r.att.speed === r.def.speed ? "同速" : (r.att.speed > r.def.speed) !== r.trick_room ? `${esc(r.att.name)}が先` : `${esc(r.def.name)}が先`;
    $("#d-out").innerHTML = `<div class="grid2" style="margin-top:12px"><div class="card"><h3 style="margin-top:0">${esc(r.att.name)} → ${esc(r.def.name)}</h3>${head(r.att)}${tbl(r.forward, r.att, r.def)}</div><div class="card"><h3 style="margin-top:0">${esc(r.def.name)} → ${esc(r.att.name)}</h3>${head(r.def)}${tbl(r.back, r.def, r.att)}</div></div><p class="muted">行動順: ${faster}${r.trick_room ? "（トリックルーム）" : ""}。相手の型は入力どおりの仮定です。</p>`;
  };
}

// ------------------------------------------------------------------ その他: 図鑑 / 環境 / 履歴 / データ
const MORE = [["dex", "図鑑"], ["meta", "環境"], ["hist", "履歴"], ["data", "データ"]];
function pageMore() {
  view().innerHTML = `<div class="row" role="tablist" style="margin-bottom:12px">${MORE.map(([k, l]) => `<button role="tab" aria-selected="${S.more === k}" class="${S.more === k ? "pri" : ""}" data-more="${k}">${l}</button>`).join("")}</div><div id="more"></div>`;
  $$("[data-more]").forEach((b) => (b.onclick = () => { S.more = b.dataset.more; save(); pageMore(); }));
  ({ dex: pageDex, meta: pageMeta, hist: pageHist, data: pageData })[S.more]();
}
function pageDex() {
  const el = $("#more");
  el.innerHTML = `<h2>図鑑</h2><div class="row"><div><label for="dx">ポケモン</label><input id="dx" data-sg="species" autocomplete="off" placeholder="名前で検索"></div></div>
  <details class="card" style="margin-top:12px"><summary>技・持ち物・特性を検索</summary><div class="row"><div><label for="dq">キーワード</label><input id="dq"></div><div><label for="dk">種類</label><select id="dk"><option value="moves">技</option><option value="items">持ち物</option><option value="abilities">特性</option></select></div><button id="dgo" style="flex:0 0 auto;align-self:flex-end">検索</button></div><div id="dres"></div></details><div id="dx-out"></div>`;
  $("#dx").onchange = async () => {
    const id = spId($("#dx").value); if (!id) return;
    const d = await run("読み込み中", "species_detail", id); if (!d || !$("#dx-out")) return;
    const rows = (a) => a.length ? a.map((x) => `<div class="row" style="gap:6px;margin:2px 0"><span style="flex:2 1 120px">${esc(x.name)}</span><span style="flex:1 1 60px">${meter(x.pct / 100, "var(--acc)")}</span><span class="num" style="flex:0 0 52px;text-align:right">${x.pct != null ? x.pct.toFixed(1) + "%" : "-"}</span></div>`).join("") : '<p class="muted">データなし</p>';
    $("#dx-out").innerHTML = `<div class="card" style="margin-top:12px"><h2>${esc(d.name)}</h2><div>${chips(d.types)} ${d.rank ? `<span class="pill">使用率 ${d.rank}位</span>` : ""}</div>
      <p>種族値 ${STAT_KEYS.map((k) => STAT_JA[k] + d.base[k]).join(" ")}（合計 ${d.bst}）<br>特性: ${esc(d.abilities.join("・"))}</p>
      ${d.megas.map((m) => `<p><b>${esc(m.name)}</b> ${chips(m.types)} ${STAT_KEYS.map((k) => STAT_JA[k] + m.base[k]).join(" ")}・${esc(m.ability)}</p>`).join("")}
      <h3>弱点・耐性</h3><div>${Object.entries(d.defense).map(([t, v]) => `<span class="pill" style="${v > 1 ? "color:var(--bad);font-weight:700" : ""}">${esc(t)}×${v}</span>`).join("")}</div>
      <h3>素早さ</h3><div class="muted">${esc(JSON.stringify(d.speed_tiers).replace(/[{}"]/g, "").replace(/,/g, " / "))}</div></div>
      <div class="grid2"><div class="card"><h3 style="margin-top:0">技の採用率</h3>${rows(d.moves)}</div><div class="card"><h3 style="margin-top:0">持ち物</h3>${rows(d.items)}</div><div class="card"><h3 style="margin-top:0">特性</h3>${rows(d.abilities_usage)}<h3>性格</h3>${rows(d.natures)}</div><div class="card"><h3 style="margin-top:0">よく一緒にいるポケモン</h3>${rows(d.teammates)}</div></div>
      <div class="card"><h3 style="margin-top:0">推定される型（上位3）</h3>${d.sets.map((s) => `<div style="margin:6px 0"><b>${pct(s.p)}</b> ${esc(itemName(s.item) || "持ち物不明")}・${esc(abilName(s.ability))}・${esc(natName(s.nature))} <span class="muted">${esc(spLine(s.sp))}</span><br>${esc(s.moves.map(moveName).join("・"))}</div>`).join("") || '<p class="muted">データなし</p>'}<p class="muted">${esc(d.set_note)}</p></div>`;
  };
  $("#dgo").onclick = async () => {
    const k = $("#dk").value, q = $("#dq").value.trim();
    const r = await run("検索中", "search_" + k, q); if (!r || !$("#dres")) return;
    const cols = r.length ? Object.keys(r[0]).slice(0, 7) : [];
    $("#dres").innerHTML = r.length ? `<div class="scroll"><table class="stack"><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${r.slice(0, 80).map((x) => `<tr>${cols.map((c) => `<td>${esc(x[c] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>${r.length > 80 ? `<p class="muted">${r.length}件中80件を表示</p>` : ""}` : '<p class="muted">該当なし</p>';
  };
}
async function pageMeta() {
  const el = $("#more"); const sn = G.snapshot;
  el.innerHTML = `<h2>環境</h2><p class="sub">${sn ? `${esc(sn.source)}・${esc(sn.season || "")}・取得 ${esc(sn.collected_at)}・信頼度 ${esc(sn.reliability)}` : "使用率データなし"}</p><div id="m-out" class="muted">読み込み中…</div>`;
  const r = await run("環境データを集計中", "meta_overview"); if (!r || !$("#m-out")) return;
  const bars = (o) => Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, 10).map(([k, v]) => `<div class="row" style="gap:6px;margin:2px 0"><span style="flex:0 0 5.5em">${esc(k)}</span><span style="flex:1 1 80px">${meter(v / Math.max(...Object.values(o)), "var(--acc)")}</span><span class="num" style="flex:0 0 48px;text-align:right">${(v * 100).toFixed(1)}</span></div>`).join("");
  const ch = r.changes;
  $("#m-out").outerHTML = `<div class="grid2"><div class="card"><h3 style="margin-top:0">使用率ランキング</h3><div class="scroll" style="max-height:520px;overflow:auto"><table><thead><tr><th class="num">順位</th><th>ポケモン</th><th class="num">変動</th></tr></thead><tbody>${r.ranking.map((x) => `<tr><td class="num">${x.rank}</td><td>${esc(x.name)} ${chips(x.types)}</td><td class="num">${x.change == null ? "-" : x.change > 0 ? "▲" + x.change : x.change < 0 ? "▼" + -x.change : "→"}</td></tr>`).join("")}</tbody></table></div></div>
    <div><div class="card"><h3 style="margin-top:0">よく使われる攻撃タイプ</h3>${bars(r.attacking)}<p class="muted">物理技の割合 ${pct(r.physical_ratio)}・変化技 ${pct(r.status_share)}（${esc(r.weighting)}）</p></div>
    <div class="card"><h3 style="margin-top:0">対策を考える</h3><div class="row"><div><label for="ct">対策したいポケモン</label><input id="ct" data-sg="species" autocomplete="off"></div></div><div id="ct-out"></div></div></div></div>
    ${ch ? `<div class="grid2"><div class="card"><h3 style="margin-top:0">上昇（${esc(ch.vs.season || ch.vs.collected_at)} 比）</h3>${ch.rising.map((x) => `<div>${esc(x.name)} <span class="muted">${esc(x.prev_rank ?? "")}→${esc(x.rank ?? "")}位</span></div>`).join("") || "-"}${ch.new.length ? `<h3>新しく上位に</h3>${ch.new.map((x) => esc(x.name)).join("、")}` : ""}</div><div class="card"><h3 style="margin-top:0">下降</h3>${ch.falling.map((x) => `<div>${esc(x.name)} <span class="muted">${esc(x.prev_rank ?? "")}→${esc(x.rank ?? "")}位</span></div>`).join("") || "-"}</div></div>` : ""}
    ${r.shifts.length ? `<details class="card"><summary>型の変化（採用率の増減）</summary><div class="scroll"><table class="stack"><thead><tr><th>ポケモン</th><th>項目</th><th class="num">前</th><th class="num">今</th><th class="num">増減</th></tr></thead><tbody>${r.shifts.map((s) => `<tr><td>${esc(s.name)}</td><td>${esc(s.key)}</td><td class="num">${esc(s.old ?? "-")}</td><td class="num">${esc(s.new ?? "-")}</td><td class="num">${s.delta > 0 ? "+" : ""}${s.delta}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
    <details class="card"><summary>素早さの目安</summary><div class="scroll"><table class="stack"><thead><tr><th>ポケモン</th><th class="num">種族値</th><th class="num">よくある実数値</th><th class="num">範囲</th><th class="num">スカーフ率</th></tr></thead><tbody>${r.speed.map((s) => `<tr><td>${esc(s.name)}</td><td class="num">${s.base}</td><td class="num">${s.typical ?? "-"}</td><td class="num">${s.lo}〜${s.hi}</td><td class="num">${s.scarf != null ? s.scarf.toFixed(1) + "%" : "-"}</td></tr>`).join("")}</tbody></table></div></details>
    <details class="card"><summary>よく組まれる組み合わせ</summary>${r.pairs.map((p) => `<div>${esc(p.a)} ＋ ${esc(p.b)}</div>`).join("")}</details>`;
  $("#ct").onchange = async () => {
    const id = spId($("#ct").value); if (!id) return;
    const c = await run("対策候補を検索中", "counters", id); if (!c || !$("#ct-out")) return;
    $("#ct-out").innerHTML = c.length ? `<table style="margin-top:8px"><thead><tr><th>候補</th><th class="num">順位</th><th class="num">スコア</th></tr></thead><tbody>${c.map((x) => `<tr><td>${esc(x.name)}</td><td class="num">${x.rank ?? "-"}</td><td class="num">${typeof x.score === "number" ? x.score.toFixed(2) : esc(x.score)}</td></tr>`).join("")}</tbody></table><p class="muted">使用率上位のうち、タイプ相性と1対1の結果から選んだ候補です。</p>` : '<p class="muted">候補なし</p>';
  };
}
async function pageHist() {
  const el = $("#more");
  el.innerHTML = `<h2>履歴・振り返り</h2><p class="sub">保存先: ${esc(Store.where())}</p><div id="h-rev"></div><div id="h-list" class="muted">読み込み中…</div>`;
  if (S.openReview) { $("#h-rev").innerHTML = reviewHtml(S.openReview); S.openReview = null; }
  const list = await Store.list("battle_"); const hl = $("#h-list"); if (!hl) return;
  const n = list.length, w = list.filter((b) => b.result === "win").length, l = list.filter((b) => b.result === "loss").length;
  const mist = list.reduce((a, b) => a + ((b.review && b.review.turns) || []).filter((t) => t.verdict && t.verdict.includes("疑問")).length, 0);
  hl.outerHTML = n ? `<div class="card"><div class="row"><div><div class="muted">対戦数</div><span class="big">${n}</span></div><div><div class="muted">勝ち / 負け</div><span class="big">${w}<span style="font-size:.5em"> / ${l}</span></span></div><div><div class="muted">疑問手の数</div><span class="big">${mist}</span></div></div></div>
    ${list.map((b) => `<div class="slot" data-b="${esc(b.id)}" role="button" tabindex="0"><span class="n" style="color:${b.result === "win" ? "var(--ok)" : b.result === "loss" ? "var(--bad)" : "var(--mute)"}">${b.result === "win" ? "勝" : b.result === "loss" ? "負" : "?"}</span><div style="flex:1"><b>${esc((b.names && b.names.me || []).join("・"))}</b><small>相手: ${esc((b.names && b.names.opp || []).join("・") || "-")}</small><small>${esc((b.saved_at || "").slice(0, 16).replace("T", " "))}・${(b.turns || []).length}ターン${b.memo ? "・" + esc(b.memo) : ""}</small></div><button class="ghost" data-bdel="${esc(b.id)}" aria-label="削除">×</button></div>`).join("")}` : '<div class="card muted">まだ記録がありません。「対戦」で対戦を記録して終了すると、ここに振り返りが表示されます。</div>';
  $$("[data-b]").forEach((d) => (d.onclick = async (e) => {
    if (e.target.dataset.bdel) { if (await ask("この記録を削除しますか？", "削除")) { await Store.del(e.target.dataset.bdel); pageHist(); } return; }
    const b = list.find((x) => x.id === d.dataset.b);
    if (!b.review) { const rv = await run("振り返りを作成中", "review", b); if (rv) b.review = rv; }
    if (!$("#h-rev")) return;
    $("#h-rev").innerHTML = reviewHtml(b); window.scrollTo({ top: 0, behavior: "smooth" });
  }));
}
function reviewHtml(b) {
  const r = b.review; if (!r) return '<div class="warn">振り返りを作成できませんでした。</div>';
  return `<div class="rec"><div class="muted">${b.result === "win" ? "勝ち" : b.result === "loss" ? "負け" : "結果不明"}・${esc((b.names && b.names.me || []).join("・"))} vs ${esc((b.names && b.names.opp || []).join("・"))}</div>
    <div class="head">判断の評価</div>${(Array.isArray(r.summary) ? r.summary : [r.summary]).map((x) => `<p style="margin:6px 0">${esc(x)}</p>`).join("")}${r.quality != null ? `<div class="muted">推奨からの平均損失 ${pct(r.quality, 1)}（0%に近いほど良い判断。勝敗とは別）</div>` : ""}
    <dl>${r.selection && r.selection.length ? `<dt>選出</dt><dd>${(Array.isArray(r.selection) ? r.selection : [r.selection]).map(esc).join("<br>")}</dd>` : ""}
    ${(r.turning_points || []).length ? `<dt>分岐点</dt><dd>${r.turning_points.map((x) => `T${esc(x.turn)}: 推定勝率 ${pct(x.from)} → ${pct(x.to)}（${esc(x.cause)}）`).join("<br>")}</dd>` : ""}
    ${(r.learning || []).length ? `<dt>次に活かすこと</dt><dd>${r.learning.map(esc).join("<br>")}</dd>` : ""}
    ${(r.luck_against || []).length || (r.luck_for || []).length ? `<dt>運の要素（判断ミスには数えない）</dt><dd>${(r.luck_against || []).map((x) => `T${esc(x[0])} ${esc(x[1])}（不利）`).concat((r.luck_for || []).map((x) => `T${esc(x[0])} ${esc(x[1])}（有利）`)).join("<br>")}</dd>` : ""}</dl></div>
  <div class="card"><h3 style="margin-top:0">ターンごと</h3><div class="scroll"><table class="stack"><thead><tr><th>T</th><th>選んだ行動</th><th>最善</th><th class="num">損失</th><th>評価</th></tr></thead><tbody>${r.turns.map((t) => `<tr><td>${t.turn}</td><td>${esc(t.chosen || "-")}</td><td>${esc(t.best || "-")}</td><td class="num">${t.loss == null ? "-" : pct(t.loss, 1)}</td><td>${esc(t.verdict)}${(t.luck || []).length ? `<br><span class="muted">${esc(t.luck.join("、"))}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
  <details><summary>この評価の限界</summary>${(r.limits || []).map((x) => `<div class="muted">・${esc(x)}</div>`).join("")}</details></div>`;
}
function pageData() {
  const R = G.regulation;
  $("#more").innerHTML = `<h2>データ</h2><div class="card"><h3 style="margin-top:0">レギュレーション</h3><dl class="kv"><dt>現在</dt><dd>${esc(R.name)}（${esc(R.id)}）</dd><dt>期間</dt><dd>${esc(R.starts || "?")} 〜 ${esc(R.ends || "?")}</dd><dt>使用可能</dt><dd>${R.n_species}種</dd><dt>ルール</dt><dd>${esc((R.clauses || []).join("・"))}</dd></dl>${R.notes ? `<p class="muted">${esc(R.notes)}</p>` : ""}<p class="muted">画面上部で切り替えられます。</p></div>
  <div class="card"><h3 style="margin-top:0">データの出典と鮮度</h3><div class="scroll"><table class="stack"><thead><tr><th>出典</th><th>種類</th><th>信頼度</th><th>取得日</th><th>状態</th></tr></thead><tbody>${G.sources.map((s) => `<tr><td>${esc(s.key)}</td><td>${esc(s.kind)}</td><td>${esc(s.reliability)}</td><td>${esc((s.fetched_at || "").slice(0, 10))}</td><td>${s.stale ? '<span style="color:var(--bad)">古い</span>' : "新しい"}（${esc(s.age_days)}日前）</td></tr>`).join("")}</tbody></table></div>
    <p class="muted">能力値・ダメージ計算はコミュニティの実装（Showdown / @smogon/calc の Champions 対応版）と713件で一致を確認したものです。ゲーム内の実測との照合は行っていません。勝率は単純化したモデルによる推定で、比較の目安です。</p>
    <p class="muted">Battle data provided by Pokémon Champions Battle Data. 使用率は順位ベースの推定を含みます。</p></div>
  <div class="card"><h3 style="margin-top:0">この端末</h3><dl class="kv"><dt>計算</dt><dd>${BE.mode === "worker" ? "ブラウザ内（バックグラウンド）" : BE.mode === "main" ? "ブラウザ内" : "テストサーバ"}</dd><dt>記録の保存先</dt><dd>${esc(Store.where())}</dd></dl>
    <h3>ホーム画面に追加</h3>
    <p>Claude アプリの中ではホーム画面に追加できないので、まずブラウザで開きます。</p>
    <div class="row"><a class="btn pri" href="${APP_URL}" target="_blank" rel="noopener">ブラウザで開く</a><button type="button" id="copy-url">リンクをコピー</button></div>
    <p class="muted" style="overflow-wrap:anywhere">${APP_URL}</p>
    <ol class="muted" style="padding-left:1.3em;margin:6px 0">
      <li>「ブラウザで開く」を押す（Claude アプリ内の画面で開いた場合は、右下や共有メニューの「Safari で開く」）。開かないときは「リンクをコピー」して Safari に貼り付け。</li>
      <li>Safari で claude.ai に<b>同じアカウントでログイン</b>しておく（このアプリは非公開なので、ログインしていないと開けません）。</li>
      <li>共有ボタン →「ホーム画面に追加」。Android は Chrome のメニュー →「ホーム画面に追加」。パソコンは Claude のデスクトップアプリからインストールもできます。</li>
    </ol>
    <button class="ghost" id="reset" style="margin-top:8px">入力中のデータを初期化</button></div>`;
  $("#copy-url").onclick = async () => {
    try { await navigator.clipboard.writeText(APP_URL); toast("リンクをコピーしました。Safari のアドレス欄に貼り付けてください"); }
    catch (e) { toast("コピーできませんでした。上のリンクを長押ししてコピーしてください", true); }
  };
  $("#reset").onclick = async () => { if (await ask("パーティ・選出・対戦中の入力を初期化します（保存した記録は残ります）", "初期化")) { S = blankState(); S.tab = "more"; S.more = "data"; save(); render(); } };
}

// ------------------------------------------------------------------ start
async function regSelect() {
  const sel = $("#regsel");
  sel.innerHTML = G.regulation.all.map((r) => `<option value="${esc(r)}"${r === G.regulation.id ? " selected" : ""}>${esc(r)}</option>`).join("");
  sel.onchange = async () => {
    const r = await run("レギュレーションを切り替え中", "set_regulation", sel.value); if (!r) return;
    const legal = new Set(r.legal), il = new Set(r.items_legal);
    for (const s of G.species) s.legal = legal.has(s.id) && !s.mega;
    for (const i of G.items) i.legal = il.has(i.id);
    G.regulation.id = sel.value; G.regulation.name = r.name; toast(`${r.name} に切り替えました`); render();
  };
}
window.addEventListener("error", (e) => toast("エラー: " + e.message, true));
window.addEventListener("unhandledrejection", (e) => toast("エラー: " + ((e.reason && e.reason.message) || e.reason), true));
(async function main() {
  Store.init();
  const t0 = BOOT.t0;
  blog("起動 " + navigator.userAgent.replace(/^Mozilla\/5\.0 /, "").slice(0, 120));
  const tick = setInterval(() => {
    const sec = Math.round((Date.now() - t0) / 1000), el = $("#bootsub"); if (!el) return;
    el.textContent = `${sec}秒経過${BOOT.note ? "・" + BOOT.note : ""}${sec > 25 ? "。初回は回線により1〜3分かかります" : ""}`;
  }, 1000);
  try { G = await bootBackend(); }
  catch (e) {
    clearInterval(tick);
    blog("失敗: " + (e.message || e));
    bootProgress(1, "起動できませんでした: " + (e.message || e) + "（下の記録の画面写真を送ってください）");
    const b = document.createElement("button"); b.className = "pri"; b.textContent = "もう一度試す"; b.style.marginTop = "16px";
    b.onclick = () => location.reload(); $("#boot").appendChild(b);
    return;
  }
  clearInterval(tick);
  bootProgress(1, "準備完了");
  indexMeta(); regSelect(); renderTabs(); render();
  $("#boot").remove();
})();
