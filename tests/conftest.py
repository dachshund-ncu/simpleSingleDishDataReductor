import socket

import pytest
from astropy.utils import data, iers


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail on network access, including calls outside Astropy."""
    def blocked(*args, **kwargs):
        pytest.fail("Tests must use local data. Network access was attempted.")

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    with data.conf.set_temp("allow_internet", False), iers.conf.set_temp("auto_download", False):
        yield
