"""MacRemote command-line entrypoint; launch from the project root."""
import argparse
import ipaddress
import math
from pathlib import Path
import platform
import signal
import subprocess
import sys
import threading

from . import __version__
from .auth import Sessions
from .bridge import DemoBridge, NativeBridge
from .server import App, PrivateHTTPServer
from .tls import authority, context, generate, hosts_from

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
HELPER = ROOT / "dist/MacRemoteAgent.app/Contents/MacOS/MacRemoteAgent"

def announce(line):
    print(line, flush=True)

def serve(args):
    # An explicit bind is required for non-loopback use.
    listeners = []
    for listener in args.listen or ["127.0.0.1:8443"]:
        raw_ip, sep, raw_port = listener.rpartition(":")
        if not sep:
            raise ValueError("--listen must be IP:port")
        ip = ipaddress.ip_address(raw_ip.strip("[]"))
        port = int(raw_port)
        if not 1 <= port <= 65535:
            raise ValueError("invalid port")
        if ip.is_unspecified or ip.is_multicast or ip.is_global:
            raise ValueError("Bind only a specific private LAN, loopback or VPN address.")
        if args.demo and not ip.is_loopback:
            raise ValueError("demo is loopback only")
        listeners.append((str(ip), port))
    if len(set(listeners)) != len(listeners) or len({p for _,p in listeners}) != 1:
        raise ValueError("listeners must be unique and share the same port")
    port = listeners[0][1]
    if not args.demo and platform.system() != "Darwin":
        raise ValueError("real capture requires macOS; use --demo for synthetic testing")
    if not 640 <= args.width <= 1920 or not 1 <= args.fps <= 15 or not math.isfinite(args.quality) or not .3 <= args.quality <= .9:
        raise ValueError("invalid capture settings")
    hosts = hosts_from(args.hosts)
    tls_context = context(args.cert, args.key)
    if args.demo:
        backend = DemoBridge(WEB/"demo.jpg")
    else:
        backend = NativeBridge(args.helper, args.width, args.fps, args.quality)
    sessions = None
    servers, threads = [], []
    stopped = threading.Event()
    try:
        announce(f"MacRemote {__version__} | " + ("DEMO — gerçek kontrol yok" if args.demo else "CANLI — yerel ekran paylaşımı"))
        for host in hosts:
            announce("Tablet adresi: https://" + authority(host, port))
        announce("Sunucuyu kapatmak ve erişimi iptal etmek için Ctrl+C.")
        sessions = Sessions(backend.release, announce)
        app = App(hosts, port, backend, sessions, WEB, args.demo, args.fps)
        for address in listeners:
            servers.append(PrivateHTTPServer(address, app, tls_context))
        for server in servers:
            t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .25}, daemon=True)
            threads.append(t)
            t.start()
        def ticker():
            while not stopped.wait(1):
                sessions.tick()
        threading.Thread(target=ticker, daemon=True).start()
        # SIGTERM and Ctrl+C trigger a graceful close instead of leaving the
        # native child running. The child's stdin EOF releases held keys.
        def stop(_sig, _frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        try:
            while all(t.is_alive() for t in threads):
                stopped.wait(.25)
        except KeyboardInterrupt:
            announce("\nMacRemote durduruluyor; oturum iptal edildi.")
    finally:
        stopped.set()
        if sessions:
            sessions.stop()
        for server, thread in zip(servers, threads):
            server.shutdown()
            thread.join(1)
        for server in servers:
            server.server_close()
        backend.close()

def main():
    parser = argparse.ArgumentParser(prog="python3 -m macremote")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    c = commands.add_parser("cert", help="generate local HTTPS certs")
    c.add_argument("--hosts", default="localhost,127.0.0.1")
    c.add_argument("--out", default="certs")
    s = commands.add_parser("serve", help="start private HTTPS listener")
    s.add_argument("--listen", action="append", help="repeat for multiple private IPs on the same port; default 127.0.0.1:8443")
    s.add_argument("--hosts", default="localhost,127.0.0.1")
    s.add_argument("--cert", default="certs/server.crt")
    s.add_argument("--key", default="certs/server.key")
    s.add_argument("--helper", default=str(HELPER))
    s.add_argument("--width", type=int, default=1280)
    s.add_argument("--fps", type=int, default=10)
    s.add_argument("--quality", type=float, default=.68)
    s.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "cert":
            fingerprint = generate(args.out, hosts_from(args.hosts))
            announce(f"Sertifikalar: {args.out}\nCA SHA-256 (DER): {fingerprint}\nYalnızca ca.cer dosyasını kendi tabletinize güvenli yoldan aktarın. server.key dosyasını paylaşmayın.")
        else:
            serve(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"MacRemote: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
