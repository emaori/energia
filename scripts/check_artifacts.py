"""Build and audit public distributions and Docker artifacts with synthetic canaries."""

import argparse
import fnmatch
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MARKER = b'ENERGIA_SYNTHETIC_' + b'PRIVATE_CANARY_MUST_NOT_SHIP_918273645'
PRIVATE = ('*.pdf', '*.csv', '*.json', '*.sqlite', '*.sqlite3', '*.db', '*-wal', '*-shm', '*-journal',
           '*.zip', '*.tar', '*.tar.gz', '*.tgz', '.env', '.env.*', '*.pem', '*.key', '*.p12', '*.pfx', 'credentials*', 'data.js')
PRIVATE_DIRS = {'data', 'originals', 'sources', 'backups', 'private', 'local', 'secrets', '.ssh', 'screenshots', 'downloads', 'uploads'}
CREDENTIAL = re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[A-Z0-9]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|sk-proj-[A-Za-z0-9_-]{30,})')
CANARIES = ('data/archive.sqlite', 'data/originals/invoice.pdf', 'originals/invoice.PDF', 'records.json',
            'export.csv', 'backup.zip', '.env', 'credentials.txt', 'src/energia/invoice.Pdf',
            'src/energia/records.Json', 'src/energia/.env.local', 'src/energia/archive.sqlite-wal',
            'src/energia/ui/assets/data.js', 'src/energia/private/record.json', 'src/energia/secrets/key.pem',
            'src/energia/unexpected-private.txt', 'src/energia/private/note.txt')


def run(command, **kwargs):
    return subprocess.check_output(command, **kwargs)


def forbidden(name):
    p = Path(name)
    return ((p.name != '.env.example' and any(fnmatch.fnmatch(p.name.lower(), pattern) for pattern in PRIVATE))
            or bool(set(p.parts) & PRIVATE_DIRS))


def inspect_file(name, data):
    if forbidden(name) or MARKER in data or CREDENTIAL.search(data):
        raise RuntimeError('Private artifact or credential detected: ' + name)


def package_check(path):
    if path.suffix == '.whl':
        with zipfile.ZipFile(path) as archive:
            entries = {name: archive.read(name) for name in archive.namelist() if not name.endswith('/')}
    else:
        with tarfile.open(path) as archive:
            entries = {m.name: archive.extractfile(m).read() for m in archive if m.isfile()}
    for name, data in entries.items():
        inspect_file(name, data)
    for required in ('energia/ui/index.html', 'energia/ui/assets/app.js', 'energia/ui/assets/backups.js'):
        assert any(name.endswith(required) for name in entries), (path.name, required)
    print('Package verified:', path.name, flush=True)


def image_marker_check(image, directory):
    saved = directory / 'image.tar'
    with saved.open('wb') as stream:
        subprocess.run(['docker', 'image', 'save', image], stdout=stream, check=True)
    with tarfile.open(saved) as outer:
        manifests = json.load(outer.extractfile('manifest.json'))
        for layer_name in {layer for manifest in manifests for layer in manifest['Layers']}:
            with tarfile.open(fileobj=outer.extractfile(layer_name), mode='r|*') as layer:
                for member in layer:
                    if not member.isfile():
                        continue
                    previous = b''
                    with layer.extractfile(member) as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                            block = previous + chunk
                            assert MARKER not in block, 'Canary in image layer: ' + member.name
                            previous = block[-len(MARKER):]
    saved.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker', action='store_true', help='Also verify context, image layers and Compose persistence')
    args = parser.parse_args()
    names = run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT).decode().split('\0')
    with tempfile.TemporaryDirectory(prefix='energia-artifact-qa-') as name:
        qa = Path(name)
        source = qa / 'source'
        source.mkdir()
        for relative in dict.fromkeys(filter(None, names)):
            path = ROOT / relative
            if path.is_symlink():
                raise RuntimeError('Symlink in public source: ' + relative)
            data = path.read_bytes()
            inspect_file(relative, data)
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for relative in CANARIES:
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(MARKER)
        packages = qa / 'packages'
        run([sys.executable, '-m', 'build', '--outdir', str(packages), str(source)])
        for path in packages.iterdir():
            package_check(path)
        wheel = next(packages.glob('*.whl'))
        # Import outside the checkout: the actual package must include the complete UI.
        installed = qa / 'installed'
        run([sys.executable, '-m', 'pip', 'install', '--no-deps', '--target', str(installed), str(wheel)])
        run([sys.executable, '-c', "from energia.server import ASSETS,UI_ROOT;assert all((UI_ROOT/p).is_file() for p,k in ASSETS.values())"],
            cwd=qa, env={**os.environ, 'PYTHONPATH': str(installed)})
        if args.docker:
            suffix = uuid.uuid4().hex[:12]
            context_image, app_image = 'energia-context-qa:' + suffix, 'energia-app-qa:' + suffix
            dockerfile = qa / 'Dockerfile.context'
            dockerfile.write_text('FROM scratch\nCOPY . /context/\n')
            try:
                run(['docker', 'build', '--quiet', '--tag', context_image, '--file', str(dockerfile), str(source)])
                image_marker_check(context_image, qa)
                run(['docker', 'build', '--quiet', '--tag', app_image, str(source)])
                image_marker_check(app_image, qa)
                run(['docker', 'run', '--rm', '--read-only', '--entrypoint', 'python', app_image, '-c',
                     "import os;from pathlib import Path;assert os.geteuid()==10001;assert not list(Path('/data').iterdir());"
                     "from energia.server import ASSETS,UI_ROOT;assert all((UI_ROOT/p).is_file() for p,k in ASSETS.values())"])
                run([sys.executable, str(ROOT / 'scripts/container_smoke.py'), '--no-build', '--image', app_image])
                print('Docker context, all final image layers and Compose lifecycle verified.', flush=True)
            finally:
                for image in (context_image, app_image):
                    subprocess.run(['docker', 'image', 'rm', image], stdout=subprocess.DEVNULL, check=False)
        print(f'Artifact audit passed with {len(CANARIES)} synthetic private canaries.', flush=True)


if __name__ == '__main__':
    main()
