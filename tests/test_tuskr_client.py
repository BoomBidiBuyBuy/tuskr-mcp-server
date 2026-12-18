import asyncio
import os
import threading
import time
from urllib.parse import urljoin

import pytest
import requests

import tuskr_client
from tests.helpers import FakeContext
from tuskr_mcp.tools import list_projects


class TestSend:
    @pytest.fixture(params=[("http://test-url", "abcdef"), (None, "xxx")])
    def mock_envs(self, monkeypatch, request):
        base_url, access_token = request.param

        if base_url:
            monkeypatch.setenv("TUSKR_BASE_URL", base_url)
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "12345")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", access_token)

        expected_base_url = os.environ.get(
            "TUSKR_BASE_URL", tuskr_client.TUSKR_BASE_URL
        )
        expected_base_url = urljoin(expected_base_url, os.environ["TUSKR_TENANT_ID"])

        yield expected_base_url, os.environ.get("TUSKR_ACCESS_TOKEN")

    def test_post(self, mocker, mock_envs):
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.text = "executed"
        mock_response.headers = ""

        expected_base_url, access_token = mock_envs

        mocker.patch("requests.post", return_value=mock_response)

        result = tuskr_client.send(
            "create_report", "some body", tuskr_client.RequestMethod.POST
        )

        assert result == "executed"
        requests.post.assert_called_once_with(
            f"{expected_base_url}/create_report",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={"data": "some body"},
            timeout=tuskr_client.REQUEST_TIMEOUT,
        )

    def test_get(self, mocker, mock_envs):
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.text = "executed"
        mock_response.headers = ""

        expected_base_url, access_token = mock_envs

        mocker.patch("requests.get", return_value=mock_response)

        result = tuskr_client.send(
            "create_report", "some body", tuskr_client.RequestMethod.GET
        )

        assert result == "executed"
        requests.get.assert_called_once_with(
            f"{expected_base_url}/create_report",
            headers={"Authorization": f"Bearer {access_token}"},
            params="some body",
            timeout=tuskr_client.REQUEST_TIMEOUT,
        )


class TestSendMultipart:
    """Cover the attachment path of send()."""

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch):
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.delenv("TUSKR_BASE_URL", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "12345")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "abcdef")

    def test_files_go_out_as_multipart(self, mocker):
        mock_response = mocker.Mock()
        mock_response.text = "executed"
        mocker.patch("requests.post", return_value=mock_response)
        files = [
            ("a.png", b"png-bytes", "image/png"),
            ("b.txt", b"log", "text/plain"),
        ]

        result = tuskr_client.send(
            "test-run-result/bulk",
            {"status": "FAILED"},
            tuskr_client.RequestMethod.POST,
            files=files,
        )

        assert result == "executed"
        expected_url = urljoin(tuskr_client.TUSKR_BASE_URL, "12345")
        requests.post.assert_called_once_with(
            f"{expected_url}/test-run-result/bulk",
            # No Content-Type: requests must generate the multipart boundary.
            headers={"Authorization": "Bearer abcdef"},
            data={"body": '{"data": {"status": "FAILED"}}'},
            files=[("attachment", files[0]), ("attachment", files[1])],
            timeout=tuskr_client.REQUEST_TIMEOUT,
        )

    def test_empty_files_list_uses_the_json_path(self, mocker):
        mock_response = mocker.Mock()
        mock_response.text = "ok"
        mocker.patch("requests.post", return_value=mock_response)

        tuskr_client.send("action", {"a": 1}, tuskr_client.RequestMethod.POST, files=[])

        assert requests.post.call_args[1]["json"] == {"data": {"a": 1}}
        assert "files" not in requests.post.call_args[1]

    def test_files_with_get_raise(self):
        with pytest.raises(ValueError, match="only be sent with a POST"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.GET,
                files=[("a.txt", b"x", "text/plain")],
            )


