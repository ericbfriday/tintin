"""Run as PID 1 in a private PID namespace, inside the fixture's work directory."""

import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time


DIRECTORY = Path(".tintin/daemons")
DAEMON = DIRECTORY / "probe_3.s"


def receive(peer, log, token=None):
    data = bytearray()
    while token is None or token not in data:
        chunk = peer.recv(4096)
        if not chunk and token is None:
            return
        if not chunk or len(data) > 65536:
            raise RuntimeError(f"missing daemon response {token!r}")
        log.write(chunk)
        data.extend(chunk)


def viewer(argv, silent):
    # PID 1 owns the socket, PID 2 is the client under test.
    DIRECTORY.mkdir(parents=True)
    path = DIRECTORY / "probe_1.s"
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen()
        listener.settimeout(4)
        client = subprocess.Popen(argv)
        with listener.accept()[0] as peer:
            # A half-close satisfies the attach read check without leaving
            # unread data when the client exits after sending its input.
            if not silent:
                peer.shutdown(socket.SHUT_WR)
            with open("wire", "wb") as log:
                while data := peer.recv(4096):
                    log.write(data)
        if client.wait() != 0:
            raise RuntimeError("viewer failed")
    path.unlink()


def connect():
    # The launcher exits before the daemon necessarily reaches listen().
    deadline = time.monotonic() + 3
    while True:
        peer = socket.socket(socket.AF_UNIX)
        peer.settimeout(4)
        try:
            peer.connect(str(DAEMON))
            return peer
        except (FileNotFoundError, ConnectionRefusedError):
            peer.close()
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def lifecycle(argv, mode):
    # The launcher is PID 2. Its only fork is adopted here as PID 3.
    # The reference signals a file descriptor as if it were a PID during
    # takeover. Keep fd 3 occupied so it cannot signal the daemon itself.
    if mode == "takeover-fd3":
        # The maintained regression deliberately leaves descriptor 3 free.
        mode = "takeover"
        subprocess.run(argv, check=True)
    else:
        with open(os.devnull, "rb") as reserved:
            subprocess.run(argv, check=True, pass_fds=(reserved.fileno(),))
    # Wait for the initial redraw as well as the attach notice. The two
    # writes can land in separate reads, especially under sanitizers.
    attached = b"TO PID {1}.\x1b[0m\n\r\x1b[24;1H"
    with connect() as first, open("first.wire", "wb") as log:
        receive(first, log, attached)
        if mode == "kill":
            subprocess.run([*argv[:-1], "stop.tin"], check=True)
            receive(first, log)
            expected = -signal.SIGKILL
        else:
            first.sendall("save café猫😀\r".encode())
            receive(first, log, b"STORED")
            if mode == "reconnect":
                first.sendall(b"#daemon detach\r")
                receive(first, log)
            with connect() as second, open("second.wire", "wb") as other:
                receive(second, other, attached)
                if mode == "takeover":
                    receive(first, log)
                second.sendall(b"finish\r")
                receive(second, other)
            expected = 0
    _, status = os.waitpid(3, 0)
    if os.waitstatus_to_exitcode(status) != expected or DAEMON.exists():
        raise RuntimeError(f"unexpected daemon status {status} or stale socket")
    print("PARITY_DONE")


if __name__ == "__main__":
    if os.getpid() != 1:
        sys.exit("daemon peer requires a private PID namespace")
    mode, *command = sys.argv[1:]
    if mode in ("viewer", "timeout"):
        viewer(command, mode == "timeout")
    else:
        lifecycle(command, mode)
