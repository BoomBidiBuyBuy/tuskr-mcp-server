"""Reading one page of a multi-page Tuskr list response.

A tool that walks several pages must never summarise only some of them: one
error or rate-limit body partway through (the cloud API allows 10 requests per
second) would otherwise read as a short but complete answer. `read_page` turns
any page that is not a well-formed list page into a ValueError that names the
page, so the caller stops before building a result.
"""

import json

# How much of an unexpected response body an error message quotes.
_BODY_SNIPPET_LENGTH = 200


def _fail(page_number, reason, raw):
    # ValueError, not TypeError: the response is bad, not an argument's type.
    return ValueError(
        f"Could not read page {page_number} of the Tuskr response: {reason}. "
        "No partial result is returned. "
        f"Response: {str(raw)[:_BODY_SNIPPET_LENGTH]}"
    )


def read_page(raw, page_number, rows_key):
    """Return `(rows, pages)` for one page of a Tuskr list response.

    `rows_key` names the list the endpoint puts its rows in: "data" for the
    test-run results endpoints, "rows" for the test-run list. `pages` is
    meta.pages, or 1 when the response carries no meta or no meta.pages.

    Raises ValueError naming `page_number`, with the start of `raw`, when the
    body is not JSON, is not an object, has no `rows_key` list, or carries a
    meta.pages that is not a positive integer.
    """
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise _fail(page_number, "the body is not valid JSON", raw) from None

    if not isinstance(payload, dict):
        raise _fail(page_number, "the body is not a JSON object", raw)

    rows = payload.get(rows_key)
    if not isinstance(rows, list):
        raise _fail(page_number, f"the body has no {rows_key!r} list", raw)

    meta = payload.get("meta")
    if meta is None:
        return rows, 1
    if not isinstance(meta, dict):
        raise _fail(page_number, "meta is not an object", raw)

    pages = meta.get("pages", 1)
    # bool is an int subclass, and True would read as one page.
    if isinstance(pages, bool) or not isinstance(pages, int) or pages < 1:
        raise _fail(
            page_number, f"meta.pages is not a positive integer: {pages!r}", raw
        )
    return rows, pages
