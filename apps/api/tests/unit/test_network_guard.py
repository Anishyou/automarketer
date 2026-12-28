"""The test suite can't reach the network (NFR-T2): pytest-socket is on, and every provider
interface has a fake."""

import asyncio
import socket

import pytest
from pytest_socket import SocketConnectBlockedError

from tests.helpers import API_ROOT

PUBLIC_IP = "93.184.216.34"


class TestNFR_T2:
    @pytest.mark.filterwarnings("ignore:A test tried to use socket")
    def test_nfr_t2_a_real_connection_fails_the_test(self) -> None:
        with socket.socket() as s, pytest.raises(SocketConnectBlockedError):
            s.connect((PUBLIC_IP, 443))

    @pytest.mark.filterwarnings("ignore:A test tried to use socket")
    async def test_nfr_t2_asyncio_connections_are_blocked_too(self) -> None:
        with pytest.raises(SocketConnectBlockedError):
            await asyncio.open_connection(PUBLIC_IP, 443)

    async def test_nfr_t2_loopback_stays_open_for_the_test_database(self) -> None:
        server = await asyncio.start_server(lambda _r, w: w.close(), "127.0.0.1", 0)
        async with server:
            _, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
            writer.close()

    def test_nfr_t2_every_provider_has_a_fake(self) -> None:
        packages = {p.parent.name for p in (API_ROOT / "app" / "providers").glob("*/__init__.py")}
        faked = {p.parent.name for p in (API_ROOT / "app" / "providers").glob("*/fake.py")}
        # Storage needs none: LocalDiskStorage writes to a temp dir and moto stands in for S3.
        assert packages - faked == {"storage"}
