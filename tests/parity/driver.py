"""Bounded local process, TCP, and PTY observations for parity scenarios."""

import atexit
from contextlib import ExitStack
from dataclasses import dataclass, field
import errno
import fcntl
from functools import cache
import json
import os
from pathlib import Path, PurePosixPath
import pty
import resource
import selectors
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
import zlib

MAX_OUTPUT = 4 * 1024 * 1024
MAX_FILES = 128
MEMORY = 1024 * 1024 * 1024
ROWS, COLS = 24, 80
MARKER = b"PARITY_DONE"
STREAMS = ("stdout", "stderr", "terminal", "server-to-client", "client-to-server", "terminal-input")


class DriverError(Exception):
    pass


def safe_path(name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"invalid relative fixture path: {name!r}")
    return path


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def fixture_bytes(value):
    """Text defaults to UTF-8. Hex preserves arbitrary bytes across JSON replay."""
    if isinstance(value, str):
        return value.encode()
    if isinstance(value, dict) and value.keys() == {"hex"}:
        return bytes.fromhex(value["hex"])
    raise ValueError("expected text or a single hex field")


def script_text(case, port):
    script = case["script"]
    if port is None:
        return script
    return script.replace("@PORT@", str(port)).replace("@HOST@", case.get("host", "127.0.0.1"))


def snapshot(root):
    """Record names, kinds, permission bits, and file data without following links."""
    manifest, files = {}, {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            if len(manifest) >= MAX_FILES:
                raise DriverError("file count limit exceeded")
            info = path.lstat()
            name = str(path.relative_to(root))
            entry = {"mode": oct(stat.S_IMODE(info.st_mode))}
            manifest[name] = entry
            if stat.S_ISDIR(info.st_mode):
                entry["kind"] = "directory"
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                entry["kind"] = "file"
                if info.st_size > MAX_OUTPUT:
                    raise DriverError(f"file size limit exceeded: {name}")
                files[name] = path.read_bytes()
                if sum(map(len, files.values())) > MAX_OUTPUT:
                    raise DriverError("total file size limit exceeded")
            elif stat.S_ISLNK(info.st_mode):
                entry.update(kind="symlink", target=os.readlink(path))
            else:
                raise DriverError(f"unexpected file type: {name}")
    return manifest, files


def child_setup(tty, sanitized):
    os.setsid()
    if tty is not None:
        fcntl.ioctl(tty, termios.TIOCSCTTY, 0)
    os.umask(0o022)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))
    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    # ASan reserves a large shadow region. Darwin does not support this cap reliably.
    if not sanitized and os.uname().sysname != "Darwin":
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


@dataclass
class Observation:
    streams: dict = field(default_factory=lambda: {name: bytearray() for name in STREAMS})
    files: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)
    checkpoints: dict = field(default_factory=dict)
    protocol: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)
    root: str = ""
    port: int | None = None
    ids: dict = field(default_factory=dict)
    returncode: int | None = None
    error: str | None = None
    timed_out: bool = False
    killed_by_driver: bool = False
    elapsed: float = 0.0

    def views(self):
        return {
            **{name: bytes(data) for name, data in self.streams.items()},
            "process.json": json_bytes({"returncode": self.returncode, "error": self.error,
                                       "timed_out": self.timed_out, "killed_by_driver": self.killed_by_driver}),
            "files.json": json_bytes(self.changes),
            "terminal.json": json_bytes(self.checkpoints),
            "telnet.json": json_bytes(self.protocol),
            **{f"tree/{name}": data for name, data in self.files.items()},
        }


