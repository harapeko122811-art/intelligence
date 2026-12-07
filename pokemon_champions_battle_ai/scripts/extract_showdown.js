#!/usr/bin/env node
/**
 * Extract Pokémon Champions data from a Pokémon Showdown checkout WITHOUT executing it.
 *
 * Usage: node extract_showdown.js <path-to-pokemon-showdown> <out-dir>
 * Requires the `typescript` npm package (resolve via NODE_PATH).
 *
 * The data files are parsed with the TypeScript compiler's *parser* (ts.createSourceFile)
 * and only literal values (objects, arrays, strings, numbers, booleans, null, undefined)
 * are converted to JSON. Function-valued properties (event handlers) are never evaluated;
 * their names are recorded in `_handlers` so the Python side knows custom logic exists.
 *
 * Mod inheritance reproduces Showdown sim/dex.ts loadData:
 *   - entry missing in mod      -> inherited from parent
 *   - entry === null            -> removed
 *   - entry.inherit === true    -> shallow merge {...parent, ...child}
 *   - otherwise                 -> child replaces parent
 */
const fs = require('fs');
const path = require('path');
const ts = require('typescript');

const [, , psRoot, outDir] = process.argv;
if (!psRoot || !outDir) { console.error('usage: extract_showdown.js <ps> <out>'); process.exit(1); }

const UNDEF = Symbol('undefined');

function literal(node) {
  switch (node.kind) {
    case ts.SyntaxKind.StringLiteral:
    case ts.SyntaxKind.NoSubstitutionTemplateLiteral:
      return node.text;
    case ts.SyntaxKind.NumericLiteral:
      return Number(node.text);
    case ts.SyntaxKind.TrueKeyword: return true;
    case ts.SyntaxKind.FalseKeyword: return false;
    case ts.SyntaxKind.NullKeyword: return null;
    case ts.SyntaxKind.Identifier:
      if (node.text === 'undefined') return UNDEF;
      return { _expr: node.text };
    case ts.SyntaxKind.PrefixUnaryExpression: {
      const v = literal(node.operand);
      if (typeof v === 'number' && node.operator === ts.SyntaxKind.MinusToken) return -v;
      return { _expr: node.getText() };
    }
    case ts.SyntaxKind.ParenthesizedExpression:
    case ts.SyntaxKind.AsExpression:
    case ts.SyntaxKind.SatisfiesExpression:
      return literal(node.expression);
    case ts.SyntaxKind.ArrayLiteralExpression:
      return node.elements.map(literal).map(v => (v === UNDEF ? null : v));
    case ts.SyntaxKind.ObjectLiteralExpression: {
      const out = {}; const handlers = [];
      for (const p of node.properties) {
        if (ts.isMethodDeclaration(p) || ts.isGetAccessor(p) || ts.isSetAccessor(p)) {
          handlers.push(propName(p.name)); continue;
        }
        if (ts.isPropertyAssignment(p)) {
          const k = propName(p.name);
          const init = p.initializer;
          if (ts.isFunctionExpression(init) || ts.isArrowFunction(init)) { handlers.push(k); continue; }
          out[k] = literal(init);
          continue;
        }
        if (ts.isShorthandPropertyAssignment(p)) { out[p.name.text] = { _expr: p.name.text }; continue; }
        if (ts.isSpreadAssignment(p)) { out._spread = p.expression.getText(); continue; }
      }
      if (handlers.length) out._handlers = handlers.sort();
      return out;
    }
    default:
      return { _expr: node.getText().slice(0, 200) };
  }
}

function propName(n) {
  if (ts.isIdentifier(n) || ts.isStringLiteral(n) || ts.isNumericLiteral(n)) return n.text;
  return n.getText();
}

/** Return {ExportName: value} for every `export const X = {...}` in the file. */
function parseFile(file) {
  if (!fs.existsSync(file)) return {};
  const sf = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.ES2020, true);
  const res = {};
  for (const st of sf.statements) {
    if (!ts.isVariableStatement(st)) continue;
    for (const d of st.declarationList.declarations) {
      if (d.initializer && ts.isObjectLiteralExpression(d.initializer)) res[d.name.getText()] = literal(d.initializer);
    }
  }
  return res;
}

