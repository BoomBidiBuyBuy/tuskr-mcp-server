import json

import pytest

import tuskr_client
from tests.helpers import FakeContext, call_tool
from tuskr_mcp.tools import upsert_test_case as module


def _upsert(ctx, **kwargs):
    return call_tool(module.upsert_test_case, ctx, **kwargs)


def _case(references, case_id="uuid-1"):
    """A Tuskr test case response carrying the given references."""
    return json.dumps({"data": {"id": case_id, "references": references}})


class TestUpsertTestCase:
    """Cover the create-or-update test-case wrapper."""

    def test_external_id_body_is_sent(self, env, send):
        _upsert(FakeContext(), project="Sandbox", external_id="ext-1")

        action, body, method = send.call_args[0]
        assert action == "test-case/upsert"
        assert method == tuskr_client.RequestMethod.POST
        assert body == {"project": "Sandbox", "externalId": "ext-1"}

    def test_test_case_id_body_is_sent(self, env, send):
        _upsert(FakeContext(), project="Sandbox", test_case_id="uuid-1")

        assert send.call_args[0][1] == {"project": "Sandbox", "id": "uuid-1"}

    def test_neither_identifier_is_rejected_before_sending(self, env, send):
        with pytest.raises(ValueError, match="either"):
            _upsert(FakeContext(), project="Sandbox", name="Login works")

        send.assert_not_called()

    def test_both_identifiers_are_rejected_before_sending(self, env, send):
        with pytest.raises(ValueError, match="only one"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                test_case_id="uuid-1",
                external_id="ext-1",
            )

        send.assert_not_called()

    def test_unset_optional_fields_are_omitted(self, env, send):
        """A blank sent on an update could overwrite real data.

        Only the keys the caller set may reach the request body.
        """
        _upsert(FakeContext(), project="Sandbox", external_id="ext-1")

        assert set(send.call_args[0][1]) == {"project", "externalId"}

    def test_blank_optional_fields_are_not_forwarded(self, env, send):
        """Explicitly blank arguments are treated the same as unset ones."""
        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            name="",
            test_suite="",
            test_suite_section="",
            description="",
            test_case_type="",
            estimated_time_in_minutes=None,
            custom_fields={},
            create_missing_suite=False,
            create_missing_section=False,
        )

        assert set(send.call_args[0][1]) == {"project", "externalId"}

    def test_optional_fields_are_forwarded_when_set(self, env, send):
        """Every optional parameter maps onto its documented Tuskr key."""
        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            name="Login works",
            test_suite="Smoke",
            test_suite_section="Auth",
            description="User can sign in",
            test_case_type="Functional",
            estimated_time_in_minutes=5,
            custom_fields={"is_automated": True},
        )

        assert send.call_args[0][1] == {
            "project": "Sandbox",
            "externalId": "ext-1",
            "name": "Login works",
            "testSuite": "Smoke",
            "testSuiteSection": "Auth",
            "description": "User can sign in",
            "testCaseType": "Functional",
            "estimatedTimeInMinutes": 5,
            "customFields": {"is_automated": True},
        }

    def test_zero_minute_estimate_is_rejected_before_any_request(self, env, send):
        """Tuskr answers 0 with a validation error, so 0 never reaches it."""
        with pytest.raises(ValueError, match="at least 1"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                external_id="ext-1",
                estimated_time_in_minutes=0,
            )

        send.assert_not_called()

    def test_one_minute_estimate_is_forwarded(self, env, send):
        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            estimated_time_in_minutes=1,
        )

        assert send.call_args[0][1]["estimatedTimeInMinutes"] == 1

    def test_custom_fields_are_passed_through_unchanged(self, env, send):
        """Custom-field keys and value shapes are tenant specific."""
        fields = {
            "stepsWithExpectedResults": [{"step": "Open page", "expected": "Loads"}],
            "multi_select": ["a", "b"],
            "date": "2026-10-07",
        }

        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            custom_fields=fields,
        )

        assert send.call_args[0][1]["customFields"] == fields

    def test_options_are_omitted_by_default(self, env, send):
        _upsert(FakeContext(), project="Sandbox", external_id="ext-1")

        assert "options" not in send.call_args[0][1]

    def test_only_enabled_options_are_sent(self, env, send):
        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            create_missing_suite=True,
        )

        assert send.call_args[0][1]["options"] == {"createMissingSuite": True}

    def test_both_options_are_sent_when_enabled(self, env, send):
        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            create_missing_suite=True,
            create_missing_section=True,
        )

        assert send.call_args[0][1]["options"] == {
            "createMissingSuite": True,
            "createMissingSection": True,
        }

    def test_falls_back_to_env_vars_in_stdio_mode(self, env, send):
        _upsert(
            FakeContext({"ext_tenant_id": None, "ext_access_token": None}),
            project="Sandbox",
            external_id="ext-1",
        )

        kwargs = send.call_args[1]
        assert kwargs["ext_tenant_id"] == "tenant-from-env"
        assert kwargs["ext_access_token"] == "token-from-env"

    def test_header_state_beats_env_vars(self, env, send):
        _upsert(
            FakeContext(
                {
                    "ext_tenant_id": "tenant-from-header",
                    "ext_access_token": "token-from-header",
                }
            ),
            project="Sandbox",
            external_id="ext-1",
        )

        kwargs = send.call_args[1]
        assert kwargs["ext_tenant_id"] == "tenant-from-header"
        assert kwargs["ext_access_token"] == "token-from-header"

    def test_deprecated_account_id_env_var_still_resolves(self, monkeypatch, send):
        monkeypatch.delenv("TUSKR_TENANT_ID", raising=False)
        monkeypatch.setenv("TUSKR_ACCOUNT_ID", "tenant-legacy")
        monkeypatch.setenv("TUSKR_ACCESS_TOKEN", "token-from-env")

        _upsert(FakeContext(), project="Sandbox", external_id="ext-1")

        assert send.call_args[1]["ext_tenant_id"] == "tenant-legacy"


