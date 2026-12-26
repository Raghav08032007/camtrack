"""The soak test's fault proxy behaves like the faults it stands in for (unit test on localhost sockets)."""

import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "phase3"))

from faultproxy import FaultProxy  # noqa: E402


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _echo_server():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)

    def run():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return

            def echo(c=c):
                with c:
                    while True:
                        try:
                            d = c.recv(4096)
                        except OSError:
                            return
                        if not d:
                            return
                        c.sendall(d)
            threading.Thread(target=echo, daemon=True).start()
    threading.Thread(target=run, daemon=True).start()
    return srv


def test_up_blackhole_down_and_back():
    srv = _echo_server()
    proxy = FaultProxy(_free_port(), "127.0.0.1", srv.getsockname()[1]).start()
    try:
        c = socket.create_connection(("127.0.0.1", proxy.listen_port), timeout=2)
        c.sendall(b"hello")
        assert c.recv(16) == b"hello"

        proxy.set_mode("blackhole")  # silence, no reset: the read times out, the connection stays open
        c.sendall(b"during")
        c.settimeout(0.6)
        try:
            c.recv(16)
            raise AssertionError("data passed a blackholed link")
        except socket.timeout:
            pass
        late = socket.create_connection(("127.0.0.1", proxy.listen_port), timeout=2)  # accepted and held
        late.sendall(b"late")
        proxy.set_mode("up")  # held data arrives late, as after a real outage
        c.settimeout(2)
        assert c.recv(16) == b"during"
        late.settimeout(2)
        assert late.recv(16) == b"late"

        proxy.set_mode("down")  # reboot: open connections are closed, new ones refused
        c.settimeout(2)
        assert c.recv(16) == b""
        time.sleep(0.2)
        try:
            socket.create_connection(("127.0.0.1", proxy.listen_port), timeout=1).close()
            raise AssertionError("connection accepted while down")
        except OSError:
            pass
        proxy.set_mode("up")
        again = socket.create_connection(("127.0.0.1", proxy.listen_port), timeout=2)
        again.sendall(b"back")
        assert again.recv(16) == b"back"
    finally:
        proxy.stop()
        srv.close()