class Driver:
    def __init__(self, selector, observation, timeout):
        self.selector = selector
        self.out = observation
        self.deadline = time.monotonic() + timeout

    def remaining(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("scenario deadline expired")
        return remaining

    def record(self, stream, data):
        buffer = self.out.streams[stream]
        space = MAX_OUTPUT - sum(map(len, self.out.streams.values()))
        buffer.extend(data[:space])
        if len(data) > space:
            raise DriverError("combined byte limit exceeded")

    def pump(self, timeout=None):
        remaining = self.remaining()
        for key, _ in self.selector.select(remaining if timeout is None else min(timeout, remaining)):
            fd, stream = key.fd, key.data
            if stream == "listener":
                return True
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                continue
            except OSError as exc:
                if stream != "terminal" or exc.errno != errno.EIO:
                    raise
                data = b""
            if data:
                self.record(stream, data)
            else:
                self.selector.unregister(fd)
        return False

    def accept(self, listener, process, stream):
        self.selector.register(listener, selectors.EVENT_READ, "listener")
        try:
            while not self.pump(0.05):
                if process.poll() is not None:
                    raise DriverError("process exited before accepting TCP connection")
            peer = listener.accept()[0]
        finally:
            self.selector.unregister(listener)
        peer.setblocking(False)
        peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.selector.register(peer, selectors.EVENT_READ, stream)
        return peer

    def until(self, stream, token, process, start):
        # A repeated acknowledgement must come from a new part of the stream.
        data = self.out.streams[stream]
        while (index := data.find(token, start)) < 0:
            if process.poll() is not None:
                self.pump(0)
                index = data.find(token, start)
                if index < 0:
                    raise DriverError(f"process exited before {stream} checkpoint {token!r}")
                break
            self.pump(0.05)
        return index + len(token)

    def write(self, fd, stream, data):
        while data:
            self.remaining()
            try:
                count = os.write(fd, data)
            except BlockingIOError:
                self.pump(0.02)
                continue
            self.record(stream, data[:count])
            data = data[count:]

    def drain(self, process):
        # The driver retains the PTY slave to inspect termios after exit. Read
        # everything currently queued after wait; the retained fd prevents EOF.
        while process.poll() is None:
            if not self.selector.get_map():
                try:
                    process.wait(timeout=self.remaining())
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError("process did not exit after closing output") from exc
                break
            self.pump(0.05)
        while any(key.data != "terminal" for key in self.selector.get_map().values()):
            self.pump()
        while self.selector.select(0):
            self.pump(0)


def telnet(data):
    """Decode IAC transitions, preserving text offsets and incomplete tails."""
    transitions, text = [], bytearray()
    i = 0
    while i < len(data):
        if data[i] != 255:
            text.append(data[i])
            i += 1
            continue
        start = i
        i += 2
        if i <= len(data):
            command = data[i - 1]
            if command == 255:
                text.append(255)
                continue
            if command in (251, 252, 253, 254):
                i += 1
            elif command == 250:
                i += 1
                while i < len(data):
                    if data[i:i + 2] == b"\xff\xf0":
                        i += 2
                        break
                    i += 2 if data[i:i + 2] == b"\xff\xff" else 1
                else:
                    i = len(data) + 1
        if len(transitions) >= 4096:
            raise DriverError("Telnet transition limit exceeded")
        transitions.append({"text_offset": len(text), "bytes": data[start:i].hex(),
                            "complete": i <= len(data)})
    return {"text": text.hex(), "transitions": transitions}


def wire_view(data, compression):
    if compression == "mccp4":
        from compression import zstd

        marker = bytes.fromhex("fffa58027a737464fff0")
        decoder, error = zstd.ZstdDecompressor(), zstd.ZstdError
    elif compression in ("mccp1", "mccp2"):
        marker = bytes.fromhex("fffa55fff0" if compression == "mccp1" else "fffa56fff0")
        decoder, error = zlib.decompressobj(), zlib.error
    else:
        return telnet(data)
    index = data.find(marker)
    if index < 0:
        return telnet(data)
    start = index + len(marker)
    try:
        decoded = decoder.decompress(data[start:], MAX_OUTPUT + 1)
        if len(decoded) > MAX_OUTPUT or getattr(decoder, "unconsumed_tail", b""):
            raise DriverError("inflated observation exceeds byte limit")
        return {
            "before": telnet(data[:start]), "decoded": telnet(decoded),
            "stream_complete": decoder.eof, "trailing": telnet(decoder.unused_data),
        }
    except error as exc:
        return {"before": telnet(data[:start]), "error": str(exc)}


def terminal_view(data, dimensions):
    import pyte

    rows, columns = ROWS, COLS
    screen = pyte.Screen(columns, rows)
    stream = pyte.ByteStream(screen)
    offset = 0
    for start, rows, columns in dimensions:
        stream.feed(bytes(data[offset:start]))
        screen.resize(lines=rows, columns=columns)
        offset = start
    stream.feed(bytes(data[offset:]))
    return {
        "size": [rows, columns],
        "cursor": [screen.cursor.y, screen.cursor.x, screen.cursor.hidden],
        "modes": sorted(screen.mode),
        "cells": [[screen.buffer[row][col]._asdict() for col in range(columns)]
                  for row in range(rows)],
    }


@cache
def clock_library():
    # Keep the temporary directory alive for the lifetime of this runner.
    directory = tempfile.TemporaryDirectory(prefix="tintin-clock-")
    library = Path(directory.name) / "clock.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-o", library, Path(__file__).with_name("clock.c")],
                   check=True, timeout=30)
    atexit.register(directory.cleanup)
    return str(library)


def clock_environment(case, sanitized):
    libraries = [clock_library()]
    if sanitized:
        # The sanitizer runtime must be first in the loader's search order.
        runtime = subprocess.check_output(["cc", "-print-file-name=libasan.so"], text=True, timeout=5)
        libraries.insert(0, runtime.strip())
    return {"TZ": case["timezone"], "LD_PRELOAD": ":".join(libraries)}


