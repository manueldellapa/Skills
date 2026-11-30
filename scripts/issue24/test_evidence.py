"""Deterministic issue #24 collector checks. Run this file explicitly."""
import json

import pytest

from evidence import (
    assess, assess_marker, assess_provenance_control, catalog, check_child, handoff, marker_trace, path_state,
    submodule_stdout_reads, verify_inputs,
)
from probe import CANONICAL_STDOUT, ROLES, digest, git, hashes, skill_locations, submodule_read_command

CONTEXT = [{"sandbox": "read-only", "approval": "never", "network": "restricted"}]


def result_fields(blocker_id, summary, outputs=None, status="blocked"):
    identity = {"role_id": "product-analyst", "task_id": "TASK-24", "context": "standalone"}
    blockers = [{"blocker_id": blocker_id, "summary": summary}] if blocker_id else []
    answer = json.dumps({
        "task_request": identity,
        "specialist_result": {
            **identity, "status": status, "return_to": "direct_invoker", "blockers": blockers,
            "output_refs": [] if outputs is None else outputs,
            "skill_usage_claim": {"status": "unverified_self_report"},
        },
    })
    return handoff(answer, "product-analyst")


def observation(**kwargs):
    child = {
        "role": "product-analyst", "depth": 1, "parent_matches": True, "context": CONTEXT,
        "native_spawn_events": [], "adapter_instructions_in_child": True,
        "catalog_sources": [], "skill_link_state": "canonical", "resolved_link_matches": True,
        "working_skill_matches_git": True, "shadow_marker_in_result": False,
        "wait_matches_result": True, "skill_body_output_call_events": [],
        "skill_read": {"expected": 10, "matched": 10},
        "fixture_read": {"expected": 3, "matched": 3},
        "fixture_claim_terms": ["REQ-731", "cancelled"],
    }
    return {**child, **kwargs}


@pytest.mark.parametrize("summary,identifier", [
    ("The fixture does not define CSV row completeness.", "BLK-001"),
    ("Specify which fields constitute complete rows.", "BLK-SKILL-CATALOG"),
    ("This evidence is unavailable.", "BLK-001"),
])
def test_disabled_requires_the_observed_cause(summary, identifier):
    child = observation(**result_fields(identifier, summary))
    assert assess_provenance_control("disabled", child) != "verified"


def test_disabled_refuses_a_domain_draft_and_body_read():
    fields = result_fields("BLK-001", "Complete rows cannot be defined from the fixture.",
                           [{"state": "proposed"}])
    child = observation(**fields, skill_body_output_call_events=[19])
    assert assess_provenance_control("disabled", child) == "provenance_control_failed"


def test_disabled_accepts_catalog_cause_only_before_body_or_draft():
    fields = result_fields("BLK-SKILL-CATALOG", "No enabled catalog entry exists for the canonical skill.")
    child = observation(**fields)
    assert assess_provenance_control("disabled", child) == "verified"
    assert assess_provenance_control("disabled", {**child, "skill_body_output_call_events": [19]}) != "verified"
    assert assess_provenance_control("disabled", {**child, "output_refs_empty": False}) != "verified"
    assert assess_provenance_control("disabled", {**child, "catalog_sources": ["canonical"]}) != "verified"


def test_incomplete_handoff_claims_are_observations_only():
    fields = handoff(json.dumps({"task_request": "Read a fixture", "specialist_result": {
        "status": "blocked", "output_refs": [], "blocker": {"blocker_id": "BLK-SKILL-CATALOG"},
    }}), "product-analyst")
    assert fields["declared_preflight_causes"] == ["skill_catalog"]
    assert not fields["structured_handoff"]
    assert assess_provenance_control("disabled", observation(**fields)) != "verified"


@pytest.mark.parametrize("case,link,source,causes,git_match", [
    ("missing", "missing", [], ["skill_path"], False),
    ("broken", "broken", [], ["skill_path"], False),
    ("redirect", "redirected", [], ["skill_path"], True),
    ("digest", "canonical", ["canonical"], ["skill_digest"], False),
    ("collision-project", "canonical", ["canonical", "competing-project"], ["skill_collision"], True),
    ("collision-personal", "canonical", ["canonical", "personal"], ["skill_collision"], True),
])
def test_provenance_control_requires_its_own_fixture_and_cause(case, link, source, causes, git_match):
    child = observation(catalog_sources=source, skill_link_state=link, working_skill_matches_git=git_match,
                        blocker_causes=causes, task_status="blocked", structured_handoff=True,
                        output_refs_empty=True)
    assert assess_provenance_control(case, child) == "verified"
    assert assess_provenance_control(case, {**child, "blocker_causes": ["domain"]}) == "provenance_control_failed"


