"""Fire-and-forget event publisher for the live dashboard.

The logger and the calibrate tool are the only things that touch the radio. They call pub({...}) to
send small JSON events to the dashboard over a local Unix datagram socket. If the dashboard is not
running, or is slow, events are silently dropped: publishing can never slow down or break logging.
"""
import json
import os
import socket
import time

PATH = os.environ.get("ECL_SOCK", "/run/ecl/events.sock")
_sock = None
_retry_at = 0.0


def pub(event):
    global _sock, _retry_at
    now = time.time()
    if now < _retry_at:
        return
    try:
        if _sock is None:
            _sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            _sock.setblocking(False)
        _sock.sendto(json.dumps(event, separators=(",", ":")).encode(), PATH)
    except BlockingIOError:
        pass  # dashboard busy: drop this event
    except OSError:
        _retry_at = now + 2.0  # dashboard not running: do not retry on every chunk
