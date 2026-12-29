"""Start the client and create its test peer inside the same isolated network."""

import os
import socket
import subprocess
import sys


def main():
    # Invoked by unshare -Urn. Hand the parent a socket from this namespace
    # before exec so neither end of the test can reach the host network.
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    with socket.socket(fileno=int(sys.argv[1])) as channel, socket.socket() as peer:
        socket.send_fds(channel, [b"P"], [peer.fileno()])
    os.execv(sys.argv[2], sys.argv[2:])


if __name__ == "__main__":
    main()
