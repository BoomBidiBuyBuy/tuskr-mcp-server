"""The add_test_run_results tool."""

from fastmcp import Context

import tuskr_client
from tuskr_mcp.helpers import credentials
from tuskr_mcp.helpers.attachments import load_attachments
from tuskr_mcp.helpers.run_lookup import resolve_test_run
from tuskr_mcp.server import mcp


@mcp.tool
async def add_test_run_results(
    ctx: Context,
    test_run: str,
    status: str,
    test_cases: str | list[str],
    assigned_to: str | None = None,
    comments: str | None = None,
    time_spent_in_minutes: int | None = None,
    custom_fields: dict | None = None,
    attachments: list[str] | None = None,
    project: str | None = None,
):
    """
    Records a result against one or more test cases in a test run.

    Tuskr exposes a single bulk endpoint for results, so one call applies the
    same status to every test case listed. Pass a single test case to record
    one result, or a list to record many in one request. Always prefer one
    call with a list over repeated single calls: Tuskr rate-limits every plan
    at 10 requests/second.

    Args:
        test_run: ID, key or name of the test run. Without `project`, keys and
            names are matched across the whole tenant, not within one project.
            If several projects have a run with the same key or name (for
            example 'R-1'), Tuskr rejects the call with 'Multiple test runs
            found' and records nothing. Pass `project`, or the run's UUID, to
            avoid the ambiguity; list_test_runs returns the UUID for a given
            project.
        status: result status key, e.g. 'PASSED', 'FAILED', 'RETEST'. Status
            keys are configured per tenant, so use the keys defined in your
            own Tuskr account.
        test_cases: a single test case ID, key or name, or a list of them.
            The status is applied to every test case listed.
        assigned_to: ID, name or email of the user. If present, the test cases
            in this test run will be assigned to this user.
        comments: free-text comment stored on every result created by this call
        time_spent_in_minutes: execution time recorded against every result
        custom_fields: JSON object mapping custom field keys to their values
        attachments: up to 2 local file paths (5 MB each), such as screenshots
            or logs. Tuskr attaches every file to the result record of EVERY
            test case in this call; there is no per-case attachment, so
            record cases that need different evidence in separate calls.
            Requires the server to run on the machine that holds the files and
            TUSKR_ATTACHMENT_DIR to be set; relative paths resolve against that
            directory and files outside it are rejected.
        project: ID of the project that contains the test run. When set and
            `test_run` is a key or name, the run is looked up inside this
            project first (exact key, case-insensitive, then exact name) and
            the call fails without recording anything if no run or several
            runs match. A UUID in `test_run` is used as is. Test case keys
            are not affected: they resolve inside the run. Not sent to Tuskr.
    """
    if isinstance(test_cases, str):
        test_cases = [test_cases]

    if not test_cases:
        raise ValueError("test_cases must contain at least one test case")

    body = {
        "testRun": test_run,
        "status": status,
        "testCases": test_cases,
    }

    # Only send optional keys the caller actually set. Tuskr resolves
    # assignedTo against real users, so a blank value is an error, not a no-op.
    if assigned_to:
        body["assignedTo"] = assigned_to
    if comments:
        body["comments"] = comments
    if time_spent_in_minutes is not None:
        body["timeSpentInMinutes"] = time_spent_in_minutes
    if custom_fields:
        body["customFields"] = custom_fields

    # Validate and read the files before touching credentials or the network.
    files = load_attachments(attachments) if attachments else None

    tenant_id, access_token = await credentials.resolve(ctx)

    # Resolve the run inside its project and send the UUID. `project` stays out
    # of the request body: the bulk endpoint does not document it, so a silently
    # ignored field would bring the tenant-wide ambiguity back without an error.
    if project:
        body["testRun"] = await resolve_test_run(
            test_run, project, tenant_id, access_token
        )

    # Only pass `files` when there are attachments, so the plain JSON call keeps
    # exactly the shape it had before attachment support.
    extra = {"files": files} if files else {}

    return await tuskr_client.send_async(
        "test-run-result/bulk",
        body,
        tuskr_client.RequestMethod.POST,
        ext_tenant_id=tenant_id,
        ext_access_token=access_token,
        **extra,
    )