class TestSendPutAndTopLevel:
    """Cover the PUT method and the keys sent beside `data`."""

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch):
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.delenv("TUSKR_BASE_URL", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "12345")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "abcdef")

    def test_put_sends_the_wrapped_body_with_requests_put(self, mocker):
        mock_response = mocker.Mock()
        mock_response.text = "executed"
        mocker.patch("requests.put", return_value=mock_response)
        mocker.patch("requests.post")

        result = tuskr_client.send(
            "test-run/abc", {"name": "n"}, tuskr_client.RequestMethod.PUT
        )

        assert result == "executed"
        expected_url = urljoin(tuskr_client.TUSKR_BASE_URL, "12345")
        requests.put.assert_called_once_with(
            f"{expected_url}/test-run/abc",
            headers={
                "Authorization": "Bearer abcdef",
                "Content-Type": "application/json",
            },
            json={"data": {"name": "n"}},
            timeout=tuskr_client.REQUEST_TIMEOUT,
        )
        requests.post.assert_not_called()

    def test_top_level_keys_sit_beside_data_on_a_put(self, mocker):
        mocker.patch("requests.put", return_value=mocker.Mock(text="ok"))

        tuskr_client.send(
            "test-run/abc",
            {"name": "n"},
            tuskr_client.RequestMethod.PUT,
            top_level={"id": "abc"},
        )

        assert requests.put.call_args[1]["json"] == {
            "id": "abc",
            "data": {"name": "n"},
        }

    def test_top_level_keys_sit_beside_data_on_a_post(self, mocker):
        mocker.patch("requests.post", return_value=mocker.Mock(text="ok"))

        tuskr_client.send(
            "action",
            {"a": 1},
            tuskr_client.RequestMethod.POST,
            top_level={"id": "abc"},
        )

        assert requests.post.call_args[1]["json"] == {"id": "abc", "data": {"a": 1}}

    def test_post_without_top_level_keeps_its_old_body(self, mocker):
        mocker.patch("requests.post", return_value=mocker.Mock(text="ok"))

        tuskr_client.send("action", {"a": 1}, tuskr_client.RequestMethod.POST)

        assert requests.post.call_args[1]["json"] == {"data": {"a": 1}}

    def test_top_level_with_get_raises(self):
        with pytest.raises(ValueError, match="POST, PUT or DELETE"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.GET,
                top_level={"id": "abc"},
            )

    def test_top_level_with_a_data_key_raises(self):
        with pytest.raises(ValueError, match="'data' key"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.PUT,
                top_level={"data": {}},
            )

    def test_top_level_with_files_raises(self):
        with pytest.raises(ValueError, match="attachments"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.POST,
                files=[("a.txt", b"x", "text/plain")],
                top_level={"id": "abc"},
            )

    def test_files_with_put_raise(self):
        with pytest.raises(ValueError, match="only be sent with a POST"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.PUT,
                files=[("a.txt", b"x", "text/plain")],
            )


class TestSendDelete:
    """Cover the DELETE method, which carries a JSON body like POST and PUT."""

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch):
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.delenv("TUSKR_BASE_URL", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "12345")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "abcdef")

    def test_delete_sends_the_wrapped_body_with_requests_delete(self, mocker):
        mock_response = mocker.Mock()
        mock_response.text = "3"
        mocker.patch("requests.delete", return_value=mock_response)
        mocker.patch("requests.post")
        mocker.patch("requests.get")

        result = tuskr_client.send(
            "test-run/bulk", {"projects": ["p"]}, tuskr_client.RequestMethod.DELETE
        )

        assert result == "3"
        expected_url = urljoin(tuskr_client.TUSKR_BASE_URL, "12345")
        requests.delete.assert_called_once_with(
            f"{expected_url}/test-run/bulk",
            headers={
                "Authorization": "Bearer abcdef",
                "Content-Type": "application/json",
            },
            json={"data": {"projects": ["p"]}},
            timeout=tuskr_client.REQUEST_TIMEOUT,
        )
        requests.post.assert_not_called()
        requests.get.assert_not_called()

    def test_files_with_delete_raise(self):
        with pytest.raises(ValueError, match="only be sent with a POST"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.DELETE,
                files=[("a.txt", b"x", "text/plain")],
            )


