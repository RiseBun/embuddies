import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { localCrypto } from '../../runtime/robot/local-crypto.mjs';
import { createConfigStore } from '../../runtime/config-store.mjs';
import { requestDecision } from '../../runtime/robot/model.mjs';

const dir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(dir, '../..');
const read = async name => JSON.parse(await fs.readFile(path.join(dir, name), 'utf8'));
const cases = await read('cases.json');
const description = await read('description.json');
const data = path.join(process.env.HOME, '.local/share/agentic-robotics/data');
globalThis.embuddiesCrypto = await localCrypto(data);
const { active } = await createConfigStore(path.join(root, 'runtime'), data).read();
const canonical = items => JSON.stringify(items.map(row => JSON.stringify(Object.entries(row).sort())).sort());
const results = {model:active.model, fingerprint:crypto.createHash('sha256').update(JSON.stringify(active)).digest('hex'), cases:[]};
for (const test of cases) {
  const start = performance.now();
  const row = {id:test.id, expected:test.expected};
  try {
    const decision = await requestDecision(active, {
      mode:'interpretation', scenario:'tabletop', execution_policy:'system', user_goal:test.text,
      system_description:description, latest_observation:null, robot_system:null,
    }, [], AbortSignal.timeout(90000), () => {});
    row.decision = decision.decision;
    row.proposed_goal = decision.goal?.all ?? null;
    row.message = decision.message;
    row.passed = test.expected === null ? row.decision === 'ask_user'
      : row.decision === 'observe' && row.proposed_goal !== null && canonical(row.proposed_goal) === canonical(test.expected);
  } catch (error) {
    row.error = error.code ?? error.name;
    row.passed = false;
  }
  row.elapsed_ms = Math.round(performance.now() - start);
  results.cases.push(row);
  const output = path.join(dir, 'results.json');
  await fs.writeFile(output + '.tmp', JSON.stringify(results, null, 2) + '\n');
  await fs.rename(output + '.tmp', output);
  console.log(JSON.stringify(row));
}