def run_steps(case, driver, process, tty, peer, tty_before):
    dimensions = []
    consumed = {}
    for step in case.get("steps", []):
        action, operand = step
        driver.out.trace.append(step)
        if action == "ready":
            stream, token = operand
            consumed[stream] = driver.until(stream, bytes.fromhex(token), process, consumed.get(stream, 0))
        elif action == "clock" and case["driver"] == "clock":
            os.utime(Path(driver.out.root) / "work/clock", (operand, operand), follow_symlinks=False)
        elif action == "send":
            stream = "client-to-server" if case["driver"] == "port" else "server-to-client"
            driver.write(peer.fileno(), stream, bytes.fromhex(operand))
        elif action == "eof":
            peer.shutdown(socket.SHUT_WR)
        elif action == "type":
            driver.write(tty, "terminal-input", bytes.fromhex(operand))
        elif action == "sigusr":
            process.send_signal({1: signal.SIGUSR1, 2: signal.SIGUSR2}[operand])
        elif action == "resume":
            # Wait for this client to stop. A printed message alone cannot
            # distinguish suspension from a no-op or a wrong signal number.
            while True:
                pid, status = os.waitpid(process.pid, os.WNOHANG | os.WUNTRACED)
                if pid:
                    if not os.WIFSTOPPED(status):
                        process.returncode = os.waitstatus_to_exitcode(status)
                        raise DriverError("client exited before suspension")
                    if os.WSTOPSIG(status) != signal.SIGSTOP:
                        raise DriverError("unexpected stop signal")
                    break
                driver.pump(0.01)
            driver.out.checkpoints["suspended"] = termios.tcgetattr(tty) == tty_before
            process.send_signal(signal.SIGCONT)
        elif action == "resize":
            rows, columns = operand
            driver.pump(0)
            dimensions.append((len(driver.out.streams["terminal"]), rows, columns))
            fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        elif action == "screen":
            name, token = operand
            data = driver.out.streams["terminal"]
            boundary = bytes.fromhex(token)
            end = consumed.get("terminal", 0)
            if not data[:end].endswith(boundary):
                raise DriverError(f"screen {name} does not match the last terminal checkpoint")
            driver.out.checkpoints[name] = terminal_view(data[:end], dimensions)
            driver.out.checkpoints[name]["kernel_size"] = list(struct.unpack(
                "HHHH", fcntl.ioctl(tty, termios.TIOCGWINSZ, bytes(8)))[:2])
            flags = termios.tcgetattr(tty)[3]
            driver.out.checkpoints[name]["tty_echo"] = bool(flags & termios.ECHO)
            driver.out.checkpoints[name]["tty_canonical"] = bool(flags & termios.ICANON)
        else:
            raise ValueError(f"bad step: {step!r}")


DAEMON_NAMESPACE = ["unshare", "-Urpf", "--mount-proc", "--kill-child=KILL"]


