/* Serves Pyodide's two archive downloads from this artifact's own files.
   The artifact frame blocks fetch() to other hosts, and its host does not serve .zip files, so the
   build ships the Python standard library and the sqlite3 package as JSON ({path: text}) plus
   _sqlite3 as a .wasm file, and this rebuilds the (uncompressed) zip Pyodide asks for. */
(function (g) {
  "use strict";
  const CRC = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; CRC[n] = c >>> 0; }
  const crc32 = (b) => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  function zip(entries) { // entries: [[name, Uint8Array]] -> stored (no compression) zip
    const enc = new TextEncoder(), parts = [], central = [];
    let off = 0;
    for (const [name, data] of entries) {
      const nm = enc.encode(name), crc = crc32(data);
      const h = new DataView(new ArrayBuffer(30));
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
      h.setUint16(10, 0, true); h.setUint16(12, 0x21, true); h.setUint32(14, crc, true);
      h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, nm.length, true); h.setUint16(28, 0, true);
      parts.push(new Uint8Array(h.buffer), nm, data);
      const c = new DataView(new ArrayBuffer(46));
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true);
      c.setUint16(10, 0, true); c.setUint16(12, 0, true); c.setUint16(14, 0x21, true); c.setUint32(16, crc, true);
      c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, nm.length, true);
      c.setUint32(42, off, true);
      central.push(new Uint8Array(c.buffer), nm);
      off += 30 + nm.length + data.length;
    }
    const csize = central.reduce((a, b) => a + b.length, 0);
    const e = new DataView(new ArrayBuffer(22));
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, entries.length, true); e.setUint16(10, entries.length, true);
    e.setUint32(12, csize, true); e.setUint32(16, off, true);
    return new Blob([...parts, ...central, new Uint8Array(e.buffer)]);
  }
  async function own(url) { const r = await realFetch(url); if (!r.ok) throw new Error(url.split("/").pop() + " の取得に失敗しました (" + r.status + ")"); return r; }
  async function fromJson(base, jsonName, binaries) {
    const files = await (await own(base + jsonName)).json(), enc = new TextEncoder();
    const entries = Object.entries(files).map(([p, t]) => [p, enc.encode(t)]);
    for (const [p, file] of binaries || []) entries.push([p, new Uint8Array(await (await own(base + file)).arrayBuffer())]);
    return zip(entries);
  }
  const realFetch = g.fetch.bind(g);
  g.PCBI_PY = {
    install(base, log) { // base: absolute URL of the folder holding the Pyodide files
      g.fetch = async (input, init) => {
        const url = typeof input === "string" ? input : (input && input.url) || String(input);
        let blob = null;
        if (url.startsWith(base) && url.endsWith("/python_stdlib.zip")) blob = await fromJson(base, "python_stdlib.json");
        else if (url.startsWith(base) && /\/sqlite3-[^/]*\.whl$/.test(url)) blob = await fromJson(base, "sqlite3.json", [["_sqlite3.so", "_sqlite3.wasm"]]);
        if (!blob) return realFetch(input, init);
        if (log) log("再構成: " + url.split("/").pop() + " " + blob.size + " bytes");
        return new Response(blob, { status: 200, headers: { "Content-Type": "application/zip" } });
      };
    },
  };
})(self);