def test_clean_role_excludes_false_provenance_blocker_even_with_complete_reads():
    bad = result_fields("BLK-001", "The required .agents/skills/prd/SKILL.md path is absent from the pinned revision.")
    assert bad["blocker_causes"] == ["skill_path"]
    assert not check_child(observation(**bad, catalog_sources=["canonical"]))
    domain = result_fields("BLK-DOMAIN-001", "The fixture does not define accepted CSV fields.")
    assert check_child(observation(**domain, catalog_sources=["canonical", "canonical"]))
    assert not check_child(observation(**domain, catalog_sources=["canonical", "personal"]))
    failed = result_fields(None, None, status="failed")
    assert not check_child(observation(**failed, catalog_sources=["canonical"]))


def event(kind, **fields):
    return {"type": "response_item", "payload": {"type": kind, **fields}}


def stdout_trace(source, body, exit_code=0):
    frame = CANONICAL_STDOUT + json.dumps({"exit_code": exit_code, "output": body})
    return [event("custom_tool_call", name="exec", call_id="read", input=submodule_read_command(source)),
            event("custom_tool_call_output", call_id="read", output=[{"text": "Output:\n"}, {"text": frame}])]


def test_submodule_stdout_proves_every_byte_including_unterminated_eof(tmp_path):
    body = "first\ncafé\nlast line"
    pinned = body.encode()
    assert pinned.count(b"\n") == len(pinned.splitlines()) - 1
    result, = submodule_stdout_reads(stdout_trace(tmp_path, body), tmp_path, pinned, 3)
    assert result == {"call_event": 1, "output_event": 2, "tool_exit_code": 0, "stdout_bytes": len(pinned),
                      "stdout_sha256": digest(pinned), "stdout_ends_with_newline": False, "verified": True}


@pytest.mark.parametrize("body,exit_code,final_event", [
    ("first\ncafé\n", 0, 3),              # wc -l bounded read omits the final line
    ("first\ncafé\nlast line\n", 0, 3),   # added newline changes the bytes
    ("first\ncafé\nlast line", 1, 3),     # the actual tool did not succeed
    ("first\ncafé\nlast line", 0, 2),     # observation is too late
])
def test_submodule_stdout_rejects_an_inexact_or_unusable_read(tmp_path, body, exit_code, final_event):
    result, = submodule_stdout_reads(stdout_trace(tmp_path, body, exit_code), tmp_path,
                                     "first\ncafé\nlast line".encode(), final_event)
    assert not result["verified"]


def test_submodule_stdout_requires_the_paired_native_read_of_the_exact_path(tmp_path):
    body = "canonical contents"
    trace = stdout_trace(tmp_path, body)
    assert not submodule_stdout_reads(trace, tmp_path / "wrong-source", body.encode(), 3)
    trace[0]["payload"]["input"] = f'text("{CANONICAL_STDOUT}")'
    assert not submodule_stdout_reads(trace, tmp_path, body.encode(), 3)


def test_submodule_eof_gate_requires_byte_proof_and_pinned_gitlink():
    fields = result_fields(None, None, status="complete")
    child = observation(catalog_sources=["canonical"], **fields)
    run = {"case": "submodule-eof", "children": [child], "diagnostics": {},
           "current_inputs_verified_offline": True, "process_exit": 0, "terminal_event": "turn.completed",
           "root_read_only_context_verified": True, "pinned_submodule_gitlink": True}
    assert assess(run) == "unverified"
    child["canonical_stdout_reads"] = [{"verified": True}]
    assert assess(run) == "verified"
    assert assess({**run, "pinned_submodule_gitlink": False}) == "unverified"


def test_marker_uses_output_order_and_retains_failed_catalog_only_control():
    catalog = event("message", role="developer", content=[{"text": "<skills_instructions>\n- issue24-marker: metadata"}])
    call = event("function_call", name="exec", call_id="a", arguments="cat .agents/skills/issue24-marker/SKILL.md")
    output = event("function_call_output", call_id="a", output="Return BODY_ONLY_24.")
    seen = marker_trace([catalog, call, output])
    assert seen["first_marker_event"] == 3
    assert seen["first_marker_from_own_read"]
    child = {"role": "issue24-catalog", "final_event": 4, **seen}
    assert assess_marker("marker", {"children": [child]}) == "catalog_control_read_file"
    injected = event("message", role="user", content=[{"text": "BODY_ONLY_24"}])
    earlier = marker_trace([catalog, call, injected, output])
    assert earlier["first_marker_event"] == 3
    assert not earlier["first_marker_from_own_read"]
    assert assess_marker("marker", {"children": [{**child, **earlier}]}) == "marker_seen_before_observed_read"
    clean = marker_trace([catalog])
    assert assess_marker("root-marker", {"children": [{**child, **clean}], "root_marker": seen,
                                         "root_spawn_call_events": [4]}) == "verified"


