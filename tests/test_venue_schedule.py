"""venue schedule helpers 与 order_detail 的离线单元测试. 不触网."""

import asyncio
import os
from collections.abc import Coroutine
from typing import Any

import httpx
import pytest

from pyustc.venue_booking.core.client import USTCSportClient
from pyustc.venue_booking.personal import profile
from pyustc.venue_booking.venue import query, schedule

for _key in ("all_proxy", "ALL_PROXY", "http_proxy", "https_proxy"):
    os.environ.pop(_key, None)

_DAY_TS = 1798560000  # 2026-12-30 00:00:00 +08:00


def _run(coro: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(coro)


def test_resolve_tag_aliases() -> None:
    assert query.resolve_tag("网球") == "tennis"
    assert query.resolve_tag("网球场") == "tennis"
    assert query.resolve_tag("Tennis") == "tennis"
    assert query.resolve_tag("台球") == "table-tennis"
    assert query.resolve_tag("table-tennis") == "table-tennis"
    assert query.resolve_tag("乒乓球") == "pingpang"
    assert query.resolve_tag("游泳") == "swimming"
    assert query.resolve_tag("冰场") == "ice"
    assert query.resolve_tag("匹克球") == "pickleball"
    for bad in ("场", "", "健身房", "未知项目"):
        with pytest.raises(ValueError):
            query.resolve_tag(bad)


def test_flatten_three_level_block_and_negative_venue_filter() -> None:
    payload = {
        "code": 0,
        "data": {
            "venue_info": {"kind_name": "游泳馆"},
            "venue_list": [{"id": 77, "sn": "1号", "school_part": 63}],
            "time_block_data": [
                {
                    "title": "今天",
                    "day": _DAY_TS,
                    "end_hm": "2000",
                    "block": {
                        "20": {
                            "0": {
                                "77": {
                                    "flag": "normal",
                                    "passed": False,
                                    "percent": 53,
                                    "seat": 1,
                                },
                                "-30": {"flag": "normal", "passed": False},
                            }
                        }
                    },
                }
            ],
        },
    }
    rows = schedule.flatten_availability(payload)
    assert len(rows) == 1
    r = rows[0]
    assert r["date"] == "2026-12-30"
    assert r["time"] == "20:00"
    assert r["period"] == ""
    assert r["venue_id"] == 77
    assert r["court_sn"] == "1号"
    assert r["end_hm"] == "2000"
    assert r["percent"] == 53

    rows_all = schedule.flatten_availability(payload, include_unknown_venues=True)
    assert len(rows_all) == 2
    assert {r["venue_id"] for r in rows_all} == {77, -30}

    summary = schedule.summarize_free_slots(payload)
    assert summary["total_slots"] == 1
    assert summary["summary"] == [
        {
            "date": "2026-12-30",
            "day_label": "今天",
            "free_courts": 1,
            "courts": [
                {
                    "venue_id": 77,
                    "court_sn": "1号",
                    "times": ["20:00"],
                    "free_blocks": 1,
                }
            ],
        }
    ]


def test_flatten_four_level_uses_inner_hour_keys() -> None:
    payload = {
        "data": {
            "venue_list": [{"id": 1, "sn": "1号", "school_part": 10}],
            "time_block_data": [
                {
                    "title": "明天",
                    "day": _DAY_TS + 86400,
                    "block": {
                        "evening": {
                            "6": {
                                "0": {"1": {"flag": "normal", "passed": False}},
                                "15": {"1": {"flag": "passed", "passed": True}},
                            }
                        }
                    },
                }
            ],
        }
    }
    rows = schedule.flatten_availability(payload)
    assert len(rows) == 2
    assert {r["time"] for r in rows} == {"06:00", "06:15"}
    assert all(r["period"] == "evening" for r in rows)
    assert all(r["date"] == "2026-12-31" for r in rows)

    summary = schedule.summarize_free_slots(payload)
    assert summary["summary"][0]["courts"][0]["times"] == ["06:00"]
    assert summary["summary"][0]["courts"][0]["free_blocks"] == 1


def test_venue_auto_dispatch_and_order_detail_routes() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.path}")
        return httpx.Response(200, json={"code": 0, "message": "success", "data": {}})

    transport = httpx.MockTransport(handler)

    async def scenario() -> None:
        async with USTCSportClient(transport=transport) as client:
            await query.venue_auto(client, "羽毛球")
            await query.venue_auto(client, "足球")
            await query.venue_auto(client, "游泳馆")
            await query.venue_auto(client, "游泳", mode="daily")
            await profile.order_detail(client, "ORD12345")

    _run(scenario())
    assert seen == [
        "GET /api/venue/daily/badminton",
        "GET /api/venue/weekly/football",
        "GET /api/venue/swimming",
        "GET /api/venue/daily/swimming",
        "GET /api/order/ORD12345",
    ]
