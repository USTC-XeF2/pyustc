"""venue_booking 子包的单元测试. 不触网."""

import asyncio
import base64
import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, cast

import httpx
import pytest

import pyustc
from pyustc.venue_booking.core import auth
from pyustc.venue_booking.core.client import USTCSportClient
from pyustc.venue_booking.core.sign import build_sign

# httpx 不支持 socks:// 代理协议(用户机常驻), 测试全程离线, 先清掉代理环境变量
for _key in ("all_proxy", "ALL_PROXY", "http_proxy", "https_proxy"):
    os.environ.pop(_key, None)

HONEYPOT_CODE = 403


def test_sign_known_output() -> None:
    # 由实现离线算出的固定结果, 防止签名算法被无意改动.
    assert build_sign({"a": "1", "b": 2}) == "3a06093e67b9a38bec3ff2194ccce7a4"


def test_sign_skips_none_and_empty() -> None:
    base = build_sign({"a": "1"})
    assert build_sign({"a": "1", "z": None}) == base
    assert build_sign({"a": "1", "e": ""}) == base


def test_sign_bool_serialization() -> None:
    assert build_sign({"f": True}) == build_sign({"f": "true"})


def test_sign_nested_json() -> None:
    assert build_sign({"d": {"x": 1}}) == build_sign({"d": '{"x":1}'})


def _client_with_handler(
    handler: Callable[[httpx.Request], httpx.Response],
) -> USTCSportClient:
    return USTCSportClient("tok", "oid", transport=httpx.MockTransport(handler))


def test_async_get_signs_query() -> None:
    captured_path: str | None = None
    captured_params: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_path, captured_params
        captured_path = request.url.path
        captured_params = dict(request.url.params)
        return httpx.Response(200, json={"code": 0, "data": "ok"})

    async def scenario() -> dict[str, Any]:
        client = _client_with_handler(handler)
        result = await client.get("/sport/index", {"page": 1})
        await client.aclose()
        return result

    result = asyncio.run(scenario())
    assert result["code"] == 0
    assert captured_path == "/api/sport/index"
    params = captured_params
    assert params["sign"]
    expected = build_sign({k: v for k, v in params.items() if k != "sign"})
    assert params["sign"] == expected


def test_async_post_base64_body() -> None:
    captured_body: str | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_body
        captured_body = request.content.decode()
        return httpx.Response(200, json={"code": 0})

    async def scenario() -> dict[str, Any]:
        client = _client_with_handler(handler)
        result = await client.post("/login/cas", {"ticket": "ST-1"})
        await client.aclose()
        return result

    result = asyncio.run(scenario())
    assert result["code"] == 0
    assert captured_body is not None
    payload = cast(dict[str, Any], json.loads(base64.b64decode(captured_body).decode()))
    params = cast(dict[str, Any], payload["all_params"])
    assert params["sign"]
    expected = build_sign({k: v for k, v in params.items() if k != "sign"})
    assert params["sign"] == expected


def test_parse_honeypot() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="honeypot trap")

    async def scenario() -> dict[str, Any]:
        client = _client_with_handler(handler)
        result = await client.get("/sport/index")
        await client.aclose()
        return result

    parsed = asyncio.run(scenario())
    assert parsed["code"] == HONEYPOT_CODE


class _SportLoginClient:
    def __init__(self, cas: dict[str, Any], join: dict[str, Any] | None) -> None:
        self.cas = cas
        self.join = join
        self.token = ""
        self.open_id = ""
        self.closed = False
        self.join_called = False

    async def login_cas(self, ticket: str) -> dict[str, Any]:
        assert ticket == "mock-ticket"
        return self.cas

    async def login_join(
        self, ci: dict[str, Any], pi: dict[str, Any], cp: dict[str, Any]
    ) -> dict[str, Any]:
        self.join_called = True
        assert self.join is not None, "a binding or rejection response must not trigger login_join"
        return self.join

    async def aclose(self) -> None:
        self.closed = True


def _mock_venue_login(
    patch: pytest.MonkeyPatch,
    cas: dict[str, Any],
    join: dict[str, Any] | None = None,
) -> _SportLoginClient:
    class FakeCas:
        async def get_ticket(self, url: str) -> str:
            assert url == "https://sport.ustc.edu.cn/mp/cas"
            return "mock-ticket"

    @asynccontextmanager
    async def login_by_pwd(username: str, password: str) -> AsyncIterator[FakeCas]:
        yield FakeCas()

    client = _SportLoginClient(cas, join)
    patch.setattr(pyustc.CASClient, "login_by_pwd", staticmethod(login_by_pwd))
    patch.setattr(auth, "USTCSportClient", lambda: client)
    return client


@pytest.mark.parametrize(
    ("cas", "join", "message"),
    [
        (
            {"code": 0, "data": {"cas_info": {"bind_token": "private-marker"}, "cas_player": {"open_id": "oid"}}},
            None,
            "微信绑定凭证",
        ),
        ({"code": 0, "data": {}}, None, "未签发登录 token"),
        ({"code": 0, "data": {"token": "   "}}, None, "未签发登录 token"),
        (
            {"code": 0, "data": {"cas_player": {"open_id": "oid"}}},
            {"code": 999, "message": "private-marker"},
            "未签发登录 token",
        ),
        ({"code": 401, "message": "private-marker", "token": "not-valid"}, None, "拒绝登录"),
    ],
)
def test_cas_login_fails_and_closes_without_valid_venue_token(
    monkeypatch: pytest.MonkeyPatch,
    cas: dict[str, Any],
    join: dict[str, Any] | None,
    message: str,
) -> None:
    client = _mock_venue_login(monkeypatch, cas, join)
    with pytest.raises(auth.VenueAuthenticationError, match=message) as result:
        asyncio.run(auth.cas_login("mock-user", "mock-password"))
    assert "private-marker" not in str(result.value)
    assert client.closed


@pytest.mark.parametrize("legacy_join", [False, True])
def test_cas_login_returns_an_open_authenticated_client(
    monkeypatch: pytest.MonkeyPatch, legacy_join: bool
) -> None:
    data: dict[str, Any] = {"cas_player": {"open_id": "oid"}}
    if legacy_join:
        client = _mock_venue_login(
            monkeypatch, {"code": 0, "data": data}, {"code": 0, "data": {"token": "tok"}}
        )
    else:
        client = _mock_venue_login(monkeypatch, {"code": 0, "data": {**data, "token": "tok"}})
    result = asyncio.run(auth.cas_login("mock-user", "mock-password"))
    assert (result.token, result.open_id) == ("tok", "oid")
    assert not client.closed
    assert client.join_called is legacy_join


def test_cas_login_cancellation_closes_unreturned_client(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _mock_venue_login(monkeypatch, {})

    async def cancel(_ticket: str) -> dict[str, Any]:
        raise asyncio.CancelledError

    monkeypatch.setattr(client, "login_cas", cancel)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(auth.cas_login("mock-user", "mock-password"))
    assert client.closed
