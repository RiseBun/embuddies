// Run the three policies through the same authenticated Runtime and registered skills.
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createConfigStore } from '../../runtime/config-store.mjs';
import { localCrypto } from '../../runtime/robot/local-crypto.mjs';
import { RobotCoordinator } from '../../runtime/robot/coordinator.mjs';
import { requestDecision } from '../../runtime/robot/model.mjs';
import { RuntimeClient } from '../../runtime/robot/runtime-client.mjs';

const dir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(dir, '../..');
const cases = [
  { id: 'transient', seed: 511, object: 'block_a', region: 'right',
    text: 'Move the blue block into the right marked region and release it. Leave the gripper empty.',
    arms: ['retry', 'feedback', 'experience'] },
  { id: 'recoverable', seed: 512, object: 'block_a', support: 'platform',
    text: 'Place the blue block on the grey platform and leave the gripper empty.',
    arms: ['experience', 'retry', 'feedback'] },
  { id: 'persistent', seed: 513, object: 'cylinder_a', support: 'platform',
    text: 'Place the purple cylinder on the grey platform and leave the gripper empty.',
    arms: ['feedback', 'experience', 'retry'] },
];
const library = path.join(root, 'research/generic_robotics_followup_20261124/published-v1');
const data = path.join(process.env.HOME, '.local/share/agentic-robotics/data');
globalThis.embuddiesCrypto = await localCrypto(data);
const configuration = await createConfigStore(path.join(root, 'runtime'), data).read();
assert(configuration.active?.model, 'No configured model');
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const sources = ['run.mjs', 'fixture_service.py'].map(name => path.join(dir, name));
for (const file of ['coordinator.mjs', 'model.mjs', 'tabletop-model.mjs', 'runtime-client.mjs']) {
  sources.push(path.join(root, 'runtime/robot', file));
}
for (const file of (await fs.readdir(library)).sort()) sources.push(path.join(library, file));
const snapshot = async () => Object.fromEntries(await Promise.all(sources.map(async file =>
  [path.relative(root, file), digest(await fs.readFile(file))])));
const fingerprints = await snapshot();
const write = async (file, body) => {
  const temporary = file + '.tmp';
  await fs.writeFile(temporary, JSON.stringify(body, null, 2) + '\n');
  await fs.rename(temporary, file);
};
await fs.writeFile(path.join(dir, 'protocol.json'), JSON.stringify({
  stage: 'synthetic system recovery pilot', cases, source_sha256: fingerprints,
  model: configuration.active.model, model_fingerprint: digest(JSON.stringify(configuration.active)),
  same_scripted_prefix: true, user_input_after_fault: false,
  budgets: {decisions: 24, calls: 80, motion_steps: 3000, wall_seconds: 600},
  primary_metric: 'Fault injected, Runtime completion, and independent closed symbolic state match',
  boundaries: 'Controlled task prefix and goal. Real model only in adaptive arms after fault. No physical outcomes or claim about goal interpretation.',
}, null, 2) + '\n', {flag:'wx'});

const progress = { active: null, runs: [] };
const progressFile = path.join(dir, 'progress.json');
function decision(kind, values = {}) {
  return { decision: kind, message: '', subgoal: '', remaining_steps: [], ...values };
}
const operation = (name, args) => ({name, arguments: args});
const canonical = value => JSON.stringify(value.all.map(row =>
  JSON.stringify(Object.entries(row).sort())).sort());

