import json

import pytest

import tuskr_client
from tests.helpers import FakeContext, call_tool
from tuskr_mcp.tools import list_test_run_test_case_ids as module

RUN_ID = "0b6f3c2e-5d1a-4c8e-9f7b-2a4d6e8f0a1c"
PROJECT = "7c1e9a52-3b4d-4f60-8a1b-5d2c9e0f4a37"
CASE_IDS = [
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
]


def _list_ids(ctx, **kwargs):
    return call_tool(module.list_test_run_test_case_ids, ctx, **kwargs)


def _lookup_page(rows):
    return json.dumps({"rows": rows, "meta": {"pages": 1}})


class TestListTestRunTestCaseIds:
    """Cover the test-run test-case ID listing wrapper."""

    def test_uuid_skips_the_lookup(self, env, send):
        _list_ids(FakeContext(), test_run=RUN_ID, project=PROJECT)

        send.assert_called_once()
        action, params, method = send.call_args[0]
        assert action == f"test-run/{RUN_ID}/test-cases"
        assert params == {"projectId": PROJECT}
        assert method == tuskr_client.RequestMethod.GET

    def test_key_is_resolved_inside_the_project(self, env, send):
        send.side_effect = [
            _lookup_page([{"id": RUN_ID, "key": "R-12", "name": "Smoke"}]),
            "{}",
        ]

        _list_ids(FakeContext(), test_run="R-12", project=PROJECT)

        assert send.call_count == 2
        lookup, listing = send.call_args_list
        assert lookup[0][0] == "test-run"
        assert lookup[0][1]["filter[project]"] == PROJECT
        assert listing[0][0] == f"test-run/{RUN_ID}/test-cases"
        assert listing[0][1] == {"projectId": PROJECT}

    def test_name_is_resolved_inside_the_project(self, env, send):
        send.side_effect = [
            _lookup_page([]),  # no key match
            _lookup_page([{"id": RUN_ID, "key": "R-3", "name": "Nightly smoke"}]),
            "{}",
        ]

        _list_ids(FakeContext(), test_run="Nightly smoke", project=PROJECT)

        assert send.call_args_list[1][0][1]["filter[name]"] == "Nightly smoke"
        assert send.call_args[0][0] == f"test-run/{RUN_ID}/test-cases"

    def test_unmatched_lookup_raises_before_the_listing_call(self, env, send):
        send.return_value = _lookup_page([])

        with pytest.raises(ValueError, match="No test run"):
            _list_ids(FakeContext(), test_run="R-404", project=PROJECT)

        actions = [call[0][0] for call in send.call_args_list]
        assert all(not action.endswith("/test-cases") for action in actions)

    def test_success_body_is_returned_unchanged(self, env, send):
        payload = json.dumps(
            {"testRunId": RUN_ID, "count": 2, "testCaseIds": CASE_IDS[::-1]}
        )
        send.return_value = payload

        assert _list_ids(FakeContext(), test_run=RUN_ID, project=PROJECT) == payload

    @pytest.mark.parametrize(
        "message",
        ["Forbidden: no access to this project", "Test run not found"],
    )
    def test_error_body_is_returned_unchanged(self, env, send, message):
        """tuskr_client.send drops the status, so 403/404 text passes through."""
        send.return_value = message

        assert _list_ids(FakeContext(), test_run=RUN_ID, project=PROJECT) == message

    def test_credentials_from_ctx_state_are_forwarded(self, env, send):
        send.side_effect = [
            _lookup_page([{"id": RUN_ID, "key": "R-12", "name": "Smoke"}]),
            "{}",
        ]

        _list_ids(
            FakeContext({"ext_tenant_id": "tenant-h", "ext_access_token": "token-h"}),
            test_run="R-12",
            project=PROJECT,
        )

        for call in send.call_args_list:
            assert call[1]["ext_tenant_id"] == "tenant-h"
            assert call[1]["ext_access_token"] == "token-h"

    def test_falls_back_to_env_vars_in_stdio_mode(self, env, send):
        _list_ids(
            FakeContext({"ext_tenant_id": None, "ext_access_token": None}),
            test_run=RUN_ID,
            project=PROJECT,
        )

        kwargs = send.call_args[1]
        assert kwargs["ext_tenant_id"] == "tenant-from-env"
        assert kwargs["ext_access_token"] == "token-from-env"


class TestPathEscaping:
    """The resolved run ID comes from a Tuskr response and is not trusted."""

    def test_a_traversal_value_is_encoded(self, env, send, mocker):
        mocker.patch.object(module, "resolve_test_run", return_value="../x")

        _list_ids(FakeContext(), test_run="R-1", project=PROJECT)

        assert send.call_args[0][0] == "test-run/..%2Fx/test-cases"

    def test_a_dot_segment_is_rejected_before_sending(self, env, send, mocker):
        mocker.patch.object(module, "resolve_test_run", return_value="..")

        with pytest.raises(ValueError, match="test_run must be an ID"):
            _list_ids(FakeContext(), test_run="R-1", project=PROJECT)

        send.assert_not_called()
