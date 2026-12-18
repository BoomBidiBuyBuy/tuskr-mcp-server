"""The list_test_run_test_case_ids tool."""

from fastmcp import Context

import tuskr_client
from tuskr_mcp.helpers import credentials
from tuskr_mcp.helpers.run_lookup import resolve_test_run
from tuskr_mcp.helpers.url_path import segment
from tuskr_mcp.server import mcp


@mcp.tool
async def list_test_run_test_case_ids(
    ctx: Context,
    test_run: str,
    project: str,
):
    """
    Lists the IDs of every test case in a test run, in one call.

    Returns Tuskr's body unchanged: {"testRunId": ..., "count": N,
    "testCaseIds": [...]}. There is no paging, and the order of the IDs is not
    guaranteed, so sort them yourself if you need a stable order. This is far
    lighter than get_test_run_results when only the membership is needed.

    projectId is required by Tuskr, so `project` is required here. It is also
    used to resolve a run key or name inside that project.

    Errors are not raised: Tuskr's error body is returned as is. A 403 means
    the token's user cannot read the project, and a 404 means the run is not
    in that project (observed as the plain text "No matching Test Run found:
    <id>"). A run key or name that matches no run (or several runs)
    raises ValueError before any test-cases request is made.

    The returned testCaseIds can be passed directly to update_test_run as
    test_cases, together with test_case_inclusion_type "SPECIFIC".

    Args:
        test_run: The run's ID (UUID), key (such as "R-12", case-insensitive)
            or exact name, looked up inside `project`.
        project: ID (UUID) of the project the run belongs to.
    """
    tenant_id, access_token = await credentials.resolve(ctx)

    test_run_id = await resolve_test_run(test_run, project, tenant_id, access_token)

    return await tuskr_client.send_async(
        f"test-run/{segment(test_run_id, 'test_run')}/test-cases",
        {"projectId": project},
        tuskr_client.RequestMethod.GET,
        ext_tenant_id=tenant_id,
        ext_access_token=access_token,
    )
