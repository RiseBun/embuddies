import tarfile, pathlib, hashlib, json
root=pathlib.Path('../robotics-reference/eua').resolve()
out=[]
partial=root/'.partial'
partial.mkdir(exist_ok=True)
for row in pathlib.Path('research/eua_loop_20261214/snap.log').read_text().splitlines():
 if '/' not in row:continue
 repo,sha=row.split()
 name=repo.split('/')[-1]
 archive=root/f'{name}-{sha}.tar.gz'
 target=root/f'{name}-{sha}'
 with tarfile.open(archive) as f:
  for m in f:
   if not m.isfile():continue
   m.name=m.name.partition('/')[2]
   if not m.name:continue
   f.extract(m,target,filter='data')
 if (root/name/'.git').is_dir() and not (partial/name).exists():
  (root/name).rename(partial/name)
 if not (root/name).exists(): (root/name).symlink_to(target.name)
 with archive.open('rb') as f: out.append(dict(repo=repo,commit=sha,archive_sha256=hashlib.file_digest(f,'sha256').hexdigest()))
 print(name,flush=True)
(root/'sources.json').write_text(json.dumps(out,indent=2))
