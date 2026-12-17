import pytest

from tuskr_mcp.helpers.url_path import segment


class TestSegment:
    """Cover the shared path-segment encoder every ID-in-path tool uses."""

    def test_a_uuid_passes_through_unchanged(self):
        value = "0b6f3c2e-5d1a-4c8e-9f7b-2a4d6e8f0a1c"

        assert segment(value, "test_run") == value

    def test_slashes_are_encoded_so_traversal_stays_one_segment(self):
        assert segment("../../project", "test_run") == "..%2F..%2Fproject"

    def test_reserved_characters_are_encoded(self):
        assert segment("a?b#c d", "test_run") == "a%3Fb%23c%20d"

    @pytest.mark.parametrize("value", ["", ".", ".."])
    def test_empty_and_dot_segments_are_rejected(self, value):
        with pytest.raises(ValueError, match="test_run must be an ID"):
            segment(value, "test_run")
