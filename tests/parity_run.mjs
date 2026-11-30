// Runs the extension's scorer on tests/parity_cases.json and prints JSON.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const root = new URL('..', import.meta.url);
const ctx = vm.createContext({});
for (const f of ['extension/lexicons.js', 'extension/scorer.js'])
  vm.runInContext(readFileSync(new URL(f, root), 'utf8'), ctx, { filename: f });
const cases = JSON.parse(readFileSync(new URL('tests/parity_cases.json', root), 'utf8'));
const out = cases.map(c => ctx.VCScore.scorePost(c.text, !!c.is_reply, c.self_identity || []));
process.stdout.write(JSON.stringify(out));
