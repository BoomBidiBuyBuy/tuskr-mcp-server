import asyncio
import json
import os
import re
import warnings
from enum import StrEnum
from urllib.parse import quote, urljoin

import requests

# How much of an error response body an exception message quotes.
_ERROR_BODY_LIMIT = 2000


class TuskrAPIError(Exception):
    """Tuskr answered with an HTTP error status (400 or above).

    Raised by `send` so a failed call cannot pass for a successful one. The
    MCP layer turns it into a tool error that carries this message.
    """

    def __init__(self, status_code: int, body: str):
        self.status_code = status_code
        self.body = body
        super().__init__(
            f"Tuskr API error {status_code}: {str(body)[:_ERROR_BODY_LIMIT]}"
        )


class RequestMethod(StrEnum):
    GET = "get"
    POST = "post"
    PUT = "put"
    DELETE = "delete"


TUSKR_BASE_URL = "https://api.tuskr.live/api/tenant/"

# (connect, read) seconds. The read timeout bounds the wait between bytes, not
# the whole transfer, so a large export still completes while a stalled
# connection fails instead of hanging the tool call forever.
REQUEST_TIMEOUT = (10, 120)

_TENANT_DEPRECATION_MESSAGE = (
    "TUSKR_ACCOUNT_ID is deprecated and will be removed in a future "
    "release; use TUSKR_TENANT_ID instead."
)


_TENANT_ID_PATTERN = re.compile(r"[A-Za-z0-9-]+")


def validate_tenant_id(tenant_id: str) -> str:
    """Return the tenant ID if it is a UUID or a slug, else raise ValueError.

    This is the single check every URL-building path goes through. A tenant ID
    is a path segment, so only letters, digits and hyphens are accepted (which
    covers UUIDs); anything else is rejected before a request is built.
    """
    if not _TENANT_ID_PATTERN.fullmatch(tenant_id):
        raise ValueError(
            "Invalid Tuskr tenant ID: it may only contain letters, digits and hyphens."
        )
    return tenant_id


def _resolve_tenant_id(ext_tenant_id: str | None = None) -> str | None:
    """Return the tenant ID, preferring the new TUSKR_TENANT_ID env var.

    Resolution order:
    1. Explicit ext_tenant_id argument (typically from HTTP header).
    2. TUSKR_TENANT_ID environment variable.
    3. TUSKR_ACCOUNT_ID environment variable (deprecated; warns).
    """
    if ext_tenant_id is not None:
        return ext_tenant_id

    new = os.environ.get("TUSKR_TENANT_ID")
    if new:
        return new

    old = os.environ.get("TUSKR_ACCOUNT_ID")
    if old:
        warnings.warn(
            _TENANT_DEPRECATION_MESSAGE,
            DeprecationWarning,
            stacklevel=2,
        )
        return old

    return None


def send(
    action: str,
    body: dict,
    method: RequestMethod,
    ext_tenant_id: str | None = None,
    ext_access_token: str | None = None,
    *,
    ext_account_id: str | None = None,  # deprecated alias; remove in next major version
    files: list[tuple[str, bytes, str]] | None = None,
    top_level: dict | None = None,
):
    """Sends a request to the Tuskr endpoint.

    `body` is the request payload: the JSON object sent under `data` for POST,
    PUT and DELETE, or the query parameters for GET.

    The access token is taken from `ext_access_token` (typically the caller's
    Bearer header) and falls back to the TUSKR_ACCESS_TOKEN environment
    variable, the same precedence as the tenant ID.

    `files` is a list of (filename, content, mimetype) tuples and is only valid
    for POST. When present the request goes out as multipart/form-data instead
    of JSON.

    `top_level` adds keys next to `data` in the JSON envelope, for endpoints
    that expect a sibling of `data` such as a record `id`. It is only valid for
    the JSON methods (POST, PUT and DELETE) and cannot carry its own `data` key.
    """

    if files and method != RequestMethod.POST:
        raise ValueError("Attachments can only be sent with a POST request.")

    if top_level:
        if method == RequestMethod.GET:
            raise ValueError(
                "top_level can only be sent with a POST, PUT or DELETE request."
            )
        if files:
            raise ValueError("top_level cannot be combined with attachments.")
        if "data" in top_level:
            raise ValueError("top_level cannot contain a 'data' key.")

    if ext_account_id is not None and ext_tenant_id is None:
        warnings.warn(
            "The 'ext_account_id' parameter is deprecated; "
            "use 'ext_tenant_id' instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        ext_tenant_id = ext_account_id

    tenant_id = _resolve_tenant_id(ext_tenant_id)
    if tenant_id is None:
        raise ValueError(
            "Tuskr tenant ID is not set. Provide TUSKR_TENANT_ID via "
            "environment, the Tenant-ID HTTP header, or the "
            "ext_tenant_id argument."
        )

    tenant_id = validate_tenant_id(tenant_id)

    url = urljoin(
        os.environ.get("TUSKR_BASE_URL", TUSKR_BASE_URL),
        quote(tenant_id, safe="") + f"/{action}",
    )

    access_token = ext_access_token or os.environ.get("TUSKR_ACCESS_TOKEN")
    if not access_token:
        raise ValueError(
            "Tuskr access token is not set. Provide TUSKR_ACCESS_TOKEN via "
            "environment, the Authorization: Bearer HTTP header, or the "
            "ext_access_token argument."
        )

    headers = {"Authorization": f"Bearer {access_token}"}

    if files:
        # Attachments use a multipart POST: the same {"data": ...} JSON goes in
        # a `body` form field and each file in an `attachment` field. Leave
        # Content-Type unset so requests generates the multipart boundary.
        response = requests.post(
            url,
            headers=headers,
            data={"body": json.dumps({"data": body})},
            files=[("attachment", file) for file in files],
            timeout=REQUEST_TIMEOUT,
        )
    elif method in (RequestMethod.POST, RequestMethod.PUT, RequestMethod.DELETE):
        # Tuskr's REST API expects POST, PUT and DELETE bodies as JSON wrapped
        # in a top-level "data" key (see https://tuskr.app/kb/latest/api).
        # Setting the Content-Type header and using requests' json= keyword
        # handles both. `top_level` keys sit beside "data", which is where
        # Tuskr wants the record id on a PUT. The requests function is looked
        # up at call time (its name matches the method value) so tests that
        # patch requests.post, requests.put or requests.delete still apply.
        send_json = getattr(requests, method.value)
        response = send_json(
            url,
            headers={**headers, "Content-Type": "application/json"},
            json={**(top_level or {}), "data": body},
            timeout=REQUEST_TIMEOUT,
        )
    else:
        response = requests.get(
            url, headers=headers, params=body, timeout=REQUEST_TIMEOUT
        )

    if response.status_code >= 400:
        raise TuskrAPIError(response.status_code, response.text)

    return response.text


async def send_async(*args, **kwargs):
    """Run `send` in a worker thread so a blocking HTTP call cannot stall the event loop.

    `send` is synchronous (it uses `requests`), so awaiting it directly from an
    async tool would hold up every other session on the loop for the length of
    the request. `send` is looked up in the module at call time, so tests that
    patch `tuskr_client.send` or `requests.get/post/put/delete` still apply.
    """
    return await asyncio.to_thread(send, *args, **kwargs)
