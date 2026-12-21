"""Per-connection Windows routing for public SPbPU downloads."""
import socket
import subprocess
import sys
from urllib.parse import urlsplit

from requests import Session
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection


def physical_interface():
    """Find a physical IPv4 gateway even when a TUN owns more specific routes."""
    if sys.platform != "win32":
        return None
    script = """
        $physical = (Get-NetAdapter -Physical | Where-Object Status -eq Up).ifIndex
        Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' |
            Where-Object { $physical -contains $_.ifIndex } |
            Sort-Object { $_.RouteMetric + $_.InterfaceMetric } |
            Select-Object -First 1 -ExpandProperty ifIndex
    """
    try:
        return int(subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            timeout=10, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
        ))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class DirectAdapter(HTTPAdapter):
    def __init__(self, index):
        self.index = index
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        # Windows IP_UNICAST_IF takes the interface index in network byte order.
        kwargs["socket_options"] = [
            *HTTPConnection.default_socket_options,
            (socket.IPPROTO_IP, getattr(socket, "IP_UNICAST_IF", 31), socket.htonl(self.index)),
        ]
        super().init_poolmanager(*args, **kwargs)


def configure_route(client, url, *, switch=False):
    """Remember the working adapter per origin for the rest of this digest."""
    parsed = urlsplit(url)
    if (sys.platform != "win32" or not isinstance(client, Session)
            or parsed.scheme != "https" or parsed.netloc not in
            ("www.spbstu.ru", "spbstu.ru", "media.spbstu.ru")):
        return False
    prefix = f"https://{parsed.netloc}/"
    previous = client.adapters.get(prefix)
    # Let Windows apply the user's TUN routing rules first. Never replace
    # adapters installed by the caller or start PowerShell on a healthy path.
    if not switch:
        return isinstance(previous, DirectAdapter)
    if isinstance(previous, DirectAdapter):
        client.adapters.pop(prefix).close()
        return False
    if previous is not None:
        return False
    if not hasattr(client, "_digest_interface"):
        client._digest_interface = physical_interface()
    if not client._digest_interface:
        return False
    client.mount(prefix, DirectAdapter(client._digest_interface))
    return True
