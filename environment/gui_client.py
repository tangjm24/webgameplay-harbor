"""Forward one bounded JSON action to the player's Unix socket."""
import base64
import socket
import sys

with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(20)
    sock.connect("/run/game-gui.sock")
    sock.sendall(base64.b64decode(sys.argv[1], validate=True) + b"\n")
    with sock.makefile("rb") as stream:
        sys.stdout.buffer.write(stream.read())
