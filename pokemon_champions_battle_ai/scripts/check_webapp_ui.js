/* UI flow check for webapp/ against the local engine.
   python scripts/serve_webapp.py 8765 &   then   node scripts/check_webapp_ui.js [url]
   Drives every tab on an emulated iPhone and fails on any error toast or page error.
   Screenshots go to $OUT (default: the OS temp dir). Requires Playwright with Chromium. */
const { chromium, devices } = require("playwright");
const fs = require("fs");
const OUT = process.env.OUT || require("os").tmpdir();
const FX = { team: [], opp: ["ボーマンダ", "マスカーニャ", "カバルドン", "ラティアス", "カイリュー", "ミミッキュ"] };
const URL = process.argv[2] || "http://127.0.0.1:8765/";
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices["iPhone 13"] });
  await ctx.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.abort());
  await ctx.addInitScript(() => { window.PCBI_TEST_API = "/api"; new MutationObserver(() => { for (const n of document.querySelectorAll("[role=alert]")) if (!n.dataset.seen) { n.dataset.seen = 1; console.log("TOAST " + n.textContent); } }).observe(document, { childList: true, subtree: true }); });
  // stand-in for the image-reading capability: canned answers chosen by the prompt, so the confirm-and-apply flows run here
  await ctx.addInitScript(() => {
    const A = {
      team: { mons: [{ species: "ガブリアス", item: "こだわりスカーフ", ability: "さめはだ", nature: "ようき", moves: ["じしん", "げきりん", "ほのおのキバ", "がんせきふうじ"], sp: null },
        { species: "かいりゅー", item: null, ability: null, nature: null, moves: ["しんそく"], sp: null },
        // as read from a real summary screen; SP left unread so it has to come from the stats
        { species: "ウルガモス", item: null, ability: "ほのおのからだ", nature: "ずぶとい", nature_up: "ぼうぎょ", nature_down: "atk", marks_visible: true, moves: ["ギガドレイン", "ほのおのまい", "ちょうのまい", "あさのひざし"],
          stats: { hp: 192, atk: 72, def: 128, spa: 157, spd: 125, spe: "120" }, sp: null },
        // a regional form: once with its label and types (as on the real screen), once with nothing but the stat values
        { species: "キュウコン", form: "アローラのすがた", types: ["こおり", "フェアリー"], num: 38, ability: "ゆきふらし", nature: "ずぶとい", nature_up: "def", nature_down: "atk", marks_visible: true,
          moves: ["フリーズドライ", "アンコール", "ふぶき", "オーロラベール"], stats: { hp: 150, atk: 78, def: 104, spa: 133, spd: 120, spe: 161 }, sp: { hp: 2, atk: 0, def: 0, spa: 32, spd: 0, spe: 32 } },
        { species: "キュウコン", ability: null, nature: null, nature_up: "def", nature_down: "atk", marks_visible: true, moves: [], stats: { hp: 150, atk: 78, def: 104, spa: 133, spd: 120, spe: 161 }, sp: null },
        { species: "ナゾノモノ", item: null, moves: [] }] },
      // the real screen shows no names, only figures and type icons: one wrong-type guess, one slot settled by type alone
      preview: { opp: [{ types: ["ドラゴン", "ひこう"], candidates: ["ぼーまんだ", "カイリュー"], from: "look" }, { types: ["くさ", "あく"], candidates: ["マスカーニャ"], from: "look" },
        { types: ["じめん"], candidates: ["ドサイドン", "カバルドン"], from: "look" }, { types: ["ドラゴン", "エスパー"], candidates: ["ラティアス"], from: "look" },
        { types: ["ドラゴン", "ひこう"], candidates: ["カイリュー"], from: "look" }, { types: ["ゴースト", "フェアリー"], candidates: [], from: "look" }] },
      battle: { opp_species: null, opp_hp_pct: 55, opp_status: null, my_species: null, my_hp: null, my_status: null, weather: "すなあらし", terrain: null, opp_move: null, messages: ["すなあらしが ふきはじめた！"] },
    };
    const f = async (prompt) => ({ text: "```json\n" + JSON.stringify(prompt.includes("見せ合い（選出）画面") ? A.preview : prompt.includes("パーティ・ボックス") ? A.team : A.battle) + "\n```" });
    f.limits = async () => ({ images: true });
    window.claude = { use: async (n) => (n === "sample" ? f : null) };
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + e.stack));
  page.on("console", (m) => { if (m.text().startsWith("TOAST")) console.log("   " + m.text()); else if (m.type() === "error" && !m.text().includes("ERR_FAILED")) errors.push("console: " + m.text()); });
  page.on("dialog", (d) => d.accept());
  const step = async (name, fn) => { const t = Date.now(); try { await fn(); console.log("OK ", name, ((Date.now() - t) / 1000).toFixed(1) + "s"); } catch (e) { console.log("FAIL", name, e.message.split("\n")[0]); await page.screenshot({ path: `${OUT}/fail-${name}.png` }); throw e; } };
  const noErrToast = async () => { const t = await page.locator(".err[role=alert]").allTextContents(); if (t.length) throw new Error("error toast: " + t.join(" | ")); };
  const idle = async (to = 120000) => { await page.waitForFunction(() => !document.querySelector("#busy.on"), null, { timeout: to }); };

  await step("boot", async () => { await page.goto(URL); await page.waitForSelector("#boot", { state: "detached", timeout: 30000 }); await page.screenshot({ path: `${OUT}/01-team-empty.png` }); });
  const PNG = { name: "shot.png", mimeType: "image/png", buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") };
  const pasteImage = (sel) => page.evaluate(async (sel) => {
    const b = await (await fetch("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")).blob();
    const dt = new DataTransfer(); dt.items.add(new File([b], "p.png", { type: "image/png" }));
    document.querySelector(sel).dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, sel);
  await step("shot-team", async () => {
    await page.waitForSelector("#shot-team:not([hidden])");
    await page.setInputFiles("#shot-team input[type=file]", PNG);
    await page.waitForSelector("#tr-go"); await page.locator(".tr-ok[data-i='3']").scrollIntoViewIfNeeded(); await page.screenshot({ path: `${OUT}/01b-shot-team.png` }); await page.locator("#tr-go").scrollIntoViewIfNeeded(); await page.screenshot({ path: `${OUT}/01c-shot-team-end.png` });
    const n = await page.$$eval(".tr-ok", (c) => c.map((x) => (x.disabled ? "d" : x.checked ? "y" : "n")).join(""));
    if (n !== "yyyyyd") throw new Error("team checkboxes " + n);
    const cardOf = (i) => page.textContent(`.tr-ok[data-i='${i}'] >> xpath=ancestor::div[contains(@class,'card')]`);
    for (const [i, want] of [[3, ["キュウコン（アローラのすがた）", "姿: 表記から判定", "ゆきふらし", "実数値と一致"]], [4, ["キュウコン（アローラのすがた）", "姿: 実数値から判定", "実数値と一致", "H2 C32 S32"]]]) {
      const t = await cardOf(i); for (const w of want) if (!t.includes(w)) throw new Error(`card ${i} lacks ${w}: ${t}`);
    }
    const card = await page.textContent(".tr-ok[data-i='2'] >> xpath=ancestor::div[contains(@class,'card')]");
    for (const t of ["ずぶとい", "↑ぼうぎょ ↓こうげき から判定", "実数値と一致", "SPは実数値から逆算", "H32 B32 C2"]) if (!card.includes(t)) throw new Error("nature card lacks " + t + ": " + card);
    await page.click("#tr-go"); await page.waitForSelector('.slot[data-i="1"] >> text=カイリュー');
    if (!(await page.textContent('.slot[data-i="0"]')).includes("こだわりスカーフ")) throw new Error("item not applied");
    if (!(await page.textContent('.slot[data-i="2"]')).includes("H32 B32 C2")) throw new Error("SP not applied");
  });
  FX.team = await page.evaluate(async () => Promise.all(["golisopod", "garchomp", "heatran", "latios", "rillaboom"].map(async (x) =>
    (await (await fetch("/api", { method: "POST", body: JSON.stringify({ name: "likely_set", args: [x, {}] }) })).json()).result)));
  await step("import", async () => {
    await page.click("text=テキストで書き出し・読み込み");
    await page.fill("#t-json", JSON.stringify(FX.team)); await page.click("#b-jin");
    await page.waitForSelector(".slot >> text=ガブリアス");
  });
  await step("editor-add", async () => {
    await page.click('.slot[data-i="5"]');
    await page.fill("#se-sp", "アシレーヌ"); await page.dispatchEvent("#se-sp", "change");
    await page.waitForFunction(() => document.querySelector("#se-ab").options.length > 0);
    await page.click("#se-likely"); await idle();
    await page.waitForFunction(() => document.querySelector("#se-m0").value !== "");
    await page.waitForFunction(() => document.querySelector("#se-stats").textContent.includes("実数値"));
    await page.screenshot({ path: `${OUT}/02-editor.png` });
    await page.click("#se-extra"); // add to compare
    await page.click("#se-save");
    await page.waitForSelector('.slot[data-i="5"] >> text=アシレーヌ');
  });
  await step("suggest+slider", async () => {
    await page.click('.slot[data-i="5"]'); await page.waitForFunction(() => document.querySelector("#se-m0").value !== "");
    await page.fill("#se-sp", ""); await page.type("#se-sp", "がぶ"); // hiragana matches katakana names
    await page.waitForSelector('.sg [data-v="ガブリアス"]'); await page.screenshot({ path: `${OUT}/02b-suggest.png` });
    await page.click('.sg [data-v="ガブリアス"]'); await page.waitForFunction(() => document.querySelector("#se-info").textContent.includes("種族値"));
    await page.fill("#se-it", ""); await page.type("#se-it", "スカー"); await page.click('.sg [data-v="こだわりスカーフ"]');
    if ((await page.inputValue("#se-it")) !== "こだわりスカーフ") throw new Error("item not picked");
    await page.fill("#se-m0", ""); await page.type("#se-m0", "じし"); await page.click('.sg [data-v="じしん"]');
    for (const k of ["hp", "atk", "def", "spa", "spd", "spe"]) await page.fill("#se-s-" + k, "0");
    await page.fill("#se-r-atk", "32"); await page.dispatchEvent("#se-r-atk", "input"); await page.fill("#se-r-spe", "32"); await page.dispatchEvent("#se-r-spe", "input");
    await page.fill("#se-r-hp", "20"); await page.dispatchEvent("#se-r-hp", "input"); // only 2 left: capped
    const v = await page.evaluate(() => ["atk", "spe", "hp"].map((k) => document.querySelector("#se-s-" + k).value).join(","));
    if (v !== "32,32,2") throw new Error("slider values " + v);
    await page.screenshot({ path: `${OUT}/02c-sliders.png` });
    await page.click("#se-cancel");
  });
  await step("check+eval", async () => {
    await page.click("#b-check"); await idle(); await page.waitForSelector("#t-out .okbox, #t-out .err");
    await page.click("#b-eval"); await idle(); await page.waitForSelector("#t-out .big"); await noErrToast();
    await page.screenshot({ path: `${OUT}/03-eval.png`, fullPage: true });
  });
  await step("save-team", async () => { await page.fill("#t-name", "テスト構築"); await page.click("#b-tsave"); await page.waitForSelector("#t-list >> text=テスト構築"); });
  await step("compare", async () => {
    await page.click('.slot[data-i="5"]'); await page.waitForFunction(() => document.querySelector("#se-m0").value !== "");
    await page.waitForFunction(() => document.querySelector("#se-stats").textContent.includes("実数値"));
    await page.fill("#se-it", "こだわりメガネ"); await page.evaluate(() => sgHide()); await page.click("#se-extra"); await page.click("#se-cancel");
    await page.waitForSelector("#b-cmp:not([disabled])");
    await page.click("#b-cmp"); await idle(); await page.waitForSelector("#cmp-out table"); await noErrToast();
  });
  await step("selection", async () => {
    await page.click('#tabs a[data-tab="sel"]');
    await page.waitForSelector("#shot-sel:not([hidden])");
    await pasteImage("#shot-sel .shot-paste"); await page.waitForSelector("#pv-go");
    if ((await page.inputValue("#pv0")) !== "ボーマンダ") throw new Error("lenient name lookup");
    if ((await page.inputValue("#pv2")) !== "カバルドン") throw new Error("type filter: " + (await page.inputValue("#pv2")));
    if (!(await page.textContent("#sheetbox")).includes("タイプが合わないため外した候補: ドサイドン")) throw new Error("dropped candidate not shown");
    await page.click('.pv-c[data-i="0"][data-v="カイリュー"]'); if ((await page.inputValue("#pv0")) !== "カイリュー") throw new Error("candidate chip");
    await page.click('.pv-c[data-i="0"][data-v="ボーマンダ"]');
    await page.screenshot({ path: `${OUT}/04a-shot-preview.png` });
    await page.click("#pv-go");
    const got = await page.evaluate(() => [0, 1, 2, 3, 4, 5].map((i) => document.querySelector("#o" + i).value));
    if (got.join() !== FX.opp.join()) throw new Error("preview applied " + got.join());
    await page.click("#o-go"); await idle(); await page.waitForSelector(".rec"); await noErrToast();
    await page.screenshot({ path: `${OUT}/04-selection.png`, fullPage: true });
  });
  await step("battle-start", async () => {
    await page.click(".rec [data-start]"); await page.waitForSelector("#b-start");
    await page.click(`[data-lead] >> text="${FX.opp[0]}"`);
    if ((await page.getAttribute(`[data-lead] >> text="${FX.opp[0]}"`, "aria-checked")) !== "true") throw new Error("lead not selected");
    await page.screenshot({ path: `${OUT}/04b-lead.png` });
    await page.click("#b-start"); await idle(); await page.waitForSelector("#b-analyze"); await noErrToast();
  });
  await step("lead-is-used", async () => {
    if (!(await page.textContent("#view")).includes(FX.opp[0])) throw new Error("opponent lead not active");
  });
  await step("battle-analyze", async () => {
    await page.click("#b-analyze"); await idle(180000); await page.waitForSelector("#an-out .rec"); await noErrToast();
    await page.screenshot({ path: `${OUT}/05-battle.png`, fullPage: true });
  });
  await step("battle-edit", async () => {
    await page.click('[data-edit="opp"]'); await page.fill("#e-hp", "42"); await page.click('[data-bo="atk"][data-d="1"]');
    await page.fill("#e-m0", "じしん"); await page.click("#e-ok"); await page.waitForSelector("text=42%");
    await page.click('[data-edit="me"]'); await page.fill("#e-hpa", "100"); await page.dispatchEvent("#e-hpa", "input"); await page.selectOption("#e-st", "par"); await page.click("#e-ok");
    await page.click("#b-field"); await page.selectOption("#f-w", "Rain"); await page.check('[data-side="opp"][data-k="stealth_rock"]'); await page.click("#f-ok");
    await page.waitForSelector("text=あめ"); await noErrToast();
  });
  await step("battle-turn", async () => {
    await page.click("#b-analyze"); await idle(180000); await page.waitForSelector("#an-out .rec");
    const v = await page.$eval("#r-my", (s) => s.options[1].value); await page.selectOption("#r-my", v);
    await page.fill("#r-op", "じしん"); await page.click("text=運の要素（あれば）"); await page.check('.r-ev[value="crit_received"]');
    await page.click("#b-turn"); await idle(); await page.waitForSelector("h2 >> text=ターン 2"); await noErrToast();
    await page.click('[data-edit="opp"]'); await page.fill("#e-new", "カイリュー"); await page.click("#e-ok"); await page.waitForSelector("text=カイリュー"); await noErrToast();
  });
  await step("shot-battle", async () => {
    await page.setInputFiles("#shot-battle input[type=file]", PNG); await page.waitForSelector("#sh-ok");
    await page.screenshot({ path: `${OUT}/05b-shot-battle.png` });
    await page.click("#sh-ok"); await page.waitForSelector("text=55%"); await page.waitForSelector("text=すなあらし"); await noErrToast();
  });
  await step("battle-finish", async () => {
    await page.click("#b-end"); await page.selectOption("#x-res", "loss"); await page.click("#x-ok"); await idle();
    await page.waitForSelector("#h-rev .rec"); await noErrToast();
    await page.screenshot({ path: `${OUT}/06-review.png`, fullPage: true });
  });
  await step("damage", async () => {
    await page.click('#tabs a[data-tab="dmg"]');
    await page.selectOption('[data-team="att"]', "1"); await page.selectOption('[data-team="def"]', "5");
    await page.click("#d-go"); await idle(); await page.waitForSelector("#d-out .card"); await noErrToast();
    await page.screenshot({ path: `${OUT}/07-damage.png`, fullPage: true });
  });
  await step("dex", async () => {
    await page.click('#tabs a[data-tab="more"]'); await page.click('[data-more="dex"]');
    await page.fill("#dx", "ガブリアス"); await page.dispatchEvent("#dx", "change"); await idle(); await page.waitForSelector("#dx-out h2"); await noErrToast();
    await page.click("text=技・持ち物・特性を検索"); await page.fill("#dq", "じしん"); await page.click("#dgo"); await idle(); await page.waitForSelector("#dres table"); await noErrToast();
  });
  await step("meta", async () => {
    await page.click('[data-more="meta"]'); await idle(); await page.waitForSelector("text=使用率ランキング"); await noErrToast();
    await page.fill("#ct", "ガブリアス"); await page.dispatchEvent("#ct", "change"); await idle(); await page.waitForSelector("#ct-out table"); await noErrToast();
    await page.screenshot({ path: `${OUT}/08-meta.png` });
  });
  await step("hist+data", async () => {
    await page.click('[data-more="hist"]'); await page.waitForSelector("[data-b]"); await page.click("[data-b] >> nth=0"); await page.waitForSelector("#h-rev .rec");
    await page.click('[data-more="data"]'); await page.waitForSelector("text=データの出典と鮮度");
    await page.screenshot({ path: `${OUT}/09-data.png`, fullPage: true });
  });
  await step("persist-reload", async () => {
    await page.reload(); await page.waitForSelector("#boot", { state: "detached", timeout: 30000 });
    await page.click('#tabs a[data-tab="team"]'); await page.waitForSelector('.slot[data-i="5"] >> text=アシレーヌ');
  });
  await step("delete-dialog", async () => {
    await page.click('#tabs a[data-tab="more"]'); await page.click('[data-more="hist"]'); await page.waitForSelector("[data-bdel]");
    await page.click("[data-bdel]"); await page.click('[role=alertdialog] [data-a="1"]'); await page.waitForSelector("text=まだ記録がありません");
  });
  const ow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  console.log("horizontal overflow:", ow);
  console.log("errors:", errors.length ? errors : "none");
  if (errors.length || ow) process.exitCode = 1;
  await browser.close();
})().catch((e) => { console.error(e.message); process.exit(1); });
