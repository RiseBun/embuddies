// Three recovery policies on the same Runtime, action prefix and injected failure.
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

const scripts = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(scripts, '../..');
const dir = path.resolve(process.argv[2]);
const specFile = path.join(dir, 'spec.json');
const spec = JSON.parse(await fs.readFile(specFile, 'utf8'));
const cases = spec.cases;
const library = path.resolve(spec.library);
const frozen = JSON.parse(await fs.readFile(path.join(dir, 'library-frozen.json'), 'utf8'));
const data = path.join(process.env.HOME, '.local/share/agentic-robotics/data');
globalThis.embuddiesCrypto = await localCrypto(data);
const configuration = await createConfigStore(path.join(root, 'runtime'), data).read();
assert(configuration.active?.model, 'No configured model');
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const sources = [path.join(scripts, 'run.mjs'), path.join(scripts, 'physics_service.py'), path.join(dir, 'library-frozen.json'), specFile];
for (const file of ['coordinator.mjs','model.mjs','tabletop-model.mjs','runtime-client.mjs']) {
  sources.push(path.join(root, 'runtime/robot', file));
}
for (const file of (await fs.readdir(library)).sort()) sources.push(path.join(library, file));
const snapshot = async () => Object.fromEntries(await Promise.all(sources.map(async file =>
  [path.relative(root, file), digest(await fs.readFile(file))])));
const fingerprints = await snapshot();
const configurationEnv = {
  TABLETOP_MULTIVIEW:'0', TABLETOP_INSPECTION_POLICY:'lateral', TABLETOP_REPLANNED_RETREAT:'0',
  TABLETOP_EXPANDED_HELD_VIEWS:'0', TABLETOP_EDGE_SUPPORT:'0',
};
const write = async (file, body) => {
  const temporary = file + '.tmp';
  await fs.writeFile(temporary, JSON.stringify(body, null, 2) + '\n');
  await fs.rename(temporary, file);
};
await fs.writeFile(path.join(dir, 'protocol.json'), JSON.stringify({
  stage:'controlled provider failures with physical simulator', cases, source_sha256:fingerprints,
  configuration:configurationEnv, model:configuration.active.model,
  model_fingerprint:digest(JSON.stringify(configuration.active)), library:frozen,
  same_scripted_prefix:true, user_input_after_fault:false,
  budgets:{decisions:24,calls:80,motion_steps:3000,wall_seconds:600},
  primary_metric:'Injected planning failure followed by completion with online and independent physical verification',
  boundaries:'Same scripted goal and prefix. Real model in adaptive arms after failure. Fault is inserted at the planning interface; actual RGB-D, motion and private after-closure evaluation.',
}, null, 2) + '\n', {flag:'wx'});

const progress = {active:null, runs:[]};
const progressFile = path.join(dir, 'progress.json');
let runtimeDigest;
function decision(kind, values = {}) {
  return {decision:kind, message:'', subgoal:'', remaining_steps:[], ...values};
}
const operation = (name,args) => ({name,arguments:args});
const plan = (id, skills) => decision('propose_plan', {plan:{nodes:skills.map((skill, index) => ({
  id:id + index, skill, depends_on:index ? [id + (index-1)] : [],
}))}});
const runNode = (system,node) => decision('run_skill', {
  state_id:system.state_id, task_node:node.id, skill:operation(node.kind,node.arguments),
});

