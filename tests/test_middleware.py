"""Unit tests for UserTokenHandler's header extraction.

The end-to-end path, with fastmcp's real Context and HTTP stack, is covered in
test_server_integration.py.
"""

import asyncio
import logging
from types import SimpleNamespace

import pytest
from fastmcp.exceptions import ToolError

from tuskr_mcp.middleware import UserTokenHandler


class _FakeFastMCPContext:
    """Records state writes; set_state is async, as on the real Context."""

    def __init__(self, headers=None):
        if headers is None:
            # Stdio mode: there is no HTTP request to read headers from.
            self.request_context = SimpleNamespace(request=None)
        else:
            self.request_context = SimpleNamespace(
                request=SimpleNamespace(headers=headers)
            )
        self.state = {}

    async def set_state(self, key, value):
        self.state[key] = value


def _apply(headers=None):
    fastmcp_context = _FakeFastMCPContext(headers)
    context = SimpleNamespace(fastmcp_context=fastmcp_context)
    asyncio.run(UserTokenHandler().retrieve_and_apply_token(context))
    return fastmcp_context.state


def test_stdio_mode_sets_both_values_to_none():
    assert _apply() == {"ext_access_token": None, "ext_tenant_id": None}


def test_bearer_token_and_tenant_header_are_stored():
    state = _apply({"Authorization": "Bearer abc", "Tenant-ID": " tenant-1 "})

    assert state == {"ext_access_token": "abc", "ext_tenant_id": "tenant-1"}


def test_http_without_authorization_is_rejected():
    with pytest.raises(ToolError, match="Bearer"):
        _apply({})


def test_http_without_authorization_is_rejected_even_with_a_tenant_header():
    with pytest.raises(ToolError, match="Bearer"):
        _apply({"Tenant-ID": "tenant-1"})


@pytest.mark.parametrize("value", ["Basic abc", "abc", "bearer abc", ""])
def test_http_non_bearer_authorization_is_rejected(value):
    with pytest.raises(ToolError, match="Bearer"):
        _apply({"Authorization": value})


def test_stdio_mode_without_headers_leaves_the_env_fallback_to_resolve():
    state = _apply()

    assert state["ext_access_token"] is None
    assert state["ext_tenant_id"] is None


def test_tenant_id_is_not_logged_above_debug(caplog):
    with caplog.at_level(logging.INFO):
        _apply({"Authorization": "Bearer abc", "Tenant-ID": "tenant-secret-1"})

    assert "tenant-secret-1" not in caplog.text


def test_empty_bearer_token_raises():
    with pytest.raises(ToolError, match="Empty Bearer token"):
        _apply({"Authorization": "Bearer   "})


def test_legacy_account_id_header_is_used_with_a_warning():
    with pytest.warns(DeprecationWarning, match="Account-ID"):
        state = _apply({"Authorization": "Bearer abc", "Account-ID": "tenant-old"})

    assert state["ext_tenant_id"] == "tenant-old"


def test_tenant_id_header_wins_over_account_id(recwarn):
    state = _apply(
        {
            "Authorization": "Bearer abc",
            "Tenant-ID": "tenant-new",
            "Account-ID": "tenant-old",
        }
    )

    assert state["ext_tenant_id"] == "tenant-new"
    assert not any(issubclass(w.category, DeprecationWarning) for w in recwarn.list)


def test_bearer_token_is_never_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        state = _apply({"Authorization": "Bearer secret-token"})

    assert state["ext_access_token"] == "secret-token"
    assert "secret-token" not in caplog.text
