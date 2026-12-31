"""场馆排期解析与空闲汇总工具(纯本地计算, 不发起网络请求)."""

import datetime
from typing import Any, cast

_DEFAULT_EXCLUDE_FLAGS: tuple[str, ...] = (
    "passed",
    "closed",
    "locked",
    "disabled",
    "checked",
)
_TZ_CN = datetime.timezone(datetime.timedelta(hours=8))


def _format_hm(hour_key: object, minute_key: object) -> str:
    try:
        return f"{int(str(hour_key)):02d}:{int(str(minute_key)):02d}"
    except ValueError:
        return f"{hour_key}:{minute_key}"


def _walk_leaf_cells(
    node: object, path: list[str]
) -> list[tuple[list[str], dict[str, Any]]]:
    """递归遍历 block 字典, 收集以格子字典(含 ``flag`` 键)结尾的键路径.

    兼容两种服务端层级:
    - 四层 ``{period: {hour: {minute: {venue_id: cell}}}}``
    - 三层 ``{hour: {minute: {venue_id: cell}}}``
    """
    if isinstance(node, dict) and "flag" in node:
        return [(path, cast(dict[str, Any], node))]
    if not isinstance(node, dict):
        return []
    out: list[tuple[list[str], dict[str, Any]]] = []
    for k, v in cast(dict[object, object], node).items():
        out.extend(_walk_leaf_cells(v, [*path, str(k)]))
    return out


def _first_list(data: dict[str, Any], keys: tuple[str, ...]) -> list[object]:
    for k in keys:
        v = data.get(k)
        if isinstance(v, list) and v:
            return cast(list[object], v)
    return []


def flatten_availability(
    payload: dict[str, Any], include_unknown_venues: bool = False
) -> list[dict[str, Any]]:
    """将场馆排期响应拍平为一维格子列表(纯本地函数).

    支持 ``/venue/daily/{kind}``、``/venue/weekly/{kind}``、``/venue/{kind}`` 三种响应.

    Args:
        payload: 场馆查询接口返回的完整响应字典(含 ``data`` 字典).
        include_unknown_venues: 是否保留不在 ``data.venue_list`` 中登记的场地键
            (服务端偶发下发 ``"-30"`` 等负数占位键). 默认 ``False`` 仅返回真实登记的场地.

    Returns:
        格子字典列表, 每项包含:
        - ``date`` (str | None): 按 UTC+8 格式化的日期 ``"YYYY-MM-DD"``
        - ``day_label`` (str): 服务端标签 (``"今天"`` / ``"明天"`` / ``"本周"`` 等)
        - ``day_ts`` (Any): 服务端下发的日期时间戳
        - ``end_hm`` (Any): 场次结束时间字符串 (block 视图提供, 其他视图为 ``None``)
        - ``period`` (str): 服务端外层时段分组名 (可能为 ``""`` 且名称与小时不对应, 展示请用 ``time``)
        - ``time`` (str): 按小时/分钟键计算的真实北京时间 ``"HH:MM"``
        - ``venue_id`` (int | str): 场地数字 ID (非数字字符串原样保留)
        - ``court_sn`` (str): 场地展示编号 (如 ``"1号"``)
        - ``school_part`` (Any): 校区标识
        - ``flag`` (Any): 格子状态 (``normal`` 可约 / ``passed`` 已过 / ``closed`` 闭馆 / ``locked`` 锁定 / ``disabled`` 停用 / ``checked`` 占用)
        - ``passed`` (bool): 服务端是否已过标志
        - ``percent`` (Any): 占用或剩余比例信息 (block 视图提供, 无则 ``None``)
        - ``my_order`` / ``is_mine`` / ``invite_me`` / ``friend`` (bool): 个人关联标记
        - ``seat`` (Any): 座位或位置标识

    Raises:
        ValueError: ``payload`` 中缺少有效 ``data`` 字典时抛出.
    """
    raw_data: object = payload.get("data")
    if not isinstance(raw_data, dict):
        raise ValueError("payload 不是有效的接口响应(缺少 data 字典)")
    data = cast(dict[str, Any], raw_data)

    days = _first_list(data, ("time_block_data", "time_day_data", "time_week_list"))
    venue_map: dict[Any, dict[str, Any]] = {}
    for v in _first_list(data, ("venue_list",)):
        if isinstance(v, dict):
            vm = cast(dict[str, Any], v)
            if "id" in vm:
                venue_map[vm["id"]] = vm

    out: list[dict[str, Any]] = []
    for item in days:
        if not isinstance(item, dict):
            continue
        day_obj = cast(dict[str, Any], item)
        day_ts: Any = day_obj.get("day")
        date_str: str | None = None
        if isinstance(day_ts, (int, float)) and day_ts > 0:
            date_str = datetime.datetime.fromtimestamp(day_ts, _TZ_CN).strftime(
                "%Y-%m-%d"
            )
        label = str(day_obj.get("title") or "")
        end_hm: Any = day_obj.get("end_hm")
        block: object = day_obj.get("block")
        if not isinstance(block, dict):
            continue

        for keys, cell in _walk_leaf_cells(cast(object, block), []):
            if len(keys) < 3:
                continue
            hour_key = keys[-3]
            minute_key = keys[-2]
            vid_str = keys[-1]
            period_label = keys[0] if len(keys) >= 4 else ""
            vid: int | str = int(vid_str) if vid_str.lstrip("-").isdigit() else vid_str
            vinfo = venue_map.get(vid)
            if vinfo is None and not include_unknown_venues:
                continue
            vinfo = vinfo or {}
            out.append(
                {
                    "date": date_str,
                    "day_label": label,
                    "day_ts": day_ts,
                    "end_hm": end_hm,
                    "period": period_label,
                    "time": _format_hm(hour_key, minute_key),
                    "venue_id": vid,
                    "court_sn": vinfo.get("sn", str(vid)),
                    "school_part": vinfo.get("school_part"),
                    "flag": cell.get("flag"),
                    "passed": bool(cell.get("passed")),
                    "percent": cell.get("percent"),
                    "my_order": bool(cell.get("my_order")),
                    "is_mine": bool(cell.get("is_mine")),
                    "invite_me": bool(cell.get("invite_me")),
                    "friend": bool(cell.get("friend")),
                    "seat": cell.get("seat", ""),
                }
            )
    return out


