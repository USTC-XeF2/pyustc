"""EAMS 课表页学号提取的离线测试. 不触网."""

from pyustc.eams.client import _parse_student_id

NEW_PAGE_HTML = """
<script>
  var dataId = 123456;
  var studentId = 123456;
  var currentURI = '/for-std/course-table/info/123456';
</script>
"""


def test_reads_student_id_from_new_page():
    assert _parse_student_id(NEW_PAGE_HTML) == 123456


def test_falls_back_to_data_id():
    assert _parse_student_id("<script>var dataId = 123456;</script>") == 123456


def test_falls_back_to_current_uri():
    assert _parse_student_id("<script>var currentURI = '/for-std/course-table/info/123456';</script>") == 123456


def test_prefers_student_id_when_multiple_markers_present():
    html = "<script>var dataId = 111; var studentId = 222;</script>"
    assert _parse_student_id(html) == 222


def test_returns_none_when_page_has_no_student_id():
    assert _parse_student_id("<script>var currentURI = '/home';</script>") is None
    assert _parse_student_id("<script>var studentId = 0;</script>") is None
