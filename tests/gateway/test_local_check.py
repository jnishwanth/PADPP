"""A model called "local" must really be on this machine or this network. The names are looked
up by a fake DNS, so no test reaches the internet."""

import socket
from contextlib import nullcontext

import pytest

from padpp.gateway.providers import local_check
from padpp.gateway.providers.local_check import NotLocal, require_local

# What the fake DNS knows. A name it does not know cannot be looked up, as on a real network.
NAMES = {
    "localhost": ["127.0.0.1", "::1"],
    "splash.home": ["192.168.1.5"],
    "api.openai.com": ["104.18.33.45"],
    # A name that gives one private address and one public one: which is used is luck.
    "both.example": ["10.0.0.7", "104.18.33.45"],
}


@pytest.fixture
def fake_dns(monkeypatch):
    def lookup(host, port, *args, **kwargs):
        if host in NAMES:
            addresses = NAMES[host]
        else:
            try:
                socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
            except OSError:
                raise socket.gaierror("unknown name") from None
            addresses = [host]  # an address is its own answer, as the real lookup does
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port or 0)) for a in addresses]

    monkeypatch.setattr(local_check, "getaddrinfo", lookup)


@pytest.mark.parametrize(
    "url,ok",
    [
        ("http://127.0.0.1:8000/v1", True),
        ("http://localhost:8000/v1", True),
        ("http://192.168.1.5:8000/v1", True),
        ("http://splash.home:8000/v1", True),
        ("http://[::1]:8000/v1", True),
        ("http://10.1.2.3/v1", True),
        ("https://api.openai.com/v1", False),
        ("http://104.18.33.45/v1", False),
        ("http://both.example/v1", False),
        ("http://[::ffff:104.18.33.45]/v1", False),
        ("http://no-such-name.invalid/v1", False),
        ("ftp://127.0.0.1/v1", False),
        ("127.0.0.1:8000", False),
        ("", False),
    ],
)
def test_local_must_really_be_local(url, ok, fake_dns):
    with nullcontext() if ok else pytest.raises(NotLocal):
        require_local(url)


def test_the_refusal_does_not_repeat_the_address(fake_dns):
    with pytest.raises(NotLocal) as refused:
        require_local("https://api.openai.com/v1")
    assert "openai" not in str(refused.value) and "104" not in str(refused.value)
