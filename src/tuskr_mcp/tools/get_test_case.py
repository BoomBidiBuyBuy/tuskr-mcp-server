"""The get_test_case tool, and the single-case lookup it needs.

The lookup stays in this module rather than a shared one, as with the trimming
helpers in list_test_cases: a shared module would be a file every future tool
branch has to touch.
"""

import json
import uuid

from fastmcp import Context

import tuskr_client
from tuskr_mcp import credentials
from tuskr_mcp.server import mcp
from tuskr_mcp.url_path import segment

# Fields left out of the case unless the caller asks for the history. Both grow
# without bound: resultHistory gains an entry per execution for the life of the
# case, and openIssueIds gains every ticket key ever linked to it.
_HISTORY_FIELDS = ("resultHistory", "openIssueIds")


def _is_uuid(value):
    try:
        uuid.UUID(value)
    except (AttributeError, ValueError):
        return False
    return True


def _same_id(left, right):
    return isinstance(left, str) and left.casefold() == right.casefold()


def _unexpected(what, raw):
    # ValueError, not TypeError: the response is bad, not an argument's type.
    return ValueError(
        f"Could not look up {what}: unexpected response from Tuskr: {str(raw)[:200]}"
    )


def _parse(raw):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _list_rows(filter_field, value, project, tenant_id, access_token):
    """Return every row of `GET test-case` for one project and one filter.

    `filter[key]` and `filter[name]` are contains-matches, so a single value can
    match many cases over several pages. Every page is walked, because the exact
    match may sit on any of them.
    """
    rows = []
    page = 1
    while True:
        raw = tuskr_client.send(
            "test-case",
            {
                "page": page,
                "filter[project]": project,
                f"filter[{filter_field}]": value,
            },
            tuskr_client.RequestMethod.GET,
            ext_tenant_id=tenant_id,
            ext_access_token=access_token,
        )
        data = _parse(raw)
        if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
            # An error body must not read as "no such case".
            raise _unexpected(f"test case {value!r} in project {project!r}", raw)
        rows.extend(row for row in data["rows"] if isinstance(row, dict))

        meta = data.get("meta")
        pages = meta.get("pages", 1) if isinstance(meta, dict) else 1
        if not isinstance(pages, int) or page >= pages:
            return rows
        page += 1


def _unique(rows, test_case, project):
    """The one row of `rows`, or a ValueError for none or several."""
    by_id = {}
    for row in rows:
        if row.get("id"):
            by_id.setdefault(row["id"], row)

    if len(by_id) > 1:
        raise ValueError(
            f"Several test cases match {test_case!r} in project {project!r}: "
            f"{', '.join(by_id)}. Pass one of these IDs as test_case."
        )
    return next(iter(by_id.values()), None)


def _find_by_key_or_name(test_case, project, tenant_id, access_token):
    wanted = test_case.casefold()
    rows = [
        row
        for row in _list_rows("key", test_case, project, tenant_id, access_token)
        if str(row.get("key", "")).casefold() == wanted
    ]
    if not rows:
        rows = [
            row
            for row in _list_rows("name", test_case, project, tenant_id, access_token)
            if row.get("name") == test_case
        ]

    case = _unique(rows, test_case, project)
    if case is None:
        raise ValueError(
            f"No test case with key or name {test_case!r} in project {project!r}. "
            "Check the project ID: Tuskr answers an unknown project with an "
            "empty list, not an error."
        )
    return case


def _find_by_id(test_case, project, tenant_id, access_token):
    raw = tuskr_client.send(
        f"test-case/{segment(test_case, 'test_case')}",
        {},
        tuskr_client.RequestMethod.GET,
        ext_tenant_id=tenant_id,
        ext_access_token=access_token,
    )
    case = _parse(raw)
    if not isinstance(case, dict) or not _same_id(case.get("id"), test_case):
        # An unknown ID comes back as an error body, never as a case.
        raise _unexpected(f"test case {test_case!r}", raw)

    # The endpoint takes no project, so it would hand back a case of any
    # project in the tenant. Refuse one outside the project the caller named.
    if _is_uuid(project) and not _same_id(case.get("projectId"), project):
        raise ValueError(
            f"Test case {test_case!r} does not belong to project {project!r}."
        )
    return case


@mcp.tool
async def get_test_case(
    ctx: Context,
    project: str,
    test_case: str,
    include_history: bool = False,
):
    """
    Retrieves one test case of a project, with its steps and custom fields.

    Use this to read a single case in full when list_test_cases, which trims its
    rows, does not show enough. Tuskr documents no single-case endpoint for the
    key or name, so those are resolved by listing the project's cases.

    Args:
        project: ID of the project the case belongs to. Required: case keys such
            as C-1 repeat across the projects of one tenant.
        test_case: key (case-insensitive), name (exact) or ID of the test case.
            A key or name is matched exactly inside the project: Tuskr's own
            key and name filters are contains-matches, so C-1 also returns C-10
            to C-19, and the tool keeps only the exact one. A key is tried
            first, then a name. An ID is fetched directly and is rejected if the
            case belongs to a different project. Raises an error when nothing
            matches, or when several cases do (their IDs are listed).
        include_history: if False (default), resultHistory and openIssueIds are
            left out of the returned case. resultHistory gains an entry per
            execution for the life of the case (93% of one 51 KB list row
            measured live), and openIssueIds gains every ticket key ever linked
            to it, so both can push the response past the MCP transport size
            limit. Everything else is kept, including steps and customFields.
            Set it to True for the full object.
    """
    tenant_id, access_token = await credentials.resolve(ctx)

    if _is_uuid(test_case):
        case = _find_by_id(test_case, project, tenant_id, access_token)
    else:
        case = _find_by_key_or_name(test_case, project, tenant_id, access_token)

    if not include_history:
        case = {key: value for key, value in case.items() if key not in _HISTORY_FIELDS}
    return json.dumps(case)
