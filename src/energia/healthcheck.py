"""Container liveness probe, requiring no external tools or writes."""

import json
from urllib.request import urlopen


def main():
    try:
        with urlopen('http://127.0.0.1:8080/api/health', timeout=3) as response:
            if response.status != 200 or json.load(response).get('status') != 'ok':
                return 1
    except (OSError, ValueError):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