async function run(test, arm) {
  const folder = path.join(dir,test.id+'-'+arm);
  await fs.mkdir(folder);
  const token = crypto.randomBytes(32).toString('hex');
  const log = await fs.open(path.join(folder,'runtime.log'),'w');
  const capRoot = path.join(root,'cap-runtime');
  const child = spawn(path.join(root,'.venv/bin/python'),['-u',path.join(scripts,'physics_service.py'),
    '--records',path.join(folder,'physical'),'--mode',test.id],{
    cwd:capRoot, stdio:['ignore','pipe',log.fd],
    env:{...process.env,...configurationEnv,PYTHONPATH:capRoot,CAP_RUNTIME_TOKEN:token,
      TABLETOP_SKILL_LIBRARY:library, CAP_PROJECT_ROOT:root,
      MUJOCO_GL:'egl', PYOPENGL_PLATFORM:'egl', JAX_PLATFORMS:'cpu'},
  });
  const exited = once(child,'exit');
  let stdout = '';
  child.stdout.on('data', bytes => { stdout += bytes; });
  const acquire = operation('acquire_object',{object:test.object});
  const target = test.region
    ? {predicate:'in_region',object:test.object,region:test.region}
    : {predicate:'on',object:test.object,support:test.support};
  const goal = {all:[target,{predicate:'empty_gripper'}]};
  const place = test.region
    ? operation('place_in_region',{object:test.object,region:test.region})
    : operation('place_object',{object:test.object,support:test.support});
  const faultOperation = test.failedOperation === acquire.name ? acquire : place;
  let coordinator;
  let faultDetected = false;
  let baselineReplanned = false;
  let baselineRetried = false;
  let continuationPlanned = false;
  let collectorPlanned = false;
  let usedAtFault;
  let actualModelCalls = 0;
  const exposures = [];
  try {
    for (let i=0;i<240&&!stdout.includes('\n');i++) {
      if (child.exitCode!==null) throw Error('Physical simulator service exited before readiness');
      await delay(100);
    }
    assert(stdout.includes('\n'),'Physical simulator service startup timed out');
    const client = new RuntimeClient('http://127.0.0.1:'+JSON.parse(stdout.split('\n')[0]).port,token);
    const health = await client.request('/health');
    assert(health.source_digest,'Missing runtime provenance');
    runtimeDigest ??= health.source_digest;
    assert.equal(health.source_digest,runtimeDigest,'Runtime source changed across runs');
    coordinator = new RobotCoordinator({
      root:path.join(folder,'workbench'), client, configuration:async()=>configuration,
      model:async(channel,context,images,signal,record)=>{
        if(context.mode==='interpretation') return decision('observe',{goal});
        const system=context.robot_system;
        assert.equal(system.description.runtime_contract,frozen.runtime_contract,'Validation and trial runtime contracts differ');
        const nodes=system.task.nodes;
        const attempts=context.recent_attempts.filter(row=>row.execution);
        const last=attempts.at(-1);
        if(!faultDetected&&last?.execution==='failed'&&String(last.error).includes(test.injectedError)){
          faultDetected=true;
          usedAtFault={...context.used_budget};
        }
        if(!faultDetected){
          if(last?.execution==='failed') return decision('ask_user',{message:'The common prefix failed before the specified fault.'});
          if(!nodes.length) return plan('prefix',[acquire,place]);
          const ready=nodes.find(node=>node.status==='ready');
          if(ready) return runNode(system,ready);
          return decision('observe',{message:'Wait for public readiness of the common prefix.'});
        }
        if(arm==='collect'){
          if(!collectorPlanned){
            collectorPlanned=true;
            return plan('collect',[
              operation('inspect_object',{object:test.object,evidence:'geometry'}),acquire,place,
            ]);
          }
          const faultIndex=attempts.findIndex(row=>String(row.error).includes(test.injectedError));
          if(attempts.slice(faultIndex+1).some(row=>row.execution==='failed')){
            return decision('ask_user',{message:'The scripted collection trajectory failed its public effect check.'});
          }
          const ready=nodes.find(node=>node.status==='ready');
          if(ready) return runNode(system,ready);
          return decision('observe',{message:'Wait for public readiness of the admitted collection sequence.'});
        }
        if(arm==='retry'){
          if(!baselineReplanned){
            baselineReplanned=true;
            return plan('retry',[faultOperation]);
          }
          if(baselineRetried&&last?.execution==='completed'&&faultOperation.name===acquire.name&&!continuationPlanned){
            continuationPlanned=true;
            return plan('continuation',[place]);
          }
          const requested=continuationPlanned ? place.name : faultOperation.name;
          const ready=nodes.find(node=>node.status==='ready'&&node.kind===requested);
          if(ready&&(!baselineRetried||continuationPlanned)){
            baselineRetried=true;
            return runNode(system,ready);
          }
          if(!baselineRetried && nodes.some(node=>node.kind===requested) && context.used_budget.decisions<10){
            return decision('observe',{message:'Wait for the unchanged operation to become eligible.'});
          }
          return decision('ask_user',{message:'The unchanged action could not be retried or its single retry failed.'});
        }
        actualModelCalls++;
        if(context.retrieved_experiences?.length){
          assert.equal(context.experience_library.fingerprint,frozen.library_fingerprint);
          exposures.push(...context.retrieved_experiences.map(item=>item.id));
        }
        return await requestDecision(channel,context,images,signal,record);
      },
    });
    coordinator.tabletopExperienceEnabled=arm==='experience';
    await coordinator.start({task:'tabletop',text:test.text,scene:'tabletop_v1',seed:test.seed});
    await coordinator.loopPromise;
    const state=coordinator.state;
    const terminal=state.status;
    // The evaluator uses a settled private window from the actual closed episode.
    if(state.episode){
      await delay(1800);
      await coordinator.refresh();
      if(terminal==='completed'){
        const verified=await coordinator.verifyGoal(coordinator.epoch,state.episode.revision,'settled_final_acceptance');
        if(!verified) state.status='needs_attention';
      }
    }
    const result={case:test.id,arm,status:state.status,initial_terminal_status:terminal,
      online:state.verification?.status,episode_id:state.episode?.id,runtime_source_digest:runtimeDigest,
      goal,registered_goal:state.episode?.goal,used:state.episode?.used,
      used_at_first_post_fault_decision:usedAtFault,
      fault_detected:faultDetected,actual_model_calls:actualModelCalls,
      delivered_experience_ids:exposures,messages:state.messages.slice(-5),
      executed:state.history.filter(row=>row.execution).map(row=>({
        skill:row.skill,execution:row.execution,effect:row.node_verification?.status,error:row.error,
      })),
    };
    if(state.episode) await coordinator.close();
    await write(path.join(folder,'result.json'),result);
    return result;
  } finally {
    try{
      if(coordinator?.state.episode&&coordinator.state.status!=='closed') await coordinator.close();
    }finally{
      if(child.exitCode===null&&child.signalCode===null) child.kill('SIGINT');
      await Promise.race([exited,delay(7000)]);
      if(child.exitCode===null&&child.signalCode===null){
        child.kill('SIGKILL');
        await exited;
      }
      await log.close();
    }
  }
}

try{
  for(const test of cases){
    for(const arm of test.arms){
      assert.deepEqual(await snapshot(),fingerprints,'Trial source or library changed');
      progress.active={case:test.id,arm};
      await write(progressFile,progress);
      const result=await run(test,arm);
      progress.runs.push(result);
      console.log(JSON.stringify({case:test.id,arm,status:result.status,fault:result.fault_detected,
        online:result.online,experience_count:result.delivered_experience_ids.length}));
    }
  }
}catch(error){
  progress.error=String(error.stack||error);
  console.error(progress.error);
  process.exitCode=1;
}finally{
  progress.active=null;
  await write(progressFile,progress);
}
