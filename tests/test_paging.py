import json

import pytest

from tuskr_mcp.helpers.paging import read_page


def _body(**fields):
    return json.dumps(fields)


class TestReadPage:
    """The shared check every multi-page walker runs on each page."""

    def test_returns_the_rows_and_the_page_count(self):
        raw = _body(data=[{"a": 1}], meta={"pages": 3})

        assert read_page(raw, 1, "data") == ([{"a": 1}], 3)

    def test_the_rows_key_is_the_one_asked_for(self):
        raw = _body(rows=[{"a": 1}], meta={"pages": 2})

        assert read_page(raw, 1, "rows") == ([{"a": 1}], 2)

    @pytest.mark.parametrize(
        "raw", [_body(data=[]), _body(data=[], meta=None), _body(data=[], meta={})]
    )
    def test_absent_meta_or_pages_means_one_page(self, raw):
        assert read_page(raw, 1, "data") == ([], 1)

    @pytest.mark.parametrize(
        "raw",
        [
            "502 Bad Gateway",
            "",
            None,
            "[]",
            '"text"',
            _body(error="Too many requests"),
            _body(data="not a list"),
            _body(rows=[]),
        ],
    )
    def test_a_page_that_is_not_a_list_page_names_the_page(self, raw):
        with pytest.raises(ValueError, match="page 4"):
            read_page(raw, 4, "data")

    @pytest.mark.parametrize("pages", ["3", 2.5, 0, -1, True, None, [2]])
    def test_a_pages_value_that_is_not_a_positive_int_is_rejected(self, pages):
        with pytest.raises(ValueError, match="meta.pages"):
            read_page(_body(data=[], meta={"pages": pages}), 1, "data")

    def test_a_meta_that_is_not_an_object_is_rejected(self):
        with pytest.raises(ValueError, match="meta is not an object"):
            read_page(_body(data=[], meta=3), 1, "data")

    def test_the_raw_body_is_quoted_and_capped(self):
        raw = "x" * 1000

        with pytest.raises(ValueError) as raised:
            read_page(raw, 2, "data")

        assert "x" * 200 in str(raised.value)
        assert "x" * 201 not in str(raised.value)