class TestTenantIdResolution:
    """Cover TUSKR_TENANT_ID / TUSKR_ACCOUNT_ID precedence and deprecation."""

    def _mock_get(self, mocker, monkeypatch):
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "test-token")
        mock_response = mocker.Mock()
        mock_response.text = "ok"
        mocker.patch("requests.get", return_value=mock_response)

    def test_uses_new_env_var_when_set(self, monkeypatch, mocker):
        """TUSKR_TENANT_ID is honored when set."""
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "tenant-new")
        self._mock_get(mocker, monkeypatch)
        tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)
        url = requests.get.call_args[0][0]
        assert "tenant-new" in url

    def test_falls_back_to_old_env_var_with_warning(self, monkeypatch, mocker):
        """TUSKR_ACCOUNT_ID still works but emits DeprecationWarning."""
        monkeypatch.delenv("TUSKR_TENANT_ID", raising=False)
        monkeypatch.setenv("TUSKR_ACCOUNT_ID", "tenant-old")
        self._mock_get(mocker, monkeypatch)
        with pytest.warns(DeprecationWarning, match="TUSKR_ACCOUNT_ID"):
            tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)
        url = requests.get.call_args[0][0]
        assert "tenant-old" in url

    def test_new_env_var_wins_when_both_set(self, monkeypatch, mocker, recwarn):
        """When both env vars are set, new wins and NO DeprecationWarning is emitted."""
        monkeypatch.setenv("TUSKR_TENANT_ID", "tenant-new")
        monkeypatch.setenv("TUSKR_ACCOUNT_ID", "tenant-old")
        self._mock_get(mocker, monkeypatch)
        tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)
        url = requests.get.call_args[0][0]
        assert "tenant-new" in url
        assert not any(issubclass(w.category, DeprecationWarning) for w in recwarn.list)

    def test_ext_tenant_id_beats_env_vars(self, monkeypatch, mocker):
        """Caller-supplied ext_tenant_id beats env vars (fixes precedence bug)."""
        monkeypatch.setenv("TUSKR_TENANT_ID", "tenant-from-env")
        self._mock_get(mocker, monkeypatch)
        tuskr_client.send(
            "action",
            {},
            tuskr_client.RequestMethod.GET,
            ext_tenant_id="tenant-from-arg",
        )
        url = requests.get.call_args[0][0]
        assert "tenant-from-arg" in url

    def test_ext_account_id_kwarg_still_works_with_warning(self, monkeypatch, mocker):
        """Old ext_account_id kwarg works but warns."""
        monkeypatch.delenv("TUSKR_TENANT_ID", raising=False)
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        self._mock_get(mocker, monkeypatch)
        with pytest.warns(DeprecationWarning, match="ext_account_id"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.GET,
                ext_account_id="tenant-explicit",
            )
        url = requests.get.call_args[0][0]
        assert "tenant-explicit" in url

    def test_raises_when_no_tenant_id_anywhere(self, monkeypatch):
        """Helpful ValueError if neither env var nor argument is provided."""
        monkeypatch.delenv("TUSKR_TENANT_ID", raising=False)
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "test-token")
        with pytest.raises(ValueError, match="tenant ID is not set"):
            tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)