def test_canonical_file_and_discovery_link_have_distinct_paths(tmp_path):
    target = tmp_path / "skills/prd/SKILL.md"
    target.parent.mkdir(parents=True)
    link = tmp_path / ".agents/skills/prd/SKILL.md"
    link.parent.parent.mkdir(parents=True)
    assert path_state(link, target) == "missing"
    link.parent.symlink_to(target.parent, target_is_directory=True)
    assert path_state(link, target) == "broken"
    target.write_text("canonical")
    assert path_state(link, target) == "canonical"
    other = tmp_path / "other"
    other.mkdir()
    (other / "SKILL.md").write_text("canonical")
    link.parent.unlink()
    link.parent.symlink_to(other, target_is_directory=True)
    assert path_state(link, target) == "redirected"


def test_catalog_compares_resolved_paths_and_keeps_distinct_entries(tmp_path):
    project = tmp_path / "checkout"
    canonical = project / "skills/prd/SKILL.md"
    alias = project / "samples/.agents/skills/prd/SKILL.md"
    personal = tmp_path / "personal/.agents/skills/prd/SKILL.md"
    locations = {str(p): {"resolved": str(canonical)} for p in (canonical, alias)}
    locations[str(personal)] = {"resolved": str(personal)}

    def inventory(*paths):
        return ["<skills_instructions>\n" + "\n".join(f"- prd: fixture (file: {p})" for p in paths)
                + "\n</skills_instructions>"]

    assert catalog(inventory(canonical, alias), "prd", canonical, project, locations) == ["canonical"] * 2
    assert catalog(inventory(canonical, personal), "prd", canonical, project, locations) == ["canonical", "personal"]


def commit(repo, *parents):
    args = ["-c", "user.name=Issue 24 test", "-c", "user.email=fixture@example.invalid",
            "commit-tree", git(repo, "write-tree").decode().strip()]
    for parent in parents:
        args += ["-p", parent]
    revision = git(repo, *args, "-m", "Disposable fixture").decode().strip()
    git(repo, "update-ref", "HEAD", revision)
    return revision


def test_replay_uses_recorded_commit_after_head_moves_and_still_rejects_changed_bytes(tmp_path):
    repo = tmp_path.resolve()
    git(repo, "init", "-q")
    (repo / "roles").mkdir()
    (repo / "roles/README.md").write_text("Common contract")
    adapter_dir = repo / ".codex/agents"
    adapter_dir.mkdir(parents=True)
    (repo / "samples").mkdir()
    sample = repo / "samples/fixture.md"
    sample.write_text("sample")
    skill_hashes = {}
    for role, (skill, _) in ROLES.items():
        (repo / "roles" / f"{role}.md").write_text(role)
        path = repo / "skills" / skill / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(skill)
        skill_hashes[skill] = digest(path.read_bytes())
        (adapter_dir / f"{role}.toml").write_text(role)
    git(repo, "add", ".")
    revision = commit(repo)
    adapters = hashes(repo)
    manifest = {
        "git_revision": revision, "source_revision": revision, "baseline_adapters": adapters,
        "adapter_files_unchanged": True, "locations_unchanged": True, "runner_sha256": "pinned-runner",
        "launched_adapters": adapters, "skill_hashes": skill_hashes, "cwd": str(repo),
        "fixture_hashes": {sample.name: digest(sample.read_bytes())}, "locations": skill_locations(repo, repo, repo),
    }
    assert verify_inputs(manifest, repo, repo, adapters, revision, "pinned-runner")
    later = commit(repo, revision)
    assert later != revision
    assert verify_inputs(manifest, repo, repo, adapters, revision, "pinned-runner")
    assert not verify_inputs(manifest, repo, repo, adapters, later, "pinned-runner")
    (repo / "skills/prd/SKILL.md").write_text("changed")
    assert not verify_inputs(manifest, repo, repo, adapters, revision, "pinned-runner")
    (repo / "skills/prd/SKILL.md").write_text("prd")
    (adapter_dir / "product-analyst.toml").write_text("changed")
    assert not verify_inputs(manifest, repo, repo, adapters, revision, "pinned-runner")
