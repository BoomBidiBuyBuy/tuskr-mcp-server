"""The upsert_test_case tool, and the references merge it needs."""

import json
from typing import Any

from fastmcp import Context

import tuskr_client
from tuskr_mcp import credentials
from tuskr_mcp.server import mcp
from tuskr_mcp.url_path import segment

# How much of an unexpected response body an error message quotes.
_BODY_SNIPPET_LENGTH = 200


def _case_data(raw: str, action: str) -> dict:
    """Return the test case object of a Tuskr test case response.

    Tuskr documents only that the body "contains the test case data", so the
    case is accepted under a `data` key or as the top-level object carrying an
    `id`, the same two shapes get_test_run_timeline accepts for a run.

    `tuskr_client.send` returns the response text whatever the status, and on
    an error Tuskr answers with a message body. Anything that is neither shape
    raises, naming the step, so a failed read can never be mistaken for a case
    with no references.
    """
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        payload = None

    if isinstance(payload, dict):
        if isinstance(payload.get("data"), dict):
            return payload["data"]
        if "id" in payload:
            return payload

    raise ValueError(
        f"Unexpected response from Tuskr while {action}: "
        f"{str(raw)[:_BODY_SNIPPET_LENGTH]}"
    )


def _existing_references(data: dict) -> list[str]:
    """Return the references a case already carries, `[]` when it has none."""
    existing = data.get("references")
    if existing is None:
        return []
    if not isinstance(existing, list) or not all(isinstance(r, str) for r in existing):
        raise ValueError(
            "Tuskr returned `references` in an unexpected shape, so it cannot "
            f"be merged safely: {str(existing)[:_BODY_SNIPPET_LENGTH]}"
        )
    return existing


def merge_references(existing: list[str], new: list[str]) -> list[str]:
    """Append the IDs in `new` that `existing` does not already hold.

    Existing entries keep their order and spelling. IDs are compared ignoring
    case and surrounding whitespace, because Tuskr stores whatever was typed
    and one case can hold `sqa-123` next to `SQA-1026`.
    """
    merged = list(existing)
    seen = {ref.strip().lower() for ref in merged}
    for ref in new:
        ref = ref.strip()
        if ref and ref.lower() not in seen:
            merged.append(ref)
            seen.add(ref.lower())
    return merged