class TestAccessTokenResolution:
    """Cover the access token precedence and the missing-token guard."""

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch, mocker):
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.delenv("TUSKR_BASE_URL", raising=False)
        monkeypatch.setenv("TUSKR_TENANT_ID", "12345")
        mocker.patch("requests.get", return_value=mocker.Mock(text="ok"))

    def _authorization(self):
        return requests.get.call_args[1]["headers"]["Authorization"]

    def test_caller_token_beats_env_token(self, monkeypatch):
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-from-env")

        tuskr_client.send(
            "action",
            {},
            tuskr_client.RequestMethod.GET,
            ext_access_token="token-from-header",
        )

        assert self._authorization() == "Bearer token-from-header"

    def test_env_token_is_the_fallback(self, monkeypatch):
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-from-env")

        tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)

        assert self._authorization() == "Bearer token-from-env"

    def test_missing_token_raises_instead_of_sending_bearer_none(self, monkeypatch):
        monkeypatch.delenv("TUSKR_ACCESS_TOKEN", raising=False)

        with pytest.raises(ValueError, match="access token is not set"):
            tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)

        requests.get.assert_not_called()

    def test_every_request_carries_a_timeout(self, monkeypatch):
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-from-env")

        tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)

        assert requests.get.call_args[1]["timeout"] == tuskr_client.REQUEST_TIMEOUT


class TestTenantIdValidation:
    """The tenant ID becomes a URL path segment, so it is validated in send()."""

    UUID = "3f2b8c1e-9a4d-4e6b-8f10-2c7d5a9e1b34"

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch, mocker):
        monkeypatch.delenv("TUSKR_ACCOUNT_ID", raising=False)
        monkeypatch.delenv("TUSKR_BASE_URL", raising=False)
        monkeypatch.delenv("TUSKR_TENANT_ID", raising=False)
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "abcdef")
        for name in ("get", "post", "put", "delete"):
            mocker.patch(f"requests.{name}", return_value=mocker.Mock(text="ok"))
        mocker.patch("requests.request")

    def _assert_no_request_sent(self):
        for name in ("get", "post", "put", "delete", "request"):
            getattr(requests, name).assert_not_called()

    @pytest.mark.parametrize(
        "tenant_id",
        [
            "//example.com/x",
            "https://example.com/x",
            "../../other",
            "..",
            "",
            "a/b",
            "a?b",
            "a#b",
            "a b",
            "a%2Fb",
            "a\\b",
            "tenant\n",
        ],
    )
    @pytest.mark.parametrize("method", list(tuskr_client.RequestMethod))
    def test_invalid_ext_tenant_id_is_rejected_without_a_request(
        self, tenant_id, method
    ):
        with pytest.raises(ValueError, match="Invalid Tuskr tenant ID"):
            tuskr_client.send("action", {}, method, ext_tenant_id=tenant_id)

        self._assert_no_request_sent()

    def test_invalid_tenant_id_is_rejected_with_attachments(self):
        with pytest.raises(ValueError, match="Invalid Tuskr tenant ID"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.POST,
                ext_tenant_id="//example.com/x",
                files=[("a.txt", b"x", "text/plain")],
            )

        self._assert_no_request_sent()

    @pytest.mark.filterwarnings("ignore::DeprecationWarning")
    @pytest.mark.parametrize("env_name", ["TUSKR_TENANT_ID", "TUSKR_ACCOUNT_ID"])
    def test_invalid_tenant_id_from_the_environment_is_rejected(
        self, monkeypatch, env_name
    ):
        monkeypatch.setenv(env_name, "//example.com/x")

        with pytest.raises(ValueError, match="Invalid Tuskr tenant ID"):
            tuskr_client.send("action", {}, tuskr_client.RequestMethod.GET)

        self._assert_no_request_sent()

    def test_rejected_tenant_id_never_reaches_the_token_check(self, monkeypatch):
        monkeypatch.delenv("TUSKR_ACCESS_TOKEN", raising=False)

        with pytest.raises(ValueError, match="Invalid Tuskr tenant ID"):
            tuskr_client.send(
                "action",
                {},
                tuskr_client.RequestMethod.GET,
                ext_tenant_id="//example.com/x",
            )

    @pytest.mark.parametrize("tenant_id", [UUID, "my-company", "Tenant-42", "12345"])
    def test_valid_tenant_id_is_accepted_and_builds_the_url(self, tenant_id):
        tuskr_client.send(
            "project", {}, tuskr_client.RequestMethod.GET, ext_tenant_id=tenant_id
        )

        requests.get.assert_called_once()
        assert requests.get.call_args[0][0] == (
            f"https://api.tuskr.live/api/tenant/{tenant_id}/project"
        )

    def test_valid_tenant_id_is_accepted_for_a_custom_base_url(self, monkeypatch):
        monkeypatch.setenv("TUSKR_BASE_URL", "http://mock.example.com/api/tenant/")

        tuskr_client.send(
            "project", {}, tuskr_client.RequestMethod.GET, ext_tenant_id=self.UUID
        )

        assert requests.get.call_args[0][0] == (
            f"http://mock.example.com/api/tenant/{self.UUID}/project"
        )

    def test_validate_tenant_id_returns_the_value(self):
        assert tuskr_client.validate_tenant_id(self.UUID) == self.UUID


