import json
from urllib.parse import unquote

import pytest
import requests

from tests.helpers import FakeContext, call_tool
from tuskr_mcp.tools import list_test_runs as module


def _run_tool(ctx, **kwargs):
    return call_tool(module.list_test_runs, ctx, **kwargs)


def _user(**overrides):
    """A Tuskr user object shaped like the real API response."""
    user = {
        "id": "9f1c0e2a",
        "fullName": "Test User",
        "email": "qa.lead@example.com",
        "applicationState": "x" * 16209,
        "passwordResetTokenExpiresAt": "2026-08-01T10:00:00Z",
        "jwtTokenInvalidBefore": "2026-07-30T09:00:00Z",
        "lastLoginAt": "2026-08-09T07:14:00Z",
    }
    user.update(overrides)
    return user


class TestTrimAssignee:
    def test_keeps_only_identifying_fields(self):
        assert module.trim_assignee(_user()) == {
            "id": "9f1c0e2a",
            "fullName": "Test User",
            "email": "qa.lead@example.com",
        }

    def test_drops_application_state_and_security_metadata(self):
        trimmed = module.trim_assignee(_user())
        for dropped in (
            "applicationState",
            "passwordResetTokenExpiresAt",
            "jwtTokenInvalidBefore",
            "lastLoginAt",
        ):
            assert dropped not in trimmed

    def test_unassigned_run_stays_none(self):
        assert module.trim_assignee(None) is None

    def test_non_dict_value_passes_through(self):
        assert module.trim_assignee("9f1c0e2a") == "9f1c0e2a"

    def test_missing_fields_are_omitted_not_nulled(self):
        assert module.trim_assignee({"id": "abc"}) == {"id": "abc"}

    def test_trimmed_row_is_orders_of_magnitude_smaller(self):
        raw_size = len(json.dumps(_user()))
        trimmed_size = len(json.dumps(module.trim_assignee(_user())))
        assert raw_size > 16_000
        assert trimmed_size < 300


class TestTrimTestRunRows:
    def test_trims_assignee_on_every_row(self):
        raw = json.dumps(
            {
                "rows": [
                    {"id": "run-1", "assignedTo": _user()},
                    {"id": "run-2", "assignedTo": _user(id="other")},
                ],
                "meta": {"pages": 1},
            }
        )
        data = json.loads(module.trim_test_run_rows(raw))
        assert [row["assignedTo"]["id"] for row in data["rows"]] == [
            "9f1c0e2a",
            "other",
        ]
        assert "applicationState" not in module.trim_test_run_rows(raw)

    def test_leaves_every_other_field_untouched(self):
        row = {
            "id": "run-1",
            "key": "TR-1",
            "name": "Regression",
            "description": "unchanged",
            "customFields": {"a": 1},
            "assignedTo": _user(),
        }
        data = json.loads(module.trim_test_run_rows(json.dumps({"rows": [row]})))
        trimmed = data["rows"][0]
        assert {k: v for k, v in trimmed.items() if k != "assignedTo"} == {
            k: v for k, v in row.items() if k != "assignedTo"
        }

    def test_meta_is_preserved(self):
        raw = json.dumps({"rows": [], "meta": {"pages": 3, "total": 250}})
        assert json.loads(module.trim_test_run_rows(raw))["meta"] == {
            "pages": 3,
            "total": 250,
        }

    def test_unassigned_row_keeps_null_assignee(self):
        raw = json.dumps({"rows": [{"id": "run-1", "assignedTo": None}]})
        assert (
            json.loads(module.trim_test_run_rows(raw))["rows"][0]["assignedTo"] is None
        )

    def test_row_without_assignee_key_is_not_given_one(self):
        raw = json.dumps({"rows": [{"id": "run-1"}]})
        assert "assignedTo" not in json.loads(module.trim_test_run_rows(raw))["rows"][0]

    def test_error_body_passes_through_unchanged(self):
        raw = json.dumps({"errors": [{"code": "NOT_FOUND"}]})
        assert module.trim_test_run_rows(raw) == raw

    def test_non_json_passes_through_unchanged(self):
        assert module.trim_test_run_rows("502 Bad Gateway") == "502 Bad Gateway"


