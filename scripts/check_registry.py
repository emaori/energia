"""Verify anonymous GHCR access, both platforms and OCI labels without Docker credentials."""

import argparse
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ACCEPT = 'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'


def get(url, token=None, *, head=False):
    headers = {'Accept': ACCEPT}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with urlopen(Request(url, headers=headers, method='HEAD' if head else 'GET'), timeout=30) as response:
        return None if head else json.load(response)


def check(image, tag, revision=None):
    if not re.fullmatch(r'ghcr\.io/[a-z0-9._-]+/[a-z0-9._/-]+', image) or not re.fullmatch(r'[A-Za-z0-9_.-]+', tag):
        raise ValueError('Image or tag not valid')
    repository = image.removeprefix('ghcr.io/')
    # No Basic auth, saved Docker config, environment credential or GitHub token is used.
    token = get('https://ghcr.io/token?' + urlencode({'service': 'ghcr.io', 'scope': f'repository:{repository}:pull'}))['token']
    base = 'https://ghcr.io/v2/' + repository
    index = get(base + '/manifests/' + tag, token)
    selected = {m['platform']['architecture']: m for m in index['manifests']
                if m.get('platform', {}).get('os') == 'linux' and m['platform'].get('architecture') in ('amd64', 'arm64')}
    assert set(selected) == {'amd64', 'arm64'}, 'Missing amd64/arm64 manifest'
    for architecture, descriptor in selected.items():
        manifest = get(base + '/manifests/' + descriptor['digest'], token)
        config = get(base + '/blobs/' + manifest['config']['digest'], token)
        labels = config['config']['Labels']
        assert config['architecture'] == architecture
        assert config['config']['User'] == '10001:10001'
        assert labels['org.opencontainers.image.source'] == 'https://github.com/' + repository
        assert labels['org.opencontainers.image.licenses'] == 'MIT'
        assert labels['org.opencontainers.image.version'] == tag
        assert re.fullmatch(r'[0-9a-f]{40}', labels['org.opencontainers.image.revision'])
        if revision:
            assert labels['org.opencontainers.image.revision'] == revision
        for layer in manifest['layers']:
            get(base + '/blobs/' + layer['digest'], token, head=True)
    return {'image': image + ':' + tag, 'anonymous': True, 'platforms': sorted(selected), 'revision': revision}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', default='ghcr.io/emaori/energia')
    parser.add_argument('--tag', required=True)
    parser.add_argument('--revision')
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.image, args.tag, args.revision)))
    except HTTPError as error:
        parser.exit(1, f'Anonymous GHCR access failed (HTTP {error.code}). Check package visibility and tag.\n')
    except (OSError, ValueError, KeyError, AssertionError) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
