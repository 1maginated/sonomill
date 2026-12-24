"""No test reaches the internet (24 Dec 2026).

Seven Discovery source tests asked coverartarchive.org for a cover on every run, twenty times in all, and three cover tests
downloaded the face model from GitHub. Nobody saw it, because the app does without when a site doesn't answer and the tests
passed either way: slower, and different from day to day.

Looking up any address but this computer's own now fails the test with the address in the message. It is not an Exception on
purpose: the app catches those, which is how this stayed hidden. A test that wants a web answer puts its own in place of the
function that asks. Commands a test starts are not covered. Imported wherever _own_copy is.
"""
import ipaddress
import os
import socket


class ReachedTheInternet(BaseException):
    pass


_real = socket.getaddrinfo
for _v in [v for v in os.environ if v.lower() in ("http_proxy", "https_proxy", "all_proxy")]:
    del os.environ[_v]                               # through a proxy only the proxy's own address is looked up


# The cover tests do without the face model unless you name your own copy: a file that isn't there means "no model, no download".
os.environ.setdefault("SONOMILL_YUNET_MODEL", os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-face-model.onnx"))


def is_here(host):
    """This computer: no address at all, a loopback or "any" address, localhost, or its own name."""
    h = (host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else str(host or "")).strip("[]").lower()
    if h in ("", "localhost", socket.gethostname().lower()):
        return True
    try:
        ip = ipaddress.ip_address(h.split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def _getaddrinfo(host, *args, **kw):
    if not is_here(host):
        raise ReachedTheInternet("a test tried to reach %s: give it a made-up answer instead (tests/_no_network.py)" % host)
    return _real(host, *args, **kw)


socket.getaddrinfo = _getaddrinfo
