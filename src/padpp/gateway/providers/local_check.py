"""A model called "local" must really be on this machine or on this private network.

The policy sends RESTRICTED documents only to the local zone. A typo in a setting, or a name
that leads to a public server, would send them out of the building, so the service refuses to
start instead. Every address the name gives is checked: a name with one private and one public
address could use either.

It lives in providers/ because looking a name up uses the network, and only connectors may.

Limit, said plainly: the name is looked up again when each request is made. A DNS server that
answered "private" now and "public" later would get past this check. The connector does not
follow redirects, so a local server cannot pass the prompt on that way.
"""

import ipaddress
from socket import getaddrinfo
from urllib.parse import urlsplit


class NotLocal(Exception):
    """The address of the local model is not on this machine or a private network. The message
    is fixed words: it never repeats the address."""


def require_local(url: str) -> None:
    """Raises NotLocal unless every address the URL's host gives is a private one."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise NotLocal("the local model's address cannot be read") from None
    if parts.scheme not in ("http", "https") or not host:
        raise NotLocal("the local model's address must start with http:// or https://")
    try:
        addresses = {info[4][0] for info in getaddrinfo(host, parts.port or None)}
    except (OSError, UnicodeError):
        # When unsure, block: a name that cannot be looked up cannot be shown to be local.
        raise NotLocal("the local model's address cannot be looked up") from None
    if not addresses or not all(_is_private(address) for address in addresses):
        raise NotLocal("the local model's address is not on this machine or a private network")


def _is_private(address: str) -> bool:
    # An IPv6 address may end with %zone. Python reads ::ffff:8.8.8.8 as 8.8.8.8 by itself.
    ip = ipaddress.ip_address(address.split("%")[0])
    return ip.is_loopback or ip.is_private or ip.is_link_local