const DATA = {
  Pokedex: 'pokedex.ts', Moves: 'moves.ts', Abilities: 'abilities.ts', Items: 'items.ts',
  TypeChart: 'typechart.ts', Natures: 'natures.ts', FormatsData: 'formats-data.ts',
  Learnsets: 'learnsets.ts', Conditions: 'conditions.ts',
};

function loadDir(dir) {
  const out = {};
  for (const [k, f] of Object.entries(DATA)) out[k] = parseFile(path.join(dir, f))[k];
  return out;
}

function inherit(parent, child) {
  const res = {};
  for (const k of Object.keys(DATA)) {
    const p = parent[k] || {};
    const c = child[k];
    if (!c) { res[k] = p; continue; }
    const merged = { ...c };
    for (const id of Object.keys(p)) {
      if (merged[id] === null) delete merged[id];
      else if (!(id in merged)) merged[id] = p[id];
      else if (merged[id] && merged[id].inherit) {
        const e = { ...merged[id] }; delete e.inherit;
        if (e.condition && e.condition.inherit) {
          const cc = { ...e.condition }; delete cc.inherit;
          e.condition = { ...(p[id].condition || {}), ...cc };
        }
        // handler lists are merged (child may add handlers to inherited ones)
        const hs = new Set([...(p[id]._handlers || []), ...(e._handlers || [])]);
        merged[id] = { ...p[id], ...e };
        if (hs.size) merged[id]._handlers = [...hs].sort();
        if (e._handlers) merged[id]._mod_handlers = e._handlers;
        merged[id]._mod_changed = Object.keys(e).filter(x => !x.startsWith('_'));
      }
    }
    res[k] = merged;
  }
  return res;
}

function clean(obj) {
  if (obj === UNDEF) return undefined;
  if (Array.isArray(obj)) return obj.map(clean);
  if (obj && typeof obj === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(obj)) {
      if (v === UNDEF) { out[k] = { _undefined: true }; continue; }
      out[k] = clean(v);
    }
    return out;
  }
  return obj;
}

function textFor(lang) {
  const dir = path.join(psRoot, 'data', 'text', lang === 'en' ? '' : lang);
  const r = {};
  for (const [k, f] of [['Pokedex', 'pokedex.ts'], ['Moves', 'moves.ts'], ['Abilities', 'abilities.ts'], ['Items', 'items.ts']]) {
    const m = parseFile(path.join(dir, f));
    r[k] = Object.values(m)[0] || {};
  }
  return r;
}

const base = loadDir(path.join(psRoot, 'data'));
const champ = inherit(base, loadDir(path.join(psRoot, 'data', 'mods', 'champions')));
// champions Scripts.init: moves with pp > 20 are capped at 20
for (const id of Object.keys(champ.Moves)) {
  const m = champ.Moves[id];
  if (typeof m.pp === 'number' && m.pp > 20) champ.Moves[id] = { ...m, pp: 20, _pp_capped_from: m.pp };
}
const regmb = inherit(champ, loadDir(path.join(psRoot, 'data', 'mods', 'championsregmb')));

fs.mkdirSync(outDir, { recursive: true });
const write = (name, data) => fs.writeFileSync(path.join(outDir, name), JSON.stringify(clean(data)));
for (const k of Object.keys(DATA)) write(`champions_${k}.json`, champ[k]);
for (const k of ['FormatsData', 'Learnsets', 'Moves', 'Items', 'Abilities']) write(`championsregmb_${k}.json`, regmb[k]);
write('text_en.json', textFor('en'));
write('text_ja.json', textFor('ja'));
write('text_ja_names.json', parseFile(path.join(psRoot, 'data', 'text', 'ja', 'names.ts')));
console.log('species', Object.keys(champ.Pokedex).length, 'moves', Object.keys(champ.Moves).length,
  'items', Object.keys(champ.Items).length, 'abilities', Object.keys(champ.Abilities).length);
