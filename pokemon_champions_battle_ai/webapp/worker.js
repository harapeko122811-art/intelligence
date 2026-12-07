/* Calculation engine worker: runs the pcbi Python package with Pyodide so the page stays responsive. */
let api = null;
setInterval(() => self.postMessage({ beat: 1 }), 3000); // heartbeat: the page treats silence as a dead worker

async function fetchBytes(url, label) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(label + " の取得に失敗しました (" + r.status + ")");
  const total = Number(r.headers.get("Content-Length")) || 0;
  if (!r.body || !r.body.getReader) return new Uint8Array(await r.arrayBuffer());
  const reader = r.body.getReader();
  const chunks = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    got += value.length;
    self.postMessage({ progress: { label, got, total } });
  }
  const out = new Uint8Array(got);
  let o = 0;
  for (const c of chunks) { out.set(c, o); o += c.length; }
  return out;
}

async function boot(indexURL, base) {
  self.postMessage({ progress: { label: "Python 実行環境", got: 0, total: 0 } });
  importScripts(indexURL + "pyodide.js");
  const py = await loadPyodide({ indexURL });
  self.postMessage({ progress: { label: "SQLite", got: 0, total: 0 } });
  await py.loadPackage("sqlite3");
  const db = await fetchBytes(base + "pcbi_db.json", "ゲームデータ");
  const src = JSON.parse(new TextDecoder().decode(await fetchBytes(base + "pcbi_src.json", "計算エンジン")));
  const dir = "/home/pyodide/app";
  py.FS.mkdirTree(dir + "/pcbi");
  py.FS.writeFile(dir + "/pcbi_db.json", db);
  for (const [path, text] of Object.entries(src)) py.FS.writeFile(dir + "/" + path, text);
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide/app')");
  api = py.pyimport("pcbi.webapi");
  self.postMessage({ progress: { label: "構築", got: 0, total: 0 } });
  const meta = JSON.parse(api.call("init_json", JSON.stringify([dir + "/pcbi_db.json", dir + "/pcbi.sqlite"])));
  py.FS.unlink(dir + "/pcbi_db.json");
  return meta;
}

self.onmessage = async (e) => {
  const { id, type, name, args, indexURL, base } = e.data;
  try {
    if (type === "boot") {
      const meta = await boot(indexURL, base);
      self.postMessage({ id, result: meta });
      return;
    }
    if (!api) throw new Error("計算エンジンが準備できていません");
    const out = api.call(name, JSON.stringify(args || []));
    self.postMessage({ id, result: JSON.parse(out) });
  } catch (err) {
    self.postMessage({ id, error: String((err && err.message) || err).split("\n").slice(-3).join(" ") });
  }
};
