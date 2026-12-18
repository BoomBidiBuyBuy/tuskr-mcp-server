"""The list_projects tool."""

from fastmcp import Context

import tuskr_client
from tuskr_mcp.helpers import credentials
from tuskr_mcp.server import mcp


@mcp.tool
async def list_projects(
    ctx: Context,
    filter_name: str | None = None,
    filter_status: str | None = None,
    filter_ids: str | list[str] | None = None,
    page: int = 1,
):
    """
    Retrives list of projects based on various filter criteria.

    Args:
        filter_name: to filter projects with name containing the specified value
        filter_status: to filter projects by their status. Two supported values 'active' or 'archived'
        filter_ids: a project ID, or a list of them, to return only those projects.
            Values are project UUIDs, not keys. Sent as a repeated filter[ids][]
            query key. Not in the public Tuskr API docs; observed to work.
            An unknown ID returns zero rows, not an error. It combines with the
            other filters as an AND. Pass a list, not a comma-separated string:
            Tuskr answers a comma string with HTTP 500.
        page: controls number of records in output, every page contains 100 records. Default is 1.
    """
    params = {}

    if filter_name:
        params["filter[name]"] = filter_name
    if filter_status:
        params["filter[status]"] = filter_status
    if filter_ids:
        params["filter[ids][]"] = (
            [filter_ids] if isinstance(filter_ids, str) else list(filter_ids)
        )

    tenant_id, access_token = await credentials.resolve(ctx)

    return await tuskr_client.send_async(
        "project",
        {"page": page, **params},
        tuskr_client.RequestMethod.GET,
        ext_tenant_id=tenant_id,
        ext_access_token=access_token,
    )