class TestSendAsync:
    def test_returns_what_send_returns_and_forwards_arguments(self, mocker):
        fake_send = mocker.patch.object(tuskr_client, "send", return_value="body")

        result = asyncio.run(
            tuskr_client.send_async(
                "project",
                {"page": 1},
                tuskr_client.RequestMethod.GET,
                ext_tenant_id="tenant",
                ext_access_token="token",
            )
        )

        assert result == "body"
        fake_send.assert_called_once_with(
            "project",
            {"page": 1},
            tuskr_client.RequestMethod.GET,
            ext_tenant_id="tenant",
            ext_access_token="token",
        )

    def test_propagates_exceptions_from_send(self, mocker):
        mocker.patch.object(tuskr_client, "send", side_effect=ValueError("bad"))

        with pytest.raises(ValueError, match="bad"):
            asyncio.run(
                tuskr_client.send_async("a", {}, tuskr_client.RequestMethod.GET)
            )

    def test_runs_send_off_the_event_loop_thread(self, mocker):
        seen = {}

        def fake_send(*args, **kwargs):
            seen["thread"] = threading.get_ident()
            return "ok"

        mocker.patch.object(tuskr_client, "send", side_effect=fake_send)

        async def run():
            loop_thread = threading.get_ident()
            await tuskr_client.send_async("a", {}, tuskr_client.RequestMethod.GET)
            return loop_thread

        loop_thread = asyncio.run(run())

        assert seen["thread"] != loop_thread

    def test_a_slow_call_does_not_block_a_fast_one(self, mocker):
        finished = []

        def fake_send(action, *args, **kwargs):
            if action == "slow":
                time.sleep(0.5)
            finished.append(action)
            return action

        mocker.patch.object(tuskr_client, "send", side_effect=fake_send)

        async def run():
            method = tuskr_client.RequestMethod.GET
            started = time.monotonic()
            results = await asyncio.gather(
                tuskr_client.send_async("slow", {}, method),
                tuskr_client.send_async("fast", {}, method),
            )
            return results, time.monotonic() - started

        results, elapsed = asyncio.run(run())

        assert results == ["slow", "fast"]
        assert finished == ["fast", "slow"]
        assert elapsed < 0.8

    def test_a_slow_tool_call_does_not_block_another_tool_call(self, env, mocker):
        finished = []

        def fake_send(action, body, method, **kwargs):
            if body.get("filter[name]") == "slow":
                time.sleep(0.5)
            finished.append(body.get("filter[name]"))
            return "{}"

        mocker.patch.object(tuskr_client, "send", side_effect=fake_send)
        fn = getattr(list_projects.list_projects, "fn", list_projects.list_projects)

        async def run():
            started = time.monotonic()
            await asyncio.gather(
                fn(FakeContext(), filter_name="slow"),
                fn(FakeContext(), filter_name="fast"),
            )
            return time.monotonic() - started

        elapsed = asyncio.run(run())

        assert finished == ["fast", "slow"]
        assert elapsed < 0.8
