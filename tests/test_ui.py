"""Tests for pure formatting and badge helpers in dashboard/ui.py."""

from dashboard.ui import badge_html, fmt_date, fmt_duration, fmt_ts


def test_fmt_ts_formats_iso_and_handles_missing():
    assert fmt_ts("2026-12-02T23:24:26+00:00") == "Dec 2, 23:24 UTC"
    assert fmt_ts("2026-12-02T09:05:00Z") == "Dec 2, 09:05 UTC"
    assert fmt_ts(None) == "—"
    assert fmt_ts("not-a-date") == "not-a-date"


def test_fmt_date_formats_iso_and_handles_missing():
    assert fmt_date("2026-12-08") == "Tue, Dec 8"
    assert fmt_date(None) == "—"
    assert fmt_date("invalid") == "invalid"


def test_fmt_duration_formats_ms_and_seconds():
    assert fmt_duration(None) == "—"
    assert fmt_duration(0.4) == "<1 ms"
    assert fmt_duration(330.2) == "330 ms"
    assert fmt_duration(1460) == "1.5 s"


def test_badge_html_escapes_html_and_normalizes_tone():
    out = badge_html("<script>x</script>", "success")
    assert "&lt;script&gt;x&lt;/script&gt;" in out
    assert "fw-badge-success" in out
    assert "fw-badge-neutral" in badge_html("ok", "bogus")