class TestListTestRunsTrimming:
    @pytest.fixture(autouse=True)
    def _creds(self, monkeypatch):
        monkeypatch.setenv("TUSKR_TENANT_ID", "tenant-1")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-1")

    def test_incomplete_rows_carry_trimmed_assignee(self, monkeypatch):
        page = {
            "rows": [
                {
                    "id": "run-1",
                    "key": "TR-1",
                    "name": "Regression",
                    "percentDone": 42,
                    "totalTestCaseCount": 10,
                    "doneTestCaseCount": 4,
                    "assignedTo": _user(),
                    "deadline": "2026-08-20",
                    "status": "ACTIVE",
                },
                {
                    "id": "run-2",
                    "key": "TR-2",
                    "name": "Smoke",
                    "percentDone": 100,
                    "assignedTo": _user(),
                },
            ],
            "meta": {"pages": 1},
        }
        monkeypatch.setattr(
            "tuskr_client.send", lambda *args, **kwargs: json.dumps(page)
        )

        result = json.loads(
            _run_tool(FakeContext(), filter_project="p", filter_incomplete=True)
        )

        assert result["count"] == 1
        row = result["rows"][0]
        assert row["id"] == "run-1"
        assert row["assignedTo"] == {
            "id": "9f1c0e2a",
            "fullName": "Test User",
            "email": "qa.lead@example.com",
        }
        assert "applicationState" not in json.dumps(result)
        assert len(json.dumps(result)) < 500

    def test_default_path_rows_carry_trimmed_assignee(self, monkeypatch):
        page = {
            "rows": [
                {
                    "id": "run-1",
                    "key": "TR-1",
                    "name": "Regression",
                    "percentDone": 100,
                    "assignedTo": _user(),
                }
            ],
            "meta": {"pages": 1, "total": 1},
        }
        monkeypatch.setattr(
            "tuskr_client.send", lambda *args, **kwargs: json.dumps(page)
        )

        raw = _run_tool(FakeContext(), filter_project="p")
        result = json.loads(raw)

        # Completed runs are still returned here, unlike the filter_incomplete
        # path, and meta survives so pagination keeps working.
        assert result["meta"] == {"pages": 1, "total": 1}
        assert result["rows"][0]["assignedTo"] == {
            "id": "9f1c0e2a",
            "fullName": "Test User",
            "email": "qa.lead@example.com",
        }
        assert "applicationState" not in raw
        assert "passwordResetTokenExpiresAt" not in raw


class TestFilterIncompletePartialPages:
    """A bad page partway through must raise, not return a short list."""

    @pytest.fixture(autouse=True)
    def _creds(self, monkeypatch):
        monkeypatch.setenv("TUSKR_TENANT_ID", "tenant-1")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-1")

    @staticmethod
    def _page_one(pages=3):
        return json.dumps(
            {
                "rows": [{"id": "run-1", "key": "TR-1", "percentDone": 10}],
                "meta": {"pages": pages},
            }
        )

    def _walk(self):
        return _run_tool(FakeContext(), filter_project="p", filter_incomplete=True)

    def test_an_error_body_on_a_later_page_is_an_error(self, mocker):
        send = mocker.patch(
            "tuskr_client.send",
            side_effect=[self._page_one(), json.dumps({"error": "Too many requests"})],
        )

        with pytest.raises(ValueError, match="page 2") as raised:
            self._walk()

        assert "Too many requests" in str(raised.value)
        assert send.call_count == 2

    def test_a_non_json_later_page_is_an_error(self, mocker):
        mocker.patch(
            "tuskr_client.send",
            side_effect=[self._page_one(), "502 Bad Gateway"],
        )

        with pytest.raises(ValueError, match="page 2") as raised:
            self._walk()

        assert "502 Bad Gateway" in str(raised.value)

    def test_a_first_page_without_rows_is_an_error_not_an_empty_list(self, mocker):
        mocker.patch(
            "tuskr_client.send",
            return_value=json.dumps({"error": "Too many requests"}),
        )

        with pytest.raises(ValueError, match="page 1"):
            self._walk()

    @pytest.mark.parametrize("pages", ["3", 2.5, 0, -1, True, None])
    def test_a_meta_pages_that_is_not_a_positive_int_is_an_error(self, mocker, pages):
        send = mocker.patch("tuskr_client.send", return_value=self._page_one(pages))

        with pytest.raises(ValueError, match="page 1"):
            self._walk()

        send.assert_called_once()


