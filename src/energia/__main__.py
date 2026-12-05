"""Run the dependency-free development scaffold."""

import argparse
import logging
import os

from energia import __version__
from energia.server import create_server


def port_number(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("La porta deve essere un numero.") from error
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("La porta deve essere compresa tra 0 e 65535.")
    return port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Server di sviluppo Energia")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=port_number, default=8097)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--data-dir", default=os.environ.get("ENERGIA_DATA_DIR", "data"))
    parser.add_argument("--allow-host", action="append", default=[])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with create_server(args.host, args.port, data_dir=args.data_dir, allowed_hosts=args.allow_host) as server:
        host, port = server.server_address
        print(f"Energia sviluppo: http://{host}:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
