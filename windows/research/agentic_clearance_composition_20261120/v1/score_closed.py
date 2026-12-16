import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parent
cases=[]
# Admission/closure barrier before any simulator-private file is opened.
for variant in ['baseline','candidate']:
 directory=root/(variant+'-records')
 results=json.loads((directory/'results.json').read_text())
 if len(results)!=2: raise RuntimeError('Incomplete diagnostic; do not score')
 for row in results:
  episode=directory/row['episode_id']
  state=json.loads((episode/'episode.json').read_text())
  events=[json.loads(line) for line in (episode/'events.jsonl').read_text().splitlines() if line]
  if state['status']!='closed' or events[-1]['kind']!='episode_closed':raise RuntimeError('Episode still open')
  cases.append((variant,row,episode,state,events))
output=[]
for variant,row,episode,state,events in cases:
 samples=[json.loads(line) for line in (episode/'evaluation-private.jsonl').read_text().splitlines() if line]
 closed=events[-1]['time'];post=[s for s in samples if closed-1.5<=s['time']<=closed]
 span=post[-1]['time']-post[0]['time'] if post else 0
 stable=(all(s['task_completed'] is True for s in post) if len(post)>=2 and span>=.5 else None)
 before=row.get('before_clearance',{})
 acquisition=(row.get('acquisitions') or [{}])[-1]
 result=dict(variant=variant,mode=row['mode'],episode_id=row['episode_id'],setup_error=row.get('setup_error'),
  initial_clearance_reason=before.get('reason'),
  initial_clearance_gap_m=(before['required_tcp_z_m']-before['actual_tcp_xyz'][2]) if 'required_tcp_z_m' in before else None,
  public_at_close=row['public_final']['status'],independent_settle_success=stable,
  settle_samples=len(post),settle_span_seconds=span,reset_count=next((e.get('reset_count') for e in events if e['kind']=='backend_configured'),None),
  clearance_retreats=row['clearance_retreats'],views_used=acquisition.get('views_used'),
  inspection_reason=acquisition.get('reason'),used=state['used'],
  budgets_match=state['used']['calls']==sum(e['kind']=='api_started' for e in events),
  false_confirmation=stable is False and row['public_final']['status']=='verified')
 output.append(result)
summary=dict(job_id='20947',archive_sha256=json.loads((root/'admission.json').read_text())['archive_sha256'],
 scope='Fixed controller; seen seed 62; synthetic occlusion and deliberate 4mm gap; all four episodes closed before private scoring; no LLM or natural success-rate claim',cases=output)
(root/'independent-summary.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(summary))
