#!/usr/bin/env python3
"""PTY, chat, port and daemon runtime checks. Linux only; run after zig build."""

import fcntl
import os
from pathlib import Path
import pty
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time

CLIENT = Path(os.environ.get("TT_BIN", Path(__file__).resolve().parents[1] / "zig-out/bin/tt++")).resolve()
TIMEOUT = float(os.environ.get("TT_TIMEOUT", "15"))


class Client:
    """tt++ as a session leader on its own pseudo terminal."""

    def __init__(self, home, rows=30, cols=100):
        self.log = b""
        self.pos = 0
        self.status = None
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.chdir(home)
                winsize(0, rows, cols)
                os.execve(CLIENT, [str(CLIENT), "-G"], {"HOME": str(home), "TERM": "xterm"})
            finally:
                os._exit(127)

    def pump(self, wait=0.05):
        if self.fd < 0 or not select.select([self.fd], [], [], wait)[0]:
            return
        try:
            chunk = os.read(self.fd, 65536)
        except OSError:
            chunk = b""
        if chunk:
            self.log += chunk
        else:
            os.close(self.fd)
            self.fd = -1

    def expect(self, pattern):
        """Wait for a regex in output not yet consumed by an earlier expect."""
        deadline = time.monotonic() + TIMEOUT
        while True:
            match = re.compile(pattern).search(self.log, self.pos)
            if match:
                self.pos = match.end()
                return match
            if time.monotonic() > deadline or self.fd < 0:
                raise AssertionError(f"missing {pattern!r} in {self.log[self.pos:][-3000:]!r}")
            self.pump()

    def type(self, data):
        os.write(self.fd, data)

    def line(self, text):
        self.type(text.encode() + b"\r")

    def wait(self):
        deadline = time.monotonic() + TIMEOUT
        while self.status is None:
            self.pump()
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = os.waitstatus_to_exitcode(status)
            elif time.monotonic() > deadline:
                raise AssertionError(f"client did not exit: {self.log[-2000:]!r}")
        return self.status

    def close(self):
        if self.status is None:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.status = os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1])
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def winsize(fd, rows, cols):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def recv_until(client, sock, needle):
    """Read a socket while draining the PTY so the client can never block on it."""
    data = b""
    deadline = time.monotonic() + TIMEOUT
    while needle not in data:
        client.pump(0)
        if time.monotonic() > deadline:
            raise AssertionError(f"missing {needle!r} in {data!r}")
        if select.select([sock], [], [], 0.05)[0]:
            chunk = sock.recv(4096)
            if not chunk:
                raise AssertionError(f"peer closed before {needle!r}: {data!r}")
            data += chunk
    return data


def test_terminal(client, home):
    client.line("#showme {TERM_$HOME_OK}")
    client.expect(rb"TERM_\$HOME_OK")
    client.line("#info command on")
    client.expect(rb"INFO STATUS FOR COMMANDS HAS BEEN SET TO: ON")
    client.type(b"\x1b]9;tt-probe\x07")
    client.expect(rb"#INFO COMMAND: OSC .*tt-probe")
    client.line("#info command off")
    # Line editing: backspace, and cursor-left followed by insertion.
    client.line("#variable {v} {abX\x7fc}")
    client.line("#variable {w} {ac\x1b[Db}")
    client.line("#showme {EDIT:$v:$w}")
    client.expect(rb"EDIT:abc:abc")
    # A partial character can span keystrokes. An invalid continuation or
    # a line ending must release pending bytes and allow the next command.
    client.line("#config {charset} {UTF-8}")
    client.type(b"#variable {glyph} {\xf0\x9f")
    client.pump()
    client.type(b"\x98\x80}\r")
    client.type(b"#variable {broken} {\xe2!}\r")
    client.line("#showme {RECOVERED:$glyph:$broken:END}")
    client.expect(b"RECOVERED:\xf0\x9f\x98\x80:\xe2!:END")
    client.line("#split 2 1")
    client.expect(rb"\x1b\[3;28r")
    client.line("#showme {SPLIT:ON}")
    client.expect(rb"SPLIT:ON")
    winsize(client.fd, 40, 90)
    client.expect(rb"\x1b\[3;38r")
    client.line("#screen get rows r;#screen get cols c;#showme {SIZE:$r:$c}")
    client.expect(rb"SIZE:40:90")
    client.line("#unsplit")
    client.line("#showme {SPLIT:OFF}")
    client.expect(rb"SPLIT:OFF")


def test_chat(client, home):
    port = free_port()
    client.line(f"#chat initialize {port}")
    client.expect(rb"Initialized chat on port %d" % port)

    with socket.create_connection(("127.0.0.1", port), TIMEOUT) as peer:
        peer.sendall(b"CHAT:inbound\n127.0.0.14000 ")
        recv_until(client, peer, b"YES:TinTin\n")
        peer.sendall(b"\x05INBOUND_TO_CLIENT\xff")
        client.expect(rb"INBOUND_TO_CLIENT")
        client.line("#chat message inbound CLIENT_TO_INBOUND")
        recv_until(client, peer, b"CLIENT_TO_INBOUND")

    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(TIMEOUT)
        client.line(f"#chat call 127.0.0.1 {server.getsockname()[1]}")
        with server.accept()[0] as peer:
            recv_until(client, peer, b"CHAT:TinTin\n")
            peer.sendall(b"YES:outbound\n")
            client.expect(rb"outbound")
            client.line("#chat message outbound CLIENT_TO_OUTBOUND")
            recv_until(client, peer, b"CLIENT_TO_OUTBOUND")
    client.line("#chat uninitialize")
    client.line("#showme {CHAT:DONE}")
    client.expect(rb"CHAT:DONE")


