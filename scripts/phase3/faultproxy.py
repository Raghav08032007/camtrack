"""TCP relay with switchable faults, for soak tests (stand-ins for a pulled cable, a rebooting camera or router).

Put one between the edge agent and each test camera, and one between the agent and the server:

* up        - bytes pass both ways.
* blackhole - nothing passes, but connections stay open and new ones are accepted and held: what a pulled
              cable or a router that is restarting looks like (no reset, just silence until timeouts).
* down      - every connection is closed and new ones are refused: a camera or server that is rebooting.

Going back to "up" resumes held connections (late packets after an outage, as real TCP does).
Only listens on 127.0.0.1.
"""

from __future__ import annotations

import socket
import threading
import time
from typing import Optional

MODES = ("up", "blackhole", "down")


class _Conn:
    def __init__(self, client: socket.socket) -> None:
        self.client = client
        self.upstream: Optional[socket.socket] = None
        self.closed = threading.Event()

    def close(self) -> None:
        if self.closed.is_set():
            return
        self.closed.set()
        for s in (self.client, self.upstream):
            if s is None:
                continue
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass


class FaultProxy:
    def __init__(self, listen_port: int, target_host: str, target_port: int, name: str = "") -> None:
        self.listen_port, self.target = listen_port, (target_host, target_port)
        self.name = name or f"proxy:{listen_port}"
        self.mode = "up"
        self._lock = threading.Lock()
        self._conns: set[_Conn] = set()
        self._listener: Optional[socket.socket] = None
        self._stop = threading.Event()
        self._accept_thread: Optional[threading.Thread] = None
        self.accepted = 0

    # -- control ---------------------------------------------------------------------------------------------
    def start(self) -> "FaultProxy":
        self._open_listener()
        return self

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        with self._lock:
            old, self.mode = self.mode, mode
        if mode == "down":
            self._close_listener()
            for c in list(self._conns):
                c.close()
        elif old == "down":
            self._open_listener()

    def stop(self) -> None:
        self._stop.set()
        self._close_listener()
        for c in list(self._conns):
            c.close()

    def connections(self) -> int:
        return sum(1 for c in self._conns if not c.closed.is_set())

    # -- internals -------------------------------------------------------------------------------------------
    def _open_listener(self) -> None:
        if self._listener is not None:
            return
        ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ls.bind(("127.0.0.1", self.listen_port))
        ls.listen(64)
        ls.settimeout(0.5)
        self._listener = ls
        self._accept_thread = threading.Thread(target=self._accept_loop, args=(ls,), daemon=True, name=f"{self.name}-accept")
        self._accept_thread.start()

    def _close_listener(self) -> None:
        ls, self._listener = self._listener, None
        if ls is not None:
            try:
                ls.shutdown(socket.SHUT_RDWR)  # Linux keeps accepting while another thread waits in accept()
            except OSError:
                pass  # Windows and macOS refuse this on a listening socket; close() is enough there
            try:
                ls.close()
            except OSError:
                pass

    def _accept_loop(self, ls: socket.socket) -> None:
        while not self._stop.is_set() and self._listener is ls:
            try:
                client, _ = ls.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            conn = _Conn(client)
            with self._lock:
                self._conns.add(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True, name=f"{self.name}-conn").start()

    def _serve(self, conn: _Conn) -> None:
        try:
            while self.mode == "blackhole" and not conn.closed.is_set() and not self._stop.is_set():
                time.sleep(0.1)  # held: accepted, but nothing reaches the target yet
            if conn.closed.is_set() or self.mode == "down":
                return
            try:
                conn.upstream = socket.create_connection(self.target, timeout=5)
            except OSError:
                return  # target is not there: the client sees its connection closed
            conn.upstream.settimeout(None)
            t = threading.Thread(target=self._pipe, args=(conn.upstream, conn.client, conn), daemon=True)
            t.start()
            self._pipe(conn.client, conn.upstream, conn)
            t.join(timeout=1)
        finally:
            conn.close()
            with self._lock:
                self._conns.discard(conn)

    def _pipe(self, src: socket.socket, dst: socket.socket, conn: _Conn) -> None:
        src.settimeout(0.2)
        while not conn.closed.is_set():
            if self.mode == "blackhole":
                time.sleep(0.05)  # stop reading: the sender's data waits, as on a dead link
                continue
            try:
                data = src.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            while self.mode == "blackhole" and not conn.closed.is_set():
                time.sleep(0.05)  # read just as the link went dark: it waits like everything else
            if not self._send_all(dst, data, conn):
                break
        conn.close()

    def _send_all(self, dst: socket.socket, data: bytes, conn: _Conn) -> bool:
        """sendall that survives the short socket timeout used for reading (both directions share it)."""
        view = memoryview(data)
        while view and not conn.closed.is_set():
            try:
                sent = dst.send(view)
            except socket.timeout:
                continue
            except OSError:
                return False
            view = view[sent:]
        return not conn.closed.is_set()
