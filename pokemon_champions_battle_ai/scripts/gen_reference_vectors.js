#!/usr/bin/env node
/**
 * Evaluate damage cases with @smogon/calc (Champions = generation 0) to produce
 * reference vectors for tests/test_damage_reference.py.
 *
 *   npm install @smogon/calc@0.12.0
 *   node scripts/gen_reference_vectors.js tests/fixtures/reference_cases.json \
 *        > tests/fixtures/reference_vectors.json
 */
const fs = require('fs');
const {calculate, Generations, Pokemon, Move, Field} = require('@smogon/calc');

const gen = Generations.get(0);
const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const pkgVersion = require('@smogon/calc/package.json').version;

function mon(p) {
  return new Pokemon(gen, p.species, {
    nature: p.nature ? p.nature[0].toUpperCase() + p.nature.slice(1) : undefined,
    evs: p.sp, item: p.item || undefined, ability: p.ability || undefined,
    boosts: p.boosts || {}, status: p.status || '', curHP: p.cur_hp,
  });
}

const toID = (x) => String(x || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
function unsupported(c) {
  // Skip anything the reference package's Champions data does not know (it would be silently ignored)
  const miss = [];
  for (const p of [c.attacker, c.defender]) {
    if (!gen.species.get(toID(p.species))) miss.push('species:' + p.species);
    if (p.item && !gen.items.get(toID(p.item))) miss.push('item:' + p.item);
    if (p.ability && !gen.abilities.get(toID(p.ability))) miss.push('ability:' + p.ability);
  }
  if (!gen.moves.get(toID(c.move))) miss.push('move:' + c.move);
  return miss;
}

const out = [];
for (const c of cases) {
  const miss = unsupported(c);
  if (miss.length) { out.push({...c, error: 'unsupported by reference: ' + miss.join(',')}); continue; }
  try {
    const a = mon(c.attacker);
    const d = mon(c.defender);
    const s = c.field.defender_side || {};
    const field = new Field({
      gameType: 'Singles', weather: c.field.weather || undefined, terrain: c.field.terrain || undefined,
      defenderSide: {isReflect: !!s.reflect, isLightScreen: !!s.light_screen, isAuroraVeil: !!s.aurora_veil,
        isSR: !!s.stealth_rock},
    });
    const move = new Move(gen, c.move, {isCrit: !!c.crit});
    const r = calculate(gen, a, d, move, field);
    out.push({...c, expected: {damage: r.damage, attacker_stats: a.rawStats, defender_stats: d.rawStats}});
  } catch (e) {
    out.push({...c, error: String(e)});
  }
}
process.stdout.write(JSON.stringify({generator: `@smogon/calc ${pkgVersion} (gen 0 = Champions)`, cases: out}));
