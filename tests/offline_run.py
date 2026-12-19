"""Run filesystem-only regressions without DNS, external sockets or child processes.

Install the audit hook before importing pytest/plugins or project code. This is a
test-process guard, not a production security boundary or operating-system sandbox.
"""

import ipaddress
import sys


def local(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="replace")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(str(host)).is_loopback
    except ValueError:
        return False


def offline(event, args):
    if event == "subprocess.Popen":
        raise PermissionError("Child processes are disabled in this offline regression run")
    if event in {"socket.getaddrinfo", "socket.gethostbyname"} and not local(args[0]):
        raise PermissionError("External DNS is disabled in this offline regression run")
    if event in {"socket.connect", "socket.sendto"}:
        address = args[1]
        if not isinstance(address, tuple) or not local(address[0]):
            raise PermissionError("External network access is disabled in this regression run")


sys.addaudithook(offline)

import pytest  # noqa: E402

raise SystemExit(pytest.main(sys.argv[1:]))
