"""EAMS 课表页学号解析的单元测试. 不触网."""

import asyncio

import httpx

from pyustc.eams.client import EAMSClient

SEMESTER_OPTIONS = """
<select id="semester">
  <option value="460">2026年春季学期</option>
  <option selected="selected" value="461">2026年秋季学期</option>
</select>
"""

COURSE_TABLE_JSON: dict[str, object] = {
    "studentTableVm": {
        "name": "测试",
        "code": "PB00000000",
        "grade": "2025",
        "major": "测试",
        "adminclass": "测试",
        "credits": 0,
        "activities": [],
    }
}


def _run(html: str, *, redirect: bool) -> tuple[str, str]:
    """进入 EAMSClient 并调用 get_course_table，返回 (学号, 当前学期)."""
    requested: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url)
        path = request.url.path
        if path == "/for-std/course-table" and redirect:
            return httpx.Response(
                302, headers={"Location": "/for-std/course-table/info/503287"}
            )
        if path.startswith("/for-std/course-table/semester/"):
            assert path == "/for-std/course-table/semester/461/print-data/503287"
            return httpx.Response(200, json=COURSE_TABLE_JSON)
        return httpx.Response(200, text=html)

    async def scenario() -> tuple[str, str]:
        client = httpx.AsyncClient(
            base_url="https://jw.ustc.edu.cn",
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
        )
        async with EAMSClient([client]) as eams:
            table = await eams.get_course_table()
        path = requested[-1].path
        student_id = path.split("/")[-1]
        semester = path.split("/")[4]
        assert table.courses == []
        return student_id, semester

    return asyncio.run(scenario())


def test_aenter_keeps_redirect_student_id() -> None:
    assert _run(SEMESTER_OPTIONS, redirect=True) == ("503287", "461")


def test_aenter_falls_back_to_var_student_id() -> None:
    html = SEMESTER_OPTIONS + "<script>var studentId = 503287;</script>"
    assert _run(html, redirect=False) == ("503287", "461")


def test_aenter_falls_back_to_current_uri() -> None:
    html = SEMESTER_OPTIONS + (
        "<script>var currentURI = '/for-std/course-table/info/503287';</script>"
    )
    assert _run(html, redirect=False) == ("503287", "461")


def test_aenter_without_student_id_raises() -> None:
    async def scenario() -> None:
        client = httpx.AsyncClient(
            base_url="https://jw.ustc.edu.cn",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text=SEMESTER_OPTIONS)
            ),
        )
        async with EAMSClient([client]):
            pass

    try:
        asyncio.run(scenario())
    except RuntimeError as exc:
        assert "student id" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