class TestFilterIds:
    """filter_ids reaches Tuskr as a repeated filter[ids][] query key."""

    ID_A = "11111111-1111-1111-1111-111111111111"
    ID_B = "22222222-2222-2222-2222-222222222222"

    @staticmethod
    def _query(params):
        prepared = requests.Request("GET", "https://example.test/x", params=params)
        return unquote(prepared.prepare().url.split("?", 1)[1])

    def _call(self, mocker, **kwargs):
        mocker.patch(
            "requests.get", return_value=mocker.Mock(status_code=200, text="{}")
        )
        _run_tool(FakeContext(), filter_project="p", **kwargs)
        return requests.get.call_args.kwargs["params"]

    def test_single_id_string_becomes_one_item_list(self, env, mocker):
        params = self._call(mocker, filter_ids=self.ID_A)

        assert params["filter[ids][]"] == [self.ID_A]
        query = self._query(params)
        assert query.count("filter[ids][]=") == 1
        assert f"filter[ids][]={self.ID_A}" in query

    def test_list_repeats_the_key_without_commas(self, env, mocker):
        params = self._call(mocker, filter_ids=[self.ID_A, self.ID_B])

        assert params["filter[ids][]"] == [self.ID_A, self.ID_B]
        query = self._query(params)
        assert query.count("filter[ids][]=") == 2
        assert f"filter[ids][]={self.ID_A}" in query
        assert f"filter[ids][]={self.ID_B}" in query
        assert "," not in query

    @pytest.mark.parametrize("empty", [None, "", []])
    def test_absent_or_empty_sends_no_key(self, env, mocker, empty):
        params = self._call(mocker, filter_ids=empty)

        assert "filter[ids][]" not in params
        assert "filter[ids][]" not in self._query(params)

    def test_combines_with_other_filters(self, env, mocker):
        params = self._call(mocker, filter_ids=self.ID_A, filter_status="active")

        assert params["filter[project]"] == "p"
        assert params["filter[status]"] == "active"
        assert params["filter[ids][]"] == [self.ID_A]

    def test_incomplete_path_sends_filter_ids_on_every_page(self, env, mocker):
        pages = [
            {"rows": [{"id": "r1", "percentDone": 10}], "meta": {"pages": 2}},
            {"rows": [{"id": "r2", "percentDone": 20}], "meta": {"pages": 2}},
        ]
        mocker.patch(
            "requests.get",
            side_effect=[
                mocker.Mock(status_code=200, text=json.dumps(page)) for page in pages
            ],
        )

        result = json.loads(
            _run_tool(
                FakeContext(),
                filter_project="p",
                filter_ids=[self.ID_A, self.ID_B],
                filter_incomplete=True,
            )
        )

        assert result["count"] == 2
        calls = requests.get.call_args_list
        assert [c.kwargs["params"]["page"] for c in calls] == [1, 2]
        for call in calls:
            query = self._query(call.kwargs["params"])
            assert query.count("filter[ids][]=") == 2
            assert "," not in query