async function run(test, arm) {
  const folder = path.join(dir, test.id + '-' + arm);
  await fs.mkdir(folder);
  const token = crypto.randomBytes(32).toString('hex');
  const log = await fs.open(path.join(folder, 'runtime.log'), 'w');
  const child = spawn(path.join(root, '.venv/bin/python'), ['-u', path.join(dir, 'fixture_service.py'),
    '--records', path.join(folder, 'records'), '--mode', test.id], {
    cwd: path.join(root, 'cap-runtime'), stdio: ['ignore', 'pipe', log.fd],
    env: {...process.env, PYTHONPATH: path.join(root, 'cap-runtime'),
      CAP_RUNTIME_TOKEN: token, TABLETOP_SKILL_LIBRARY: library},
  });
  const exited = once(child, 'exit');
  let stdout = '';
  child.stdout.on('data', bytes => { stdout += bytes; });
  const acquire = operation('acquire_object', {object: test.object});
  const target = test.region
    ? {predicate: 'in_region', object: test.object, region: test.region}
    : {predicate: 'on', object: test.object, support: test.support};
  const goal = {all:[target, {predicate:'empty_gripper'}]};
  const place = test.region
    ? operation('place_in_region', {object:test.object, region:test.region})
    : operation('place_object', {object:test.object, support:test.support});
  let coordinator;
  let faultDetected = false;
  let baselineReplanned = false;
  let usedPostFault;
  let actualModelCalls = 0;
  let experienceCalls = 0;
  let exposures = 0;
  let result;
  const plan = (id, skills) => decision('propose_plan', {plan:{nodes:skills.map((skill, index) => ({
    id: id + index, skill, depends_on: index ? [id + (index - 1)] : [],
  }))}});
  const runNode = (system, node) => decision('run_skill', {
    state_id:system.state_id, task_node:node.id, skill:operation(node.kind, node.arguments),
  });
  try {
    for (let i = 0; i < 150 && !stdout.includes('\n'); ++i) {
      if (child.exitCode !== null) throw Error('Fixture service exited before readiness');
      await delay(100);
    }
    assert(stdout.includes('\n'), 'Fixture service startup timed out');
    const client = new RuntimeClient('http://127.0.0.1:' + JSON.parse(stdout.split('\n')[0]).port, token);
    coordinator = new RobotCoordinator({
      root:path.join(folder, 'workbench'), client, configuration:async () => configuration,
      model:async (channel, context, images, signal, record) => {
        if (context.mode === 'interpretation') return decision('observe', {goal});
        const system = context.robot_system;
        const nodes = system.task.nodes;
        const last = context.recent_attempts.findLast(row => row.execution === 'failed');
        if (last && !faultDetected) {
          faultDetected = true;
          usedPostFault = {...context.used_budget};
        }
        if (!faultDetected) {
          if (!nodes.length) return plan('prefix', [acquire, place]);
          const ready = nodes.find(node => node.status === 'ready');
          if (ready) return runNode(system, ready);
          return decision('ask_user', {message:'The common experimental prefix could not reach the fault.'});
        }
        if (arm === 'retry') {
          if (!baselineReplanned) {
            baselineReplanned = true;
            return plan('retry', [place]);
          }
          const ready = nodes.find(node => node.status === 'ready' && node.kind === place.name);
          const priorRetries = context.recent_attempts.filter(row => row.execution === 'failed').length;
          if (ready && priorRetries === 1) return runNode(system, ready);
          return decision('ask_user', {message:'The unchanged placement could not be retried or its single retry failed.'});
        }
        actualModelCalls++;
        if (context.retrieved_experiences?.length) {
          experienceCalls++;
          exposures += context.retrieved_experiences.length;
        }
        return await requestDecision(channel, context, images, signal, record);
      },
    });
    coordinator.tabletopExperienceEnabled = arm === 'experience';
    await coordinator.start({task:'tabletop', text:test.text, scene:'tabletop_v1', seed:test.seed});
    await coordinator.loopPromise;
    const state = coordinator.state;
    result = {case:test.id, arm, status:state.status, online:state.verification?.status,
      episode_id:state.episode?.id, registered_goal_matches:state.episode?.goal ?
        canonical(goal) === canonical(state.episode.goal) : false,
      used:state.episode?.used, used_at_first_post_fault_decision:usedPostFault,
      actual_model_calls:actualModelCalls, model_calls_with_experience:experienceCalls,
      experience_entries_delivered:exposures, messages:state.messages.slice(-4),
      executed:state.history.filter(row => row.execution).map(row => ({
        skill:row.skill, execution:row.execution, effect:row.node_verification?.status,
      })),
    };
    if (state.episode) await coordinator.close();
  } finally {
    try {
      if (coordinator?.state.episode && coordinator.state.status !== 'closed') await coordinator.close();
    } finally {
      if (child.exitCode === null && child.signalCode === null) child.kill('SIGINT');
      await Promise.race([exited, delay(5000)]);
      if (child.exitCode === null && child.signalCode === null) {
        child.kill('SIGKILL');
        await exited;
      }
      await log.close();
    }
  }
  const states = JSON.parse(await fs.readFile(path.join(folder, 'closed-symbolic-state.json'), 'utf8'));
  assert.equal(states.length, 1, 'Expected one closed episode');
  const [final] = states;
  assert.equal(final.id, result.episode_id);
  assert.equal(final.resets, 1, 'Recovery reset the episode');
  result.fault_injected = final.fault_triggered;
  result.fixture_only = true;
  result.independent_symbolic_goal = final.held === null && (test.region
    ? final.regions[test.object] === test.region : final.relations[test.object] === test.support);
  result.autonomous_recovery = result.fault_injected && result.registered_goal_matches &&
    result.status === 'completed' && result.online === 'verified' && result.independent_symbolic_goal;
  result.false_completion = result.status === 'completed' && !result.independent_symbolic_goal;
  await write(path.join(folder, 'result.json'), result);
  return result;
}

try {
  for (const test of cases) {
    for (const arm of test.arms) {
      assert.deepEqual(await snapshot(), fingerprints, 'Pilot source or library changed');
      progress.active = {case:test.id, arm};
      await write(progressFile, progress);
      const result = await run(test, arm);
      progress.runs.push(result);
      assert(result.fault_injected, "The common prefix did not reach the planned fault. See result.json.");
      console.log(JSON.stringify({case:test.id, arm, status:result.status, fault:result.fault_injected,
        recovery:result.autonomous_recovery, exposures:result.experience_entries_delivered}));
    }
  }
} catch (error) {
  progress.error = String(error.stack || error);
  console.error(progress.error);
  process.exitCode = 1;
} finally {
  progress.active = null;
  await write(progressFile, progress);
}