class TestMergeReferences:
    """Cover the pure merge of existing and new reference IDs."""

    def test_new_ids_are_appended_after_the_existing_ones(self):
        merged = module.merge_references(["PROJ-1"], ["PROJ-2", "PROJ-3"])

        assert merged == ["PROJ-1", "PROJ-2", "PROJ-3"]

    def test_an_id_already_present_is_not_added_twice(self):
        assert module.merge_references(["PROJ-1"], ["PROJ-1"]) == ["PROJ-1"]

    def test_duplicates_are_matched_ignoring_case_and_whitespace(self):
        merged = module.merge_references(["proj-1"], [" PROJ-1 ", "PROJ-2"])

        assert merged == ["proj-1", "PROJ-2"]

    def test_a_repeated_new_id_is_added_once(self):
        assert module.merge_references([], ["PROJ-2", "proj-2"]) == ["PROJ-2"]

    def test_existing_entries_are_never_reordered_or_rewritten(self):
        existing = ["b-2", "A-1"]

        assert module.merge_references(existing, ["C-3"]) == ["b-2", "A-1", "C-3"]
        assert existing == ["b-2", "A-1"]


class TestUpsertTestCaseReferences:
    """Cover the `references` option: read the current list, send the merge."""

    def test_new_ids_are_merged_with_the_existing_references(self, env, send):
        send.side_effect = [_case(["PROJ-1"]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-2"],
        )

        read, write = send.call_args_list
        assert read[0] == ("test-case/uuid-1", {}, tuskr_client.RequestMethod.GET)
        assert write[0] == (
            "test-case/upsert",
            {
                "project": "Sandbox",
                "id": "uuid-1",
                "references": ["PROJ-1", "PROJ-2"],
            },
            tuskr_client.RequestMethod.POST,
        )

    def test_an_id_already_present_is_not_added_again(self, env, send):
        send.side_effect = [_case(["PROJ-1", "PROJ-2"]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-2", "PROJ-3"],
        )

        assert send.call_args[0][1]["references"] == ["PROJ-1", "PROJ-2", "PROJ-3"]

    def test_a_duplicate_in_another_case_keeps_the_stored_spelling(self, env, send):
        send.side_effect = [_case(["sqa-123"]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["SQA-123"],
        )

        assert send.call_args[0][1]["references"] == ["sqa-123"]

    def test_every_id_already_present_resends_the_list_unchanged(self, env, send):
        send.side_effect = [_case(["PROJ-1", "PROJ-2"]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-1"],
        )

        assert send.call_args[0][1]["references"] == ["PROJ-1", "PROJ-2"]

    def test_blank_entries_are_dropped_and_ids_are_stripped(self, env, send):
        send.side_effect = [_case([]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["", "  ", " PROJ-2 ", "PROJ-2"],
        )

        assert send.call_args[0][1]["references"] == ["PROJ-2"]

    def test_a_case_returned_at_the_top_level_is_read_too(self, env, send):
        """Tuskr's docs do not say whether the case sits under `data`."""
        top_level = json.dumps({"id": "uuid-1", "references": ["PROJ-1"]})
        send.side_effect = [top_level, "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-2"],
        )

        assert send.call_args[0][1]["references"] == ["PROJ-1", "PROJ-2"]

    def test_a_case_with_null_references_counts_as_empty(self, env, send):
        send.side_effect = [_case(None), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-2"],
        )

        assert send.call_args[0][1]["references"] == ["PROJ-2"]

    def test_other_fields_travel_in_the_same_single_upsert(self, env, send):
        send.side_effect = [_case(["PROJ-1"]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            name="Login works",
            references=["PROJ-2"],
        )

        assert send.call_count == 2
        assert send.call_args[0][1] == {
            "project": "Sandbox",
            "id": "uuid-1",
            "name": "Login works",
            "references": ["PROJ-1", "PROJ-2"],
        }

    @pytest.mark.parametrize("references", [None, [], [""], ["  "]])
    def test_without_usable_references_behaviour_is_unchanged(
        self, env, send, references
    ):
        """No read, one upsert, and no `references` key in the body."""
        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="uuid-1",
            name="Login works",
            references=references,
        )

        assert send.call_count == 1
        action, body, method = send.call_args[0]
        assert action == "test-case/upsert"
        assert method == tuskr_client.RequestMethod.POST
        assert body == {"project": "Sandbox", "id": "uuid-1", "name": "Login works"}

    def test_the_case_id_is_quoted_in_the_read_path(self, env, send):
        send.side_effect = [_case([]), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="a/b",
            references=["PROJ-2"],
        )

        assert send.call_args_list[0][0][0] == "test-case/a%2Fb"

    def test_credentials_reach_both_requests(self, env, send):
        send.side_effect = [_case([]), "{}"]

        _upsert(
            FakeContext(
                {
                    "ext_tenant_id": "tenant-from-header",
                    "ext_access_token": "token-from-header",
                }
            ),
            project="Sandbox",
            test_case_id="uuid-1",
            references=["PROJ-2"],
        )

        for call in send.call_args_list:
            assert call[1]["ext_tenant_id"] == "tenant-from-header"
            assert call[1]["ext_access_token"] == "token-from-header"

    @pytest.mark.parametrize(
        "read_response",
        [
            "Not Found",
            "",
            json.dumps({"message": "Test case not found"}),
            json.dumps({"data": None}),
            json.dumps(["PROJ-1"]),
        ],
    )
    def test_a_failed_read_raises_and_nothing_is_written(
        self, env, send, read_response
    ):
        """A failed read must not be taken for a case with no references."""
        send.side_effect = [read_response]

        with pytest.raises(ValueError, match="reading the references"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                test_case_id="uuid-1",
                references=["PROJ-2"],
            )

        assert send.call_count == 1

    @pytest.mark.parametrize("references", ["PROJ-1", {"a": 1}, [1, 2]])
    def test_references_of_an_unexpected_shape_raise_and_nothing_is_written(
        self, env, send, references
    ):
        send.side_effect = [_case(references)]

        with pytest.raises(ValueError, match="unexpected shape"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                test_case_id="uuid-1",
                references=["PROJ-2"],
            )

        assert send.call_count == 1


class TestUpsertTestCaseReferencesByExternalId:
    """Found by external ID, the case ID is only known after the upsert."""

    def test_upsert_then_read_then_write_the_merged_list(self, env, send):
        send.side_effect = [
            _case(["PROJ-1"], case_id="uuid-9"),
            _case(["PROJ-1"], case_id="uuid-9"),
            "{}",
        ]

        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            name="Login works",
            references=["PROJ-2"],
        )

        first, read, write = send.call_args_list
        assert first[0] == (
            "test-case/upsert",
            {"project": "Sandbox", "externalId": "ext-1", "name": "Login works"},
            tuskr_client.RequestMethod.POST,
        )
        assert read[0] == ("test-case/uuid-9", {}, tuskr_client.RequestMethod.GET)
        assert write[0] == (
            "test-case/upsert",
            {
                "project": "Sandbox",
                "id": "uuid-9",
                "references": ["PROJ-1", "PROJ-2"],
            },
            tuskr_client.RequestMethod.POST,
        )

    def test_a_top_level_upsert_response_yields_the_case_id(self, env, send):
        send.side_effect = [
            json.dumps({"id": "uuid-9", "key": "C-1"}),
            _case([], case_id="uuid-9"),
            "{}",
        ]

        _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            references=["PROJ-2"],
        )

        assert send.call_args_list[1][0][0] == "test-case/uuid-9"
        assert send.call_args[0][1]["id"] == "uuid-9"

    def test_the_final_response_is_the_second_upsert(self, env, send):
        send.side_effect = [_case([], "uuid-9"), _case([], "uuid-9"), "second"]

        result = _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            references=["PROJ-2"],
        )

        assert result == "second"

    def test_nothing_new_to_add_skips_the_second_upsert(self, env, send):
        first_response = _case(["PROJ-1"], case_id="uuid-9")
        send.side_effect = [first_response, _case(["PROJ-1"], case_id="uuid-9")]

        result = _upsert(
            FakeContext(),
            project="Sandbox",
            external_id="ext-1",
            references=["proj-1"],
        )

        assert send.call_count == 2
        assert result == first_response

    @pytest.mark.parametrize(
        "first_response",
        [
            "Validation error",
            json.dumps({"message": "Test suite Smoke does not exist"}),
            json.dumps({"data": {"name": "no id here"}}),
            json.dumps({"data": {"id": ""}}),
        ],
    )
    def test_a_failed_first_upsert_raises_before_any_read(
        self, env, send, first_response
    ):
        send.side_effect = [first_response]

        with pytest.raises(ValueError, match="upserting the test case|no test case ID"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                external_id="ext-1",
                references=["PROJ-2"],
            )

        assert send.call_count == 1

    def test_without_references_it_stays_a_single_upsert(self, env, send):
        _upsert(FakeContext(), project="Sandbox", external_id="ext-1")

        assert send.call_count == 1


class TestPathEscaping:
    """The references read puts the case ID in the path."""

    def test_a_traversal_value_is_encoded(self, env, send):
        send.side_effect = [_case([], case_id="../x"), "{}"]

        _upsert(
            FakeContext(),
            project="Sandbox",
            test_case_id="../x",
            references=["PROJ-2"],
        )

        assert send.call_args_list[0][0][0] == "test-case/..%2Fx"

    def test_a_dot_segment_is_rejected_before_sending(self, env, send):
        with pytest.raises(ValueError, match="case_id must be an ID"):
            _upsert(
                FakeContext(),
                project="Sandbox",
                test_case_id="..",
                references=["PROJ-2"],
            )

        send.assert_not_called()