def execute(case, binary, *, sanitized=False):
    out = Observation()
    kind = case["driver"]
    clock_env = clock_environment(case, sanitized) if kind == "clock" else {}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tintin-parity-") as temp, ExitStack() as stack:
        out.root = temp
        root = Path(temp)
        home = root / "home"
        home.mkdir()
        work = root / "work"
        work.mkdir()
        for name, value in case.get("files", {}).items():
            path = work / safe_path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(fixture_bytes(value))
        if kind == "clock":
            os.utime(work / "clock", (0, 0))
        selector = stack.enter_context(selectors.DefaultSelector())
        driver = Driver(selector, out, min(15, case.get("timeout", 6)))
        listener = peer = tty = None
        host = case.get("host", "127.0.0.1")
        if kind in ("tcp", "refused"):
            if host not in ("127.0.0.1", "::1"):
                raise ValueError("TCP scenarios require loopback")
            family = socket.AF_INET6 if host == "::1" else socket.AF_INET
            listener = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            listener.bind((host, 0))
            out.port = listener.getsockname()[1]
            if kind == "refused":
                # Keep the port reserved without accepting any connections.
                listener = None
            else:
                listener.listen(2)
                listener.setblocking(False)
        if case.get("script") is not None:
            (work / "case.tin").write_text(script_text(case, out.port), encoding="utf-8")
        before, _ = snapshot(root)
        env = {"HOME": str(home), "PATH": os.defpath, "LC_ALL": "C", "TERM": "xterm",
               "TZ": "UTC", "COLUMNS": str(COLS), "LINES": str(ROWS),
               "TMPDIR": temp, "XDG_CONFIG_HOME": str(home / ".config")}
        env.update(clock_env)
        if sanitized:
            env["ASAN_OPTIONS"] = "detect_leaks=0:abort_on_error=1"
            env["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1"
        tty_before = None
        if kind == "pty":
            tty, slave = pty.openpty()
            stack.callback(os.close, tty)
            stack.callback(os.close, slave)
            tty_before = termios.tcgetattr(slave)
            fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
            os.set_blocking(tty, False)
            selector.register(tty, selectors.EVENT_READ, "terminal")
            io = {"stdin": slave, "stdout": slave, "stderr": slave}
        else:
            slave = None
            io = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        args = ["-G", "-T"] if kind == "pty" else ["-H", "-G", "-T"]
        args += case.get("args", [])
        if case.get("script") is not None:
            args.append("case.tin")
        argv = [str(binary), *args]
        if kind == "daemon":
            env["HOME"] = "."
            argv = [*DAEMON_NAMESPACE, sys.executable, "-I",
                    str(Path(__file__).with_name("daemon_peer.py")), case["mode"], *argv]
        if kind == "chat":
            argv = ["unshare", "-Urn", "sh", str(Path(__file__).with_name("chat_pair.sh")), str(binary)]
            env["PATH"] = os.defpath + ":/usr/sbin:/sbin"
        if kind == "port":
            channel, child = map(stack.enter_context, socket.socketpair())
            io["pass_fds"] = (child.fileno(),)
            argv = ["unshare", "-Urn", sys.executable, "-I", str(Path(__file__).with_name("port_client.py")),
                    str(child.fileno()), *argv]
            env["PATH"] = os.defpath + ":/usr/sbin:/sbin"
        out.ids = {"argv": argv, "environment": env, "host": host}
        if case.get("chat_ping"):
            out.ids["start_us"] = time.time_ns() // 1000
        if case.get("mssp"):
            out.ids["start_second"] = int(time.time())
        process = subprocess.Popen(argv, cwd=work, env=env, **io,
                                   preexec_fn=lambda: child_setup(slave, sanitized))
        try:
            if kind != "pty":
                for name in ("stdout", "stderr"):
                    stream = stack.enter_context(getattr(process, name))
                    os.set_blocking(stream.fileno(), False)
                    selector.register(stream, selectors.EVENT_READ, name)
            if listener is not None:
                peer = stack.enter_context(driver.accept(listener, process, "client-to-server"))
                if case.get("second_session"):
                    out.streams["second-to-server"] = bytearray()
                    stack.enter_context(driver.accept(listener, process, "second-to-server"))
            if kind == "port":
                child.close()
                channel.settimeout(driver.remaining())
                _, fds, _, _ = socket.recv_fds(channel, 1, 1)
                if not fds:
                    raise DriverError("isolated peer socket unavailable")
                peer = stack.enter_context(socket.socket(fileno=fds[0]))
                driver.until("stdout", b"PORT_READY", process, 0)
                peer.settimeout(driver.remaining())
                peer.connect(("127.0.0.1", 4050))
                peer.setblocking(False)
                peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                selector.register(peer, selectors.EVENT_READ, "server-to-client")
            run_steps(case, driver, process, tty, peer, tty_before)
            driver.drain(process)
        except TimeoutError as exc:
            out.timed_out = True
            out.error = str(exc)
        except (DriverError, OSError) as exc:
            out.error = str(exc)
        finally:
            out.killed_by_driver = process.poll() is None
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=2)
            out.returncode = process.returncode
            if out.error:
                driver.deadline = time.monotonic() + 0.2
                try:
                    while selector.select(0):
                        driver.pump(0)
                except (DriverError, OSError, TimeoutError):
                    pass
        if case.get("chat_ping"):
            out.ids["end_us"] = time.time_ns() // 1000
        if case.get("mssp"):
            out.ids["end_second"] = int(time.time())
        if tty_before is not None:
            out.checkpoints["termios_restored"] = tty_before == termios.tcgetattr(slave)
        if kind == "tcp":
            try:
                out.protocol = {
                    "sent": wire_view(out.streams["server-to-client"], case.get("compression")),
                    "received": telnet(out.streams["client-to-server"]),
                }
                if "second-to-server" in out.streams:
                    out.protocol["second"] = telnet(out.streams["second-to-server"])
            except DriverError as exc:
                out.error = str(exc)
        try:
            after, files = snapshot(root)
            for name in sorted(before.keys() | after.keys()):
                # Include unchanged inputs in the final snapshot as well.
                out.changes[name] = {"before": before.get(name), "after": after.get(name)}
            out.files = files
        except DriverError as exc:
            out.error = str(exc)
    out.elapsed = time.monotonic() - started
    return out
