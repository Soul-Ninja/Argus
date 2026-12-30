"""The only way out for a browser that tests a real website.

It runs in its own container between the browser's closed network and the internet. It opens
connections to the approved hosts on port 443, and only to an address it has just checked. The
browser's traffic stays encrypted end to end.
"""

import os
import re
import socket
import socketserver
import sys
import threading

from . import network

LISTEN_PORT = 8080
TARGET_PORT = 443
CONNECT_SECONDS = 10
IDLE_SECONDS = 60
MAX_HEADER = 8192
MAX_CONNECTIONS = 64
MAX_BYTES = 500 * 1024 * 1024  # For the whole run


class Gate(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = os.name == "posix"

    def __init__(self, address: tuple[str, int], hosts: list[str]):
        super().__init__(address, _Handler)
        self.hosts = hosts
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._lock, self._left = threading.Lock(), MAX_BYTES

    def spend(self, size: int) -> bool:
        with self._lock:
            self._left -= size
            return self._left >= 0


class _Handler(socketserver.BaseRequestHandler):
    server: Gate

    def handle(self) -> None:
        if not self.server.slots.acquire(blocking=False):
            return self._refuse("503 Busy")
        try:
            self._serve()
        except OSError:
            pass  # Either side hung up
        finally:
            self.server.slots.release()

    def _serve(self) -> None:
        self.request.settimeout(CONNECT_SECONDS)
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.request.recv(MAX_HEADER)
            head += chunk
            if not chunk or len(head) > MAX_HEADER:
                return self._refuse("400 Bad Request")
        head, early = head.split(b"\r\n\r\n", 1)
        asked = re.fullmatch(r"CONNECT ([^\s:]+):(\d+) HTTP/1\.[01]", head.split(b"\r\n")[0].decode("latin-1"))
        if early or not asked or asked[1].lower() not in self.server.hosts or int(asked[2]) != TARGET_PORT:
            return self._refuse("403 Forbidden")
        for address in network.public_addresses(asked[1].lower(), 5)[:4]:
            try:
                upstream = socket.create_connection((address, TARGET_PORT), CONNECT_SECONDS)
                break
            except OSError:
                continue
        else:
            return self._refuse("502 Bad Gateway")
        with upstream:
            self.request.sendall(b"HTTP/1.1 200 Connected\r\n\r\n")
            upstream.settimeout(IDLE_SECONDS)
            self.request.settimeout(IDLE_SECONDS)
            back = threading.Thread(target=self._copy, args=(upstream, self.request), daemon=True)
            back.start()
            self._copy(self.request, upstream)
            back.join()

    def _copy(self, source: socket.socket, target: socket.socket) -> None:
        try:
            while (data := source.recv(65536)) and self.server.spend(len(data)):
                target.sendall(data)
        except OSError:
            pass
        for end in (source, target):  # Ends the copy in the other direction too
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _refuse(self, status: str) -> None:
        self.request.sendall(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())


def main() -> None:
    gate = Gate(("0.0.0.0", LISTEN_PORT), sys.argv[1:])
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    print("ready", flush=True)
    sys.stdin.read()  # Closes when the worker is gone


if __name__ == "__main__":
    main()
