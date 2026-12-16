"""Start the workflow MCP server from a YAML config. Start the microscope it drives first, from its own repository."""
import argparse
import signal
import socket
import sys
import threading
from _thread import interrupt_main
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workflow_server.__main__ import main as workflow_server
from workflow_server.settings import read_settings


def port_in_use(host: str, port: int) -> bool:
    try:
        socket.create_connection(({"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host.strip("[]")), port), timeout=0.5).close()
        return True
    except OSError:
        return False


def stop_with(parent: psutil.Process) -> None:
    parent.wait()
    interrupt_main()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yaml", required=True, metavar="PATH", help="the config to start from")
    parser.add_argument("--parent-pid", type=int, help="stop when this process ends")
    args = parser.parse_args(argv)
    try:
        settings = read_settings(args.yaml)
        if port_in_use(settings.http_host, settings.http_port):
            raise ValueError(f"port {settings.http_port} is already in use by another program")
        parent = psutil.Process(args.parent_pid) if args.parent_pid else None
    except (OSError, ValueError, psutil.NoSuchProcess) as problem:
        print(f"Failed: {problem}", flush=True)
        return 1
    # Ctrl+Break and SIGTERM must unwind like Ctrl+C, so that a running workflow puts its settings back.
    for name in ("SIGBREAK", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.default_int_handler)
    if parent:
        threading.Thread(target=stop_with, args=(parent,), daemon=True).start()
    try:
        return workflow_server(["--config", args.yaml, "serve"])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
