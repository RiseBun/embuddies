from agentic_cap.scene_factory.eua import *
d=Path("research/eua_loop_20261214").resolve()
out=d/'revalidation'
out.mkdir(exist_ok=False)
for row in read(d/'deliver/results.json')['results']:
 spec=Path(row['scene'])
 assert digest(spec)==row['scene_sha256']
 folder=out/row['group']/row['name']
 folder.mkdir(parents=True)
 path=folder/'scene_spec.json'
 path.write_bytes(spec.read_bytes())
 result=validate_scene_spec(path)
 save(folder/'preflight.json',result)
 print(row['name'],result['bodies'],result['preflight'],flush=True)
