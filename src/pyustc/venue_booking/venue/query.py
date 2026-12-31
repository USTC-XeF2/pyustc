"""
场馆查询
========
仅包含已确认可用的只读查询接口。
"""

from typing import Any, Literal

from pyustc.venue_booking.core.client import USTCSportClient


async def sport_index(client: USTCSportClient) -> dict[str, Any]:
    """运动项目列表"""
    return await client.get("/sport/index")


async def kind_enum(client: USTCSportClient) -> dict[str, Any]:
    """运动类型枚举"""
    return await client.get("/kind-enum")


async def venue_daily(client: USTCSportClient, kind: str) -> dict[str, Any]:
    """日视图(daily 类型场馆)"""
    return await client.get(f"/venue/daily/{kind}")


async def venue_weekly(client: USTCSportClient, kind: str) -> dict[str, Any]:
    """周视图"""
    return await client.get(f"/venue/weekly/{kind}")


async def venue_info(client: USTCSportClient, kind: str) -> dict[str, Any]:
    """场馆信息(block 类型)"""
    return await client.get(f"/venue/{kind}")


async def venue_warn(client: USTCSportClient, kind: str) -> dict[str, Any]:
    """场馆警告"""
    return await client.get(f"/venue/warn/{kind}")


# 运动项目目录与预约视图模式(实测自 /sport/index 与 /kind-enum 核对).
# 注意:
# - book_mode 由实测排期接口路径结构整理, 服务端 /sport/index 本身不返回该字段.
# - 后端 tag 命名特殊: table-tennis 对应台球, pingpang 对应乒乓球.
# - kind-enum 另有健身房(9) 与新足球(12), 但未作为标准预约入口出现在 /sport/index 中.
SPORT_TAGS: dict[str, dict[str, Any]] = {
    "tennis": {"kind_id": 2, "title": "网球场", "book_mode": "daily"},
    "swimming": {"kind_id": 3, "title": "游泳馆", "book_mode": "block"},
    "badminton": {"kind_id": 5, "title": "羽毛球场", "book_mode": "daily"},
    "football": {"kind_id": 6, "title": "足球场", "book_mode": "weekly"},
    "table-tennis": {"kind_id": 7, "title": "台球", "book_mode": "daily"},
    "pingpang": {"kind_id": 8, "title": "乒乓球", "book_mode": "daily"},
    "ice": {"kind_id": 10, "title": "冰场", "book_mode": "block"},
    "pickleball": {"kind_id": 11, "title": "匹克球", "book_mode": "daily"},
}

_TAG_ALIASES: dict[str, str] = {
    "网球": "tennis",
    "网球场": "tennis",
    "游泳": "swimming",
    "游泳馆": "swimming",
    "羽毛球": "badminton",
    "羽毛球场": "badminton",
    "足球": "football",
    "足球场": "football",
    "台球": "table-tennis",
    "桌球": "table-tennis",
    "乒乓球": "pingpang",
    "冰场": "ice",
    "滑冰": "ice",
    "溜冰": "ice",
    "匹克球": "pickleball",
}


def resolve_tag(tag_or_name: str) -> str:
    """将中文运动项目名或英文 tag 归一化为后端路径使用的英文 tag.

    Args:
        tag_or_name: 英文 tag (如 ``"tennis"``、``"table-tennis"``) 或中文项目名 (如 ``"网球"``、``"台球"``).

    Returns:
        后端路径使用的英文 tag (如 ``"tennis"``、``"table-tennis"``、``"pingpang"``).

    Raises:
        ValueError: 传入无法识别的项目名时抛出, 报错信息中列出可选英文 tag.
    """
    key = tag_or_name.strip()
    if key in SPORT_TAGS:
        return key
    low = key.lower()
    if low in SPORT_TAGS:
        return low
    if key in _TAG_ALIASES:
        return _TAG_ALIASES[key]
    for tag, meta in SPORT_TAGS.items():
        title = str(meta["title"])
        short = title.rstrip("场")
        if key in (title, short, short + "馆", title + "馆"):
            return tag
    raise ValueError(f"未知运动项目 {tag_or_name!r}, 可选英文 tag: {list(SPORT_TAGS)}")


async def venue_auto(
    client: USTCSportClient,
    tag_or_name: str,
    mode: Literal["auto", "daily", "weekly", "block"] = "auto",
) -> dict[str, Any]:
    """按项目模式自动分发排期查询接口, 支持中文项目名.

    Args:
        client: API 客户端.
        tag_or_name: 中文项目名 (如 ``"羽毛球"``、``"台球"``) 或英文 tag (如 ``"badminton"``).
        mode: 排期视图模式, 默认 ``"auto"`` 按 :data:`SPORT_TAGS` 中的 ``book_mode`` 自动选择;
            也可显式指定 ``"daily"`` / ``"weekly"`` / ``"block"``.

    Returns:
        原始查询响应字典 ``{"code": 0, "message": "success", "data": {...}}``,
        可直接传给 ``flatten_availability`` 或 ``summarize_free_slots``.
    """
    tag = resolve_tag(tag_or_name)
    actual_mode = str(SPORT_TAGS[tag]["book_mode"]) if mode == "auto" else mode
    if actual_mode == "weekly":
        return await venue_weekly(client, tag)
    if actual_mode == "block":
        return await venue_info(client, tag)
    return await venue_daily(client, tag)
