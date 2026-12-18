from urllib.parse import unquote

import pytest
import requests

import tuskr_client
from tests.helpers import FakeContext, call_tool
from tuskr_mcp.tools import list_test_suites as module


def _list_suites(ctx, **kwargs):
    return call_tool(module.list_test_suites, ctx, **kwargs)


class TestListTestSuites:
    """Cover the test-suite listing wrapper."""

    def test_project_and_default_page_are_always_sent(self, env, send):
        """A minimal call pins the project, asks for page 1, and sends nothing else."""
        _list_suites(FakeContext(), filter_project="7")

        action, params, method = send.call_args[0]
        assert action == "test-suite"
        assert method == tuskr_client.RequestMethod.GET
        # Exact equality is the point: an unset filter must not reach Tuskr as
        # an empty query parameter.
        assert params == {"page": 1, "filter[project]": "7"}

    def test_page_is_forwarded(self, env, send):
        """Pagination is caller-controlled; the default is not hardcoded."""
        _list_suites(FakeContext(), filter_project="7", page=3)

        assert send.call_args[0][1]["page"] == 3

    def test_name_filter_maps_onto_tuskr_key(self, env, send):
        """filter_name becomes the bracketed filter[name] key."""
        _list_suites(FakeContext(), filter_project="7", filter_name="Checkout")

        params = send.call_args[0][1]
        assert params == {
            "page": 1,
            "filter[project]": "7",
            "filter[name]": "Checkout",
        }

    def test_empty_name_filter_sends_nothing(self, env, send):
        """An empty string carries no more information than an absent filter."""
        _list_suites(FakeContext(), filter_project="7", filter_name="")

        assert send.call_args[0][1] == {"page": 1, "filter[project]": "7"}

    def test_falls_back_to_env_vars_in_stdio_mode(self, env, send):
        """Middleware sets state to None in stdio mode, so env vars are used."""
        _list_suites(
            FakeContext({"ext_tenant_id": None, "ext_access_token": None}),
            filter_project="7",
        )

        kwargs = send.call_args[1]
        assert kwargs["ext_tenant_id"] == "tenant-from-env"
        assert kwargs["ext_access_token"] == "token-from-env"

    def test_header_state_beats_env_vars(self, env, send):
        """Values from HTTP headers take precedence over the environment."""
        _list_suites(
            FakeContext(
                {
                    "ext_tenant_id": "tenant-from-header",
                    "ext_access_token": "token-from-header",
                }
            ),
            filter_project="7",
        )

        kwargs = send.call_args[1]
        assert kwargs["ext_tenant_id"] == "tenant-from-header"
        assert kwargs["ext_access_token"] == "token-from-header"


class TestFilterIds:
    """filter_ids reaches Tuskr as a repeated filter[ids][] query key."""

    ID_A = "11111111-1111-1111-1111-111111111111"
    ID_B = "22222222-2222-2222-2222-222222222222"

    def _query(self, mocker, **kwargs):
        """Call the tool through the real client; return (params, query string)."""
        mocker.patch(
            "requests.get", return_value=mocker.Mock(status_code=200, text="{}")
        )
        _list_suites(FakeContext(), **kwargs)
        params = requests.get.call_args.kwargs["params"]
        prepared = requests.Request("GET", "https://example.test/x", params=params)
        return params, unquote(prepared.prepare().url.split("?", 1)[1])

    def test_single_id_string_becomes_one_item_list(self, env, mocker):
        params, query = self._query(mocker, filter_project="7", filter_ids=self.ID_A)

        assert params["filter[ids][]"] == [self.ID_A]
        assert query.count("filter[ids][]=") == 1
        assert f"filter[ids][]={self.ID_A}" in query

    def test_list_repeats_the_key_without_commas(self, env, mocker):
        params, query = self._query(
            mocker, filter_project="7", filter_ids=[self.ID_A, self.ID_B]
        )

        assert params["filter[ids][]"] == [self.ID_A, self.ID_B]
        assert query.count("filter[ids][]=") == 2
        assert f"filter[ids][]={self.ID_A}" in query
        assert f"filter[ids][]={self.ID_B}" in query
        assert "," not in query

    @pytest.mark.parametrize("empty", [None, "", []])
    def test_absent_or_empty_sends_no_key(self, env, mocker, empty):
        params, query = self._query(mocker, filter_project="7", filter_ids=empty)

        assert "filter[ids][]" not in params
        assert "filter[ids][]" not in query