def summarize_free_slots(
    payload: dict[str, Any],
    exclude_flags: tuple[str, ...] = _DEFAULT_EXCLUDE_FLAGS,
) -> dict[str, Any]:
    """按日期汇总当前可预约的空闲场地与时间点(纯本地函数).

    默认仅统计 ``flag == "normal"`` 且未过时段的格子(排除 ``passed``、``closed``、``locked``、``disabled``、``checked``).

    Args:
        payload: 场馆查询接口返回的完整响应字典.
        exclude_flags: 需要排除的非可约状态元组; 想保留锁定格供分析时可传 ``("passed", "closed")``.

    Returns:
        字典包含:
        - ``venue_info`` (dict): 场馆基础信息与预约规则 (``tips``、``limit_per``、``min_block`` 等)
        - ``total_slots`` (int): 拍平后纳入统计的真实场地格子总数
        - ``summary`` (list[dict]): 按日期升序的列表, 每项含 ``date``、``day_label``、
          ``free_courts`` (有至少一个可约格的场地数)、``courts`` (每项含 ``venue_id``、``court_sn``、
          排序后的 ``times`` 列表和空闲格数 ``free_blocks``)
    """
    flat = flatten_availability(payload)
    by_date: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in flat:
        if row["flag"] in exclude_flags or row["passed"]:
            continue
        date_key = row["date"] or ""
        by_date.setdefault((str(date_key), str(row["day_label"])), []).append(row)

    summary: list[dict[str, Any]] = []
    for (date, label), rows in sorted(
        by_date.items(), key=lambda x: (x[0][0], x[0][1])
    ):
        by_court: dict[Any, list[str]] = {}
        court_sn_map: dict[Any, str] = {}
        for r in rows:
            vid = r["venue_id"]
            by_court.setdefault(vid, []).append(str(r["time"]))
            court_sn_map[vid] = str(r["court_sn"])
        courts_info = [
            {
                "venue_id": vid,
                "court_sn": court_sn_map[vid],
                "times": sorted(set(times)),
                "free_blocks": len(set(times)),
            }
            for vid, times in sorted(
                by_court.items(),
                key=lambda item: (not isinstance(item[0], int), item[0]),
            )
        ]
        summary.append(
            {
                "date": date,
                "day_label": label,
                "free_courts": len(courts_info),
                "courts": courts_info,
            }
        )

    raw_data: object = payload.get("data")
    venue_info_val: Any = {}
    if isinstance(raw_data, dict):
        vi = cast(object, cast(dict[str, Any], raw_data).get("venue_info"))
        if isinstance(vi, dict):
            venue_info_val = cast(dict[str, Any], vi)
    return {
        "venue_info": venue_info_val,
        "total_slots": len(flat),
        "summary": summary,
    }