@mcp.tool
async def upsert_test_case(
    ctx: Context,
    project: str,
    test_case_id: str = "",
    external_id: str = "",
    name: str = "",
    test_suite: str = "",
    test_suite_section: str = "",
    description: str = "",
    test_case_type: str = "",
    estimated_time_in_minutes: int | None = None,
    custom_fields: dict[str, Any] | None = None,
    create_missing_suite: bool = False,
    create_missing_section: bool = False,
    references: list[str] | None = None,
):
    """
    Creates a test case or updates an existing one, and returns it.

    This tool can both create new test cases and modify existing ones. Exactly
    one of `test_case_id` or `external_id` must be given:
    - `test_case_id` updates the test case with that ID; the case must already exist.
    - `external_id` updates the case with that external ID in the project, or
      creates a new case carrying that external ID when none exists.

    Only the fields you pass are sent. A field left unset keeps its current
    value on an update, so this tool cannot clear a field to empty. Pass `name`
    when the call may create a case.

    Unlike add_test_case, this endpoint looks the suite and section up by NAME
    only: a suite or section ID is answered with "Test suite <id> does not
    exist". With create_missing_suite or create_missing_section set, an ID
    passed by mistake would instead create a suite or section named after it.
    The test case type accepts an ID or a name.

    References: Tuskr replaces the whole `references` list on every write, so
    this tool never sends the list you pass as it is. It reads the case's
    current references first and sends them with the new IDs appended, which
    means existing references are never overwritten or lost and an ID already
    present is not added twice (compared ignoring case). That costs one extra
    read per call that passes `references`; a call without it makes the same
    single request as before. When the case is found by `external_id`, the case
    is upserted first, its ID is read from the response, and the merged list is
    written with a second upsert (skipped when there is nothing new to add).
    The read and the write are not atomic: another writer changing the same
    case's references between the two can have its change overwritten. A
    reference cannot be removed through this tool.

    Args:
        project: ID, name or external ID of the project
        test_case_id: UUID of an existing test case to update
        external_id: external ID used to find the case to update, or to assign
            to the case being created
        name: name of the test case
        test_suite: name of the test suite (not its ID)
        test_suite_section: name of the section in the suite (not its ID)
        description: description of the test case
        test_case_type: ID or name of the test case type
        estimated_time_in_minutes: estimated execution time, whole minutes,
            at least 1. Tuskr rejects 0 ("Validation min on
            estimatedTimeInMinutes failed"), so 0 is rejected here first
        custom_fields: object of custom field values, keyed by the field's key.
            Keys and value shapes are specific to the tenant and depend on the
            field type. Tuskr's own example uses `stepsWithExpectedResults`,
            a `multi_select` field and a `date` field.
        create_missing_suite: create the test suite when it does not exist
            (Tuskr default: it does not)
        create_missing_section: create the section when it does not exist
            (Tuskr default: it does not)
        references: Jira IDs to add to the case's references, for example
            ["PROJ-123"]. Merged with the existing references, see above.
            Unset, empty or blank entries leave the references untouched
    """
    if not test_case_id and not external_id:
        raise ValueError("Provide either `test_case_id` or `external_id`.")
    if test_case_id and external_id:
        raise ValueError(
            "Provide only one of `test_case_id` or `external_id`, not both."
        )

    if estimated_time_in_minutes is not None and estimated_time_in_minutes < 1:
        raise ValueError(
            "estimated_time_in_minutes must be at least 1; leave it unset to "
            "keep the current estimate."
        )

    body: dict[str, Any] = {"project": project}

    # Only send keys the caller actually set. On an update a blank value sent
    # by mistake could overwrite real data, and Tuskr resolves suite, section
    # and type against existing records, so a blank is a failed lookup rather
    # than a no-op.
    if test_case_id:
        body["id"] = test_case_id
    if external_id:
        body["externalId"] = external_id
    if name:
        body["name"] = name
    if test_suite:
        body["testSuite"] = test_suite
    if test_suite_section:
        body["testSuiteSection"] = test_suite_section
    if description:
        body["description"] = description
    if test_case_type:
        body["testCaseType"] = test_case_type
    if estimated_time_in_minutes is not None:
        body["estimatedTimeInMinutes"] = estimated_time_in_minutes
    if custom_fields:
        body["customFields"] = custom_fields

    options = {}
    if create_missing_suite:
        options["createMissingSuite"] = True
    if create_missing_section:
        options["createMissingSection"] = True
    if options:
        body["options"] = options

    new_references = [ref.strip() for ref in references or [] if ref and ref.strip()]

    tenant_id, access_token = await credentials.resolve(ctx)

    def upsert(upsert_body: dict[str, Any]) -> str:
        return tuskr_client.send(
            "test-case/upsert",
            upsert_body,
            tuskr_client.RequestMethod.POST,
            ext_tenant_id=tenant_id,
            ext_access_token=access_token,
        )

    def read_references(case_id: str) -> list[str]:
        raw = tuskr_client.send(
            f"test-case/{segment(case_id, 'case_id')}",
            {},
            tuskr_client.RequestMethod.GET,
            ext_tenant_id=tenant_id,
            ext_access_token=access_token,
        )
        data = _case_data(raw, f"reading the references of test case {case_id}")
        return _existing_references(data)

    if not new_references:
        return upsert(body)

    if test_case_id:
        existing = read_references(test_case_id)
        body["references"] = merge_references(existing, new_references)
        return upsert(body)

    # Found by external ID: the case's own ID is only known once the upsert has
    # run, and the upsert may have just created it. Write the other fields
    # first, then merge the references into whatever the case now holds.
    first = upsert(body)
    case_id = _case_data(first, "upserting the test case").get("id")
    if not isinstance(case_id, str) or not case_id:
        raise ValueError(
            "Tuskr's upsert response carried no test case ID, so the "
            "references were not written: "
            f"{str(first)[:_BODY_SNIPPET_LENGTH]}"
        )

    existing = read_references(case_id)
    merged = merge_references(existing, new_references)
    if merged == existing:
        return first

    return upsert({"project": project, "id": case_id, "references": merged})
