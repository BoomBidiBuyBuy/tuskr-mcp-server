import asyncio
import json

import pytest

import tuskr_client
from tests.helpers import FakeContext, call_tool
from tuskr_mcp.tools import get_test_case as module

CASE_UUID = "258deaae-1c2d-4e3f-8a9b-0c1d2e3f4a5b"
PROJECT = "5f409ab2-6622-48e0-8aa6-59a1e7a62e8b"
OTHER_PROJECT = "9a4a9ef9-cd42-48e8-9f84-1fd4ec861184"


def _get_case(**kwargs):
    kwargs.setdefault("project", "project-1")
    return json.loads(call_tool(module.get_test_case, FakeContext(), **kwargs))


def _page(rows, pages=1):
    return json.dumps({"rows": rows, "meta": {"pages": pages}})


def _case(case_id, key, name="Some case", **extra):
    return {
        "id": case_id,
        "key": key,
        "name": name,
        "customFields": {"steps": [{"action": "Open the page"}]},
        "resultHistory": [{"status": "PASSED"}],
        "openIssueIds": ["ISSUE-1"],
        **extra,
    }


class TestLookupByKeyOrName:
    """Exact matching on top of Tuskr's contains-match filters."""

    def test_exact_key_wins_over_contains_matches(self, env, send):
        """C-1 also returns C-10 and C-100; only C-1 itself may be picked."""
        send.return_value = _page(
            [_case("id-10", "C-10"), _case("id-1", "C-1"), _case("id-100", "C-100")]
        )

        assert _get_case(test_case="C-1")["id"] == "id-1"

    def test_key_match_ignores_case(self, env, send):
        send.return_value = _page([_case("id-1", "C-1")])

        assert _get_case(test_case="c-1")["id"] == "id-1"

    def test_match_on_a_later_page_is_found(self, env, send):
        """The exact row can sit on any page of a contains-match result."""
        send.side_effect = [
            _page([_case("id-10", "C-10")], pages=2),
            _page([_case("id-1", "C-1")], pages=2),
        ]

        assert _get_case(test_case="C-1")["id"] == "id-1"
        assert [call[0][1]["page"] for call in send.call_args_list] == [1, 2]

    def test_name_is_used_when_no_key_matches(self, env, send):
        send.side_effect = [
            _page([]),
            _page([_case("id-9", "C-9", name="Login works")]),
        ]

        assert _get_case(test_case="Login works")["id"] == "id-9"
        assert "filter[name]" in send.call_args_list[1][0][1]

    def test_name_is_not_tried_when_a_key_matches(self, env, send):
        send.return_value = _page([_case("id-1", "C-1")])

        _get_case(test_case="C-1")

        send.assert_called_once()

    def test_name_match_is_exact(self, env, send):
        """A contains-only name match is not a match."""
        send.side_effect = [
            _page([]),
            _page([_case("id-9", "C-9", name="Login works for admins")]),
        ]

        with pytest.raises(ValueError, match="No test case"):
            _get_case(test_case="Login works")

    def test_no_match_raises_naming_case_and_project(self, env, send):
        send.return_value = _page([])

        with pytest.raises(ValueError, match="C-404.*project-1"):
            _get_case(test_case="C-404")

    def test_several_matches_raise_and_list_the_ids(self, env, send):
        send.return_value = _page([_case("id-a", "C-1"), _case("id-b", "c-1")])

        with pytest.raises(ValueError, match="id-a, id-b"):
            _get_case(test_case="C-1")

    def test_error_body_is_not_read_as_no_match(self, env, send):
        send.return_value = "Forbidden"

        with pytest.raises(ValueError, match="unexpected response.*Forbidden"):
            _get_case(test_case="C-1")

    def test_json_without_rows_is_not_read_as_no_match(self, env, send):
        send.return_value = json.dumps({"error": "Unauthorized"})

        with pytest.raises(ValueError, match="unexpected response"):
            _get_case(test_case="C-1")

    def test_request_is_scoped_to_the_project(self, env, send):
        send.return_value = _page([_case("id-1", "C-1")])

        _get_case(test_case="C-1", project="project-9")

        send.assert_called_once_with(
            "test-case",
            {"page": 1, "filter[project]": "project-9", "filter[key]": "C-1"},
            tuskr_client.RequestMethod.GET,
            ext_tenant_id="tenant-from-env",
            ext_access_token="token-from-env",
        )


