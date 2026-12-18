"""Export a local replication bundle from a reviewed commit. No upstream data or private pilots."""
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'analysis/out/paper-release'
INCLUDE = ['LICENSE', '.gitignore', 'package.json', 'pnpm-lock.yaml', 'pnpm-workspace.yaml',
           'tsconfig.base.json','vitest.config.ts', 'packages', 'tasks/g0', 'tasks/dev',
           'scripts/manifest-hash.ts', 'scripts/stratify-tasks.ts', 'scripts/run-search.ts', 'docs/paper',
           'configs/bases.yaml','configs/availability.yaml','experiments/README.md',
           'docs/g0-protocol.md', 'docs/g0-decision-v11.md', 'docs/review-vs-rerun-preregistration.md',
           'analysis/README.md', 'configs/retail-calibration-split.json', 'configs/retail-calibration-pilot.json']


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def main():
    commit = git('rev-parse','HEAD').decode().strip()
    prefix = 'meta-tuning-engine/'
    manifest = json.loads(git('show',commit+':docs/paper/checksums.json'))
    # Use only a file allowlist. The sole data archives are the two G0 grids named in the manifest.
    paths = INCLUDE+[s for s in manifest if s.startswith(('analysis/','experiments/'))]
    FOLDER.mkdir(parents=True,exist_ok=True)
    output = FOLDER/f'agent-review-{commit[:10]}.zip'
    git('archive','--format=zip','--prefix='+prefix,'--output='+str(output),commit,'--',*paths)
    with zipfile.ZipFile(output,'a') as z:
        if z.comment.decode('ascii') != commit:
            raise ValueError('Git archive revision mismatch')
        info = zipfile.ZipInfo(prefix+'PAPER-SOURCE-REVISION',date_time=z.infolist()[0].date_time)
        z.writestr(info,commit+'\n')
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None:
            raise ValueError('Damaged archive')
        entries=[n.removeprefix(prefix) for n in z.namelist() if not n.endswith('/')]
        for rel in entries:
            name = PurePosixPath(rel)
            if (name.is_absolute() or '..' in name.parts or any(s.startswith('.env') for s in name.parts)
                    or 'traces' in name.parts or rel.startswith(('analysis/out/', 'tasks/test/', 'vendor/'))):
                raise ValueError('Unexpected bundle entry: '+rel)
        for name,tag in manifest.items():
            content = z.read(prefix+name)
            if Path(name).suffix.lower() not in ('.pdf','.png'):
                content=content.replace(b'\r\n',b'\n')
            if sha256(content).hexdigest()!=tag:
                raise ValueError('Checksum mismatch in archive: '+name)
    print(json.dumps(dict(commit=commit,file=output.relative_to(ROOT).as_posix(),entries=len(entries),
                          verified=len(manifest),sha256=sha256(output.read_bytes()).hexdigest()),indent=2))


if __name__=='__main__':
    main()