def test_port(client, home):
    port = free_port()
    client.line(f"#port initialize srv {port}")
    client.expect(rb"LISTENING ON PORT %d" % port)
    client.line("#event {PORT RECEIVED MESSAGE} {#showme {GOT[%2]}}")
    with socket.create_connection(("127.0.0.1", port), TIMEOUT) as peer:
        client.expect(rb"New connection: 127\.0\.0\.1 D")
        peer.sendall(b"PEER_TO_PORT\n")
        client.expect(rb"PEER_TO_PORT")
        client.line("#port send all PORT_TO_PEER")
        recv_until(client, peer, b"PORT_TO_PEER")
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(TIMEOUT)
        client.line(f"#port call localhost {server.getsockname()[1]}")
        with server.accept()[0] as peer:
            peer.sendall(b"OUTBOUND_PEER_READY\n")
            client.expect(rb"Connection made to ")
            client.line("#port send all PORT_TO_OUTBOUND")
            recv_until(client, peer, b"PORT_TO_OUTBOUND")
    # If a server accepts but sends nothing, #port call must return after CALL_TIMEOUT.
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(TIMEOUT)
        client.line(f"#port call 127.0.0.1 {server.getsockname()[1]}")
        with server.accept()[0] as peer:
            peer.settimeout(TIMEOUT)
            if peer.recv(1):
                raise AssertionError("expected the idle peer to be closed")
    client.line("#port uninitialize")
    client.line("#showme {PORT:DONE}")
    client.expect(rb"PORT:DONE")
    with socket.socket() as probe:
        probe.settimeout(TIMEOUT)
        if not probe.connect_ex(("127.0.0.1", port)):
            raise AssertionError("port still listening")


def test_daemon(client, home):
    client.line("#variable {kept} {DAEMON_STATE}")
    client.line("#daemon detach probe")
    if client.wait() != 0:
        raise AssertionError(f"detach exit status {client.status}")
    sockets = []
    deadline = time.monotonic() + TIMEOUT
    while not sockets:
        sockets = list(home.rglob("probe_*.s"))
        if time.monotonic() >= deadline:
            raise AssertionError(f"no daemon socket: {client.log[-2000:]!r}")
        time.sleep(0.05)
    pid = int(sockets[0].stem.rsplit("_", 1)[1])
    daemon = os.pidfd_open(pid)
    viewer = takeover = None
    try:
        viewer = Client(home)
        viewer.line("#daemon list")
        viewer.expect(rb"DAEMONS HAVE BEEN DEFINED(?s:.*?)probe_%d" % pid)
        viewer.line("#daemon attach probe")
        viewer.expect(rb"DAEMON UPDATE: ATTACHED \{[^}]*probe_%d\.s\}" % pid)
        viewer.line("#showme {ATTACHED:$kept}")
        viewer.expect(rb"ATTACHED:DAEMON_STATE")
        takeover = Client(home)
        takeover.line("#daemon attach probe")
        takeover.expect(rb"DAEMON UPDATE: ATTACHED \{[^}]*probe_%d\.s\}" % pid)
        viewer.expect(rb"DAEMON UPDATE: UNATTACHING")
        takeover.line("#showme {TAKEOVER:$kept}")
        takeover.expect(rb"TAKEOVER:DAEMON_STATE")
        takeover.line("#end")
        if not select.select([daemon], [], [], TIMEOUT)[0]:
            raise AssertionError("daemon survived #end")
    finally:
        for attached in (viewer, takeover):
            if attached:
                attached.close()
        try:
            signal.pidfd_send_signal(daemon, signal.SIGKILL)
        except ProcessLookupError:
            pass
        finally:
            os.close(daemon)


def main(names):
    failed = 0
    for name in names or ["terminal", "chat", "port", "daemon"]:
        with tempfile.TemporaryDirectory(prefix="tt-") as directory:
            home = Path(directory)
            client = Client(home)
            try:
                client.line("#showme {READY}")
                client.expect(rb"READY")
                globals()[f"test_{name}"](client, home)
                if client.status is None:
                    client.line("#end")
                    if client.wait() != 0:
                        raise AssertionError(f"exit status {client.status}")
                print(f"PASS {name}")
            except (AssertionError, OSError) as error:
                failed += 1
                print(f"FAIL {name}: {error}")
            finally:
                client.close()
    return failed


if __name__ == "__main__":
    if not sys.platform.startswith("linux"):
        sys.exit("client_runtime.py requires Linux")
    # Both services listen on wildcard addresses. Give them only loopback.
    names = sys.argv[1:]
    if not names or {"chat", "port"}.intersection(names):
        if os.environ.get("TT_RUNTIME_NETNS") != os.readlink("/proc/self/ns/net"):
            command = 'ip link set lo up && export TT_RUNTIME_NETNS=$(readlink /proc/self/ns/net) && exec "$@"'
            sys.exit(subprocess.call(["unshare", "-Urn", "sh", "-ec", command, "sh",
                                      sys.executable, __file__, *names]))
    sys.exit(1 if main(names) else 0)