class TestTrimming:
    def test_history_is_dropped_by_default(self, env, send):
        send.return_value = _page([_case("id-1", "C-1")])

        case = _get_case(test_case="C-1")

        assert "resultHistory" not in case
        assert "openIssueIds" not in case

    def test_everything_else_is_kept(self, env, send):
        """Steps live in customFields and must survive the trim."""
        send.return_value = _page([_case("id-1", "C-1", testSuiteId="suite-1")])

        case = _get_case(test_case="C-1")

        assert case == {
            "id": "id-1",
            "key": "C-1",
            "name": "Some case",
            "customFields": {"steps": [{"action": "Open the page"}]},
            "testSuiteId": "suite-1",
        }

    def test_include_history_returns_the_full_case(self, env, send):
        row = _case("id-1", "C-1")
        send.return_value = _page([row])

        assert _get_case(test_case="C-1", include_history=True) == row


class TestLookupById:
    """A UUID is fetched directly: GET test-case/<id> answers with the case."""

    def test_uuid_is_fetched_from_its_own_endpoint(self, env, send):
        send.return_value = json.dumps(_case(CASE_UUID, "C-1", projectId=PROJECT))

        case = _get_case(test_case=CASE_UUID, project=PROJECT)

        send.assert_called_once_with(
            f"test-case/{CASE_UUID}",
            {},
            tuskr_client.RequestMethod.GET,
            ext_tenant_id="tenant-from-env",
            ext_access_token="token-from-env",
        )
        assert case["id"] == CASE_UUID

    def test_uuid_result_is_trimmed_by_default(self, env, send):
        send.return_value = json.dumps(_case(CASE_UUID, "C-1", projectId=PROJECT))

        case = _get_case(test_case=CASE_UUID, project=PROJECT)

        assert "resultHistory" not in case
        assert "openIssueIds" not in case
        assert case["customFields"] == {"steps": [{"action": "Open the page"}]}

    def test_uuid_include_history_returns_the_full_case(self, env, send):
        row = _case(CASE_UUID, "C-1", projectId=PROJECT)
        send.return_value = json.dumps(row)

        assert (
            _get_case(test_case=CASE_UUID, project=PROJECT, include_history=True) == row
        )

    def test_uuid_match_ignores_case(self, env, send):
        send.return_value = json.dumps(_case(CASE_UUID.upper(), "C-1"))

        assert _get_case(test_case=CASE_UUID)["id"] == CASE_UUID.upper()

    def test_case_of_another_project_is_rejected(self, env, send):
        """The endpoint takes no project; the tool must enforce it."""
        send.return_value = json.dumps(_case(CASE_UUID, "C-1", projectId=OTHER_PROJECT))

        with pytest.raises(ValueError, match="does not belong to project"):
            _get_case(test_case=CASE_UUID, project=PROJECT)

    def test_error_body_is_not_read_as_a_case(self, env, send):
        send.return_value = json.dumps({"message": "Test case not found"})

        with pytest.raises(ValueError, match="unexpected response.*not found"):
            _get_case(test_case=CASE_UUID)

    def test_non_json_body_raises(self, env, send):
        send.return_value = "Not Found"

        with pytest.raises(ValueError, match="unexpected response.*Not Found"):
            _get_case(test_case=CASE_UUID)

    def test_a_different_case_is_not_accepted(self, env, send):
        send.return_value = json.dumps(_case("some-other-id", "C-2"))

        with pytest.raises(ValueError, match="unexpected response"):
            _get_case(test_case=CASE_UUID)


class TestPathEscaping:
    """Only UUIDs reach the by-ID path, but the path must not trust that."""

    def test_a_traversal_value_is_encoded(self, env, send):
        send.return_value = json.dumps({"id": "../../project"})

        asyncio.run(module._find_by_id("../../project", "project-1", "t", "a"))

        assert send.call_args[0][0] == "test-case/..%2F..%2Fproject"

    def test_a_dot_segment_is_rejected_before_sending(self, env, send):
        with pytest.raises(ValueError, match="test_case must be an ID"):
            asyncio.run(module._find_by_id("..", "project-1", "t", "a"))

        send.assert_not_called()
