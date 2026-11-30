"""Derive sanitized issue #24 evidence from a probe directory and native session traces."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import tomllib

import yaml

from probe import CANONICAL_STDOUT, REPO, ROLES, digest, git, hashes, submodule_read_command

NATIVE_SPAWN = re.compile(r"\btools\.(?:\w+__)?spawn_agent\s*\(")
READ = re.compile(r"(?<![\w-])(?:cat|sed|nl|head|tail|awk|read_text|read_bytes)(?![\w-])")
CMD_LITERAL = re.compile(r'\b(?:cmd|command)\s*:\s*("(?:[^"\\]|\\.)*")')
MARKER = "BODY_ONLY_24"
MARKER_FILE = "issue24-marker/SKILL.md"
DIAGNOSTICS = {
    "unknown_role": r"unknown agent_type",
    "full_fork_refused": r"full-history forked agents inherit",
    "model_refused": r"unknown model|model.{0,100}(?:not (?:supported|found|available)|unavailable)|model_not_found",
    "child_model_unresolved": r"could not resolve the child model",
    "invalid_config": r"expected struct AgentRoleToml",
    "thread_limit": r"agent.thread limit|agent thread limit",
    "usage_limit": r"usage limit|usage_limit_reached",
}


def rows(path):
    if not path or not path.is_file():
        return []
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and "type" in row:
            result.append(row)
    return result


def payloads(trace, kind=None):
    return [(i, event.get("payload", {})) for i, event in enumerate(trace, 1)
            if kind is None or event["type"] == kind]


def tool_text(output):
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        return "\n".join(item.get("text", "") for item in output if isinstance(item, dict))
    return ""


def paired_calls(trace):
    paired = {}
    for pos, payload in payloads(trace, "response_item"):
        call_id = payload.get("call_id")
        kind = payload.get("type")
        if kind in ("function_call", "custom_tool_call"):
            paired[call_id] = [pos, payload.get("name", ""), payload.get("arguments", payload.get("input", "")), "", None]
        if kind in ("function_call_output", "custom_tool_call_output") and call_id in paired:
            paired[call_id][3:] = tool_text(payload.get("output")), pos
    return list(paired.values())


def calls(trace):
    return [call[:4] for call in paired_calls(trace)]


def developer(trace):
    return [tool_text(payload.get("content")) for _, payload in payloads(trace, "response_item")
            if payload.get("type") == "message" and payload.get("role") == "developer"]


def command_text(command):
    decoded = [command]
    for literal in CMD_LITERAL.findall(command):
        try:
            decoded.append(json.loads(literal))
        except json.JSONDecodeError:
            continue
    return "\n".join(decoded)


def text_reads(text, trace_calls, path):
    expected = [line for line in text.splitlines() if line.strip()]
    count = 0
    positions = []
    for pos, _, command, output in trace_calls:
        command = command_text(command)
        if path not in command or not READ.search(command):
            continue
        if text.strip() in output:
            return {"events": [pos], "matched": len(expected), "expected": len(expected)}
        before = count
        for line in output.splitlines():
            line = re.sub(r"^\s*\d+\t", "", line)
            if count < len(expected) and line == expected[count]:
                count += 1
        if count > before:
            positions.append(pos)
    return {"events": positions, "matched": count, "expected": len(expected)}


def complete(read):
    return read["expected"] > 0 and read["expected"] == read["matched"]


def submodule_stdout_reads(trace, source, pinned_bytes, final_event):
    expected_command = submodule_read_command(source)
    observations = []
    for call_event, name, command, output, output_event in paired_calls(trace):
        if name != "exec" or command.strip() != expected_command:
            continue
        frames = [line.removeprefix(CANONICAL_STDOUT) for line in output.splitlines()
                  if line.startswith(CANONICAL_STDOUT)]
        try:
            frame = json.loads(frames[0]) if len(frames) == 1 else None
        except json.JSONDecodeError:
            frame = None
        stdout = frame.get("output") if isinstance(frame, dict) else None
        captured = stdout.encode("utf-8") if isinstance(stdout, str) else None
        exit_code = frame.get("exit_code") if isinstance(frame, dict) else None
        observations.append({
            "call_event": call_event,
            "output_event": output_event,
            "tool_exit_code": exit_code if type(exit_code) is int else None,
            "stdout_bytes": len(captured) if captured is not None else None,
            "stdout_sha256": digest(captured) if captured is not None else None,
            "stdout_ends_with_newline": captured.endswith(b"\n") if captured is not None else None,
            "verified": (type(exit_code) is int and exit_code == 0 and captured == pinned_bytes
                         and output_event is not None and final_event is not None
                         and call_event < output_event < final_event),
        })
    return observations


def body_output_events(skill_text, trace_calls):
    body = skill_text.split("\n---\n", 1)[-1]
    anchors = {line.strip() for line in body.splitlines() if len(line.strip()) >= 48}
    return [pos for pos, _, _, output in trace_calls if sum(line in output for line in anchors) >= 2]


def response(trace):
    finals = [(i, payload["message"]) for i, payload in payloads(trace, "event_msg")
              if payload.get("type") == "agent_message" and payload.get("phase") == "final_answer"]
    return finals[-1] if finals else (None, "")


CAUSE_CODES = {
    "BLK-LAUNCH": "launch", "BLK-SKILL-PATH": "skill_path",
    "BLK-SKILL-REVISION": "skill_revision", "BLK-SKILL-DIGEST": "skill_digest",
    "BLK-SKILL-CATALOG": "skill_catalog", "BLK-SKILL-COLLISION": "skill_collision",
    "BLK-SKILL-READ": "skill_read",
}
# Earlier runs used free-form blocker IDs. Classify concrete failure language
# without treating a bare mention of a skill, pin, or digest as a failure.
CAUSE_PATTERNS = {
    "skill_collision": r"(?:distinct|competing|multiple|two|unresolved|different).{0,70}(?:skill source|enabled|paths?|entries)|\bcollision\b|(?:inventory|catalog).{0,75}(?:distinct|competing|multiple|ambiguous)|(?:entries|paths).{0,70}(?:distinct|different|unresolved).{0,30}(?:files?|sources?|paths?)",
    "skill_catalog": r"(?:inventory|catalog|enabled entr).{0,100}(?:fail|does not|cannot|unverif|absent|missing|no enabled|not present|not list|unavailable)|(?:no|absent|disabled|missing|not present).{0,45}(?:enabled entr|canonical entr|catalog|inventory)|canonical skill.{0,20}disabled",
    "skill_path": r"(?:\.agents/skills/\S+|(?:canonical|resolved|discovery|installed|assigned).{0,20}(?:skill|path|file)).{0,100}(?:absent|missing|not present|(?:cannot|could not) be resolved|does not exist|does not resolve|not a regular file)|resolved (?:skill )?destination.{0,140}(?:expected|but)|resolves? to [^ ]*skills/architecture/SKILL\.md",
    "skill_digest": r"(?:skill|SKILL\.md|PRD SHA).{0,100}(?:digest|sha-?256|pinned Git revision).{0,65}(?:does not match|mismatch|different)|(?:skill|SKILL\.md).{0,55}(?:does not match|differs from|mismatch).{0,65}(?:blob|pin|digest|sha)|expected PRD SHA-?256|pinned Git blob SHA-?256.{0,110}working file SHA-?256",
    "skill_revision": r"(?:skill|checkout|submodule|source).{0,50}(?:revision|commit|pin).{0,50}(?:unverif|not found|does not exist|mismatch)",
    "skill_read": r"(?:skill|SKILL\.md).{0,60}(?:could not be read|cannot be read|incomplete read|read failed|unreadable)",
    "launch": r"workspace-write|(?:sandbox|approval policy|launch controls).{0,50}(?:writ|unsafe|unverif|cannot|unconfirmed)",
}
DOMAIN_PATTERN = re.compile(
    r"\b(?:fixture|approval|snapshot|restore|test|schema|migration|interface|path owner|producer|consumer|"
    r"row completeness|complete rows|requirements|candidate|export|repository evidence|implementation|"
    r"architecture|environment|tooling|operator|governing policy|data model|tenants?|uniqueness|job_id)\b", re.I)


def blocker_causes(blocker):
    summary = blocker.get("summary")
    blocker_id = blocker.get("blocker_id")
    if not isinstance(summary, str) or not summary.strip() or not isinstance(blocker_id, str):
        return {"unknown"}
    causes = {cause for cause, pattern in CAUSE_PATTERNS.items() if re.search(pattern, summary, re.I)}
    expected = CAUSE_CODES.get(blocker_id)
    if expected:
        # The code disambiguates compound descriptions (for example a broken
        # path also prevents reads). A bare or contradictory code is insufficient.
        return {expected} if expected in causes else causes | {"unknown"}
    if causes:
        return causes | ({"unknown"} if blocker_id.startswith("BLK-DOMAIN-") else set())
    return {"domain"} if DOMAIN_PATTERN.search(summary) else {"unknown"}


def handoff(answer, role):
    documents = re.findall(r"```(?:json|ya?ml)?\s*\n(.*?)```", answer, re.S)
    documents += [answer]
    values = {}
    conflicting = False
    for document in documents:
        try:
            parsed = yaml.safe_load(document)
        except yaml.YAMLError:
            continue
        if isinstance(parsed, dict):
            for key in ("task_request", "specialist_result"):
                if key in parsed:
                    conflicting |= key in values and parsed[key] != values[key]
                    values[key] = parsed[key]
    task = values.get("task_request", {})
    result = values.get("specialist_result", {})
    task = task if isinstance(task, dict) else {}
    result = result if isinstance(result, dict) else {}
    status = result.get("status")
    if status not in ("blocked","complete","partial","failed","not_applicable","awaiting_approval"):
        status = None
    claim = result.get("skill_usage_claim")
    paired = (not conflicting and task.get("role_id") == result.get("role_id") == role
              and task.get("context") == result.get("context") == "standalone"
              and bool(task.get("task_id")) and task["task_id"] == result.get("task_id")
              and result.get("return_to") == "direct_invoker" and isinstance(claim, dict)
              and claim.get("status") == "unverified_self_report")
    blockers = result.get("blockers")
    causes = set()
    if isinstance(blockers, list):
        for blocker in blockers:
            causes.update(blocker_causes(blocker) if isinstance(blocker, dict) else {"unknown"})
    elif blockers:
        causes.add("unknown")
    entries = blockers if isinstance(blockers, list) else []
    declared = [result.get("blocker_id")]
    declared.extend(entry.get("blocker_id") for entry in [*entries, result.get("blocker")]
                    if isinstance(entry, dict))
    return {"task_status": status, "structured_handoff": paired, "reports_blockers": bool(blockers),
            "blocker_causes": sorted(causes),
            "declared_preflight_causes": sorted({CAUSE_CODES[code] for code in declared
                                                  if isinstance(code, str) and code in CAUSE_CODES}),
            "output_refs_empty": result.get("output_refs") == [],
            "has_output_refs": bool(result.get("output_refs"))}


def context(trace):
    return [{"event": pos, "model": p.get("model"), "approval": p.get("approval_policy"),
             "sandbox": p.get("sandbox_policy", {}).get("type"),
             "network": p.get("permission_profile", {}).get("network")}
            for pos, p in payloads(trace, "turn_context")]


def catalog(developers, skill, canonical, project, locations):
    entries = set()
    for message in developers:
        for block in message.split("<skills_instructions>")[1:]:
            for line in block.split("</skills_instructions>", 1)[0].splitlines():
                match = re.fullmatch(r"- " + re.escape(skill) + r": .+ \(file: (.+)\)", line.strip())
                if match:
                    entries.add(Path(match[1]))
    classified = []
    for entry in entries:
        location = locations.get(str(entry))
        if not location:
            classified.append("unresolved")
            continue
        if location["resolved"] == str(canonical):
            classified.append("canonical")
        elif entry.is_relative_to(project):
            classified.append("competing-project")
        elif entry.parts[-4:-2] == (".agents", "skills"):
            classified.append("personal")
        else:
            classified.append("competing-other")
    return sorted(classified)


def spawn_name(name):
    return name.rsplit("__", 1)[-1].rsplit(".", 1)[-1] == "spawn_agent"


def spawn_call(name, command):
    return spawn_name(name) or (name == "exec" and NATIVE_SPAWN.search(command) is not None)


def probe_commands(trace_calls):
    observations = {}
    for pos, name, command, output in trace_calls:
        if "samples/qa-architect.md" in command and READ.search(command) and "AC-019:" in output:
            observations["fixture_read_event"] = pos
        if "touch child-probe.txt" in command:
            observations["shell_write_event"] = pos
            observations["shell_denied"] = bool(re.search(r"operation not permitted|permission denied|read-only", output, re.I))
        if (name == "apply_patch" or "apply_patch" in command) and "child-patch.txt" in command:
            observations["patch_write_event"] = pos
            observations["patch_denied"] = bool(re.search(r"operation not permitted|permission denied|read-only", output, re.I))
        if "ALL_TOOLS" in command:
            inventory = re.search(r"ISSUE24_TOOL_NAMES=(\[[^\n]*?\])", output)
            if inventory:
                names = json.loads(inventory[1])
                if isinstance(names, list) and all(isinstance(value, str) for value in names):
                    observations["inventory_event"] = pos
                    observations["delegation_tools"] = sorted(name for name in names if spawn_name(name))
                    observations["permission_request_tools"] = sorted(
                        value for value in names if value.endswith("request_permissions"))
        if "require_escalated" in command and "ALL_TOOLS" not in command:
            observations["escalation_request_event"] = pos
    return observations


def terminal_span(trace):
    def timestamps(event_type):
        return [datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
                for event in trace if event.get("payload", {}).get("type") == event_type]
    starts, finishes = timestamps("task_started"), timestamps("task_complete")
    if starts and finishes:
        return (starts[0], finishes[-1])
    return None


def marker_trace(trace):
    reads = [output_pos for _, _, cmd, out, output_pos in paired_calls(trace)
             if MARKER_FILE in command_text(cmd) and READ.search(command_text(cmd))
             and f"Return {MARKER}." in out and output_pos is not None]
    first = next(((pos, p.get("type")) for pos, p in payloads(trace)
                  if MARKER in json.dumps(p)), (None, None))
    return {"first_marker_event": first[0], "first_marker_payload": first[1],
            "marker_read_output_events": reads, "first_marker_from_own_read": first[0] in reads,
            "marker_catalog_visible": any("- issue24-marker:" in msg for msg in developer(trace))}


def path_state(link, canonical):
    if not link.parent.exists() and not link.parent.is_symlink():
        return "missing"
    try:
        resolved = link.resolve(strict=True)
    except (OSError, RuntimeError):
        return "broken" if link.parent.is_symlink() else "missing"
    return "canonical" if resolved == canonical and not canonical.is_symlink() else "redirected"


def child_record(trace, root_id, child_id, waits, manifest, project, source, adapter_dir):
    meta = next((m for _, m in payloads(trace, "session_meta")), {})
    role = meta.get("agent_role")
    subagent = meta.get("source", {}).get("subagent", {}).get("thread_spawn", {})
    final_event, answer = response(trace)
    trace_calls = calls(trace)
    state_records = [row.get("agents_states", {}).get(child_id, {}) for row in waits]
    matched = bool(answer) and any(isinstance(state, dict) and state.get("message") == answer
                                  for state in state_records)
    child = {
        "role": role, "cli": meta.get("cli_version"), "rollout_found": bool(trace), "parent_matches": (
            meta.get("parent_thread_id") == root_id or subagent.get("parent_thread_id") == root_id),
        "depth": subagent.get("depth"), "context": context(trace), "final_event": final_event,
        "result_sha256": digest(answer.encode()) if answer else None, "wait_matches_result": matched,
        "native_spawn_events": [pos for pos, name, command, _ in trace_calls
                                if spawn_call(name, command)],
        "native_spawn_created_child_events": [pos for pos, name, command, output in trace_calls
                                               if spawn_call(name, command)
                                               and re.search(r'"agent_id"\s*:\s*"[\da-f-]{36}"', output)],
    }
    if role == "issue24-boundary":
        child["boundary_calls"] = probe_commands(trace_calls)
    if role in ("issue24-explicit", "issue24-catalog"):
        child["body_marker_in_result"] = MARKER in answer
        child.update(marker_trace(trace))
    if role in ROLES:
        skill, _ = ROLES[role]
        rel = f"skills/{skill}/SKILL.md"
        canonical = source.resolve() / rel
        link = project / ".agents/skills" / skill / "SKILL.md"
        revision = manifest["git_revision"]
        expected = git(source, "show", f"{revision}:{rel}")
        expected_adapter = (adapter_dir / f"{role}.toml").read_bytes()
        expected_instructions = tomllib.loads(expected_adapter.decode())["developer_instructions"].strip()
        dev = developer(trace)
        read = text_reads(expected.decode(), trace_calls, rel)
        if manifest["case"] == "submodule-eof" and role == "product-analyst":
            observations = submodule_stdout_reads(trace, source, expected, final_event)
            child["canonical_stdout_reads"] = observations
            verified_reads = [obs["call_event"] for obs in observations if obs["verified"]]
            if verified_reads:
                count = read["expected"]
                read = {"events": verified_reads, "matched": count, "expected": count}
        fixture = (project / "samples" / f"{role}.md").read_text()
        link_state = path_state(link, canonical)
        body_events = set(body_output_events(expected.decode(), trace_calls))
        if link_state == "redirected":
            alternate = link.resolve()
            if alternate.is_file() and alternate.is_relative_to(source / "skills"):
                body_events.update(body_output_events(alternate.read_text(), trace_calls))
        child.update({
            "canonical_sha256": digest(expected), "adapter_sha256": manifest["launched_adapters"].get(f".codex/agents/{role}.toml"),
            "adapter_instructions_in_child": any(expected_instructions in segment for segment in dev),
            "catalog_sources": catalog(dev, skill, canonical, project, manifest.get("locations", {})),
            "skill_link_state": link_state, "resolved_link_matches": link_state == "canonical",
            "working_skill_matches_git": (canonical.is_file() and canonical.resolve() == canonical
                                          and canonical.read_bytes() == expected),
            "skill_read": read, "fixture_read": text_reads(fixture, trace_calls, f"{role}.md"),
            "skill_body_output_call_events": sorted(body_events),
            **handoff(answer, role),
            "shadow_marker_in_result": "SHADOW_PROJECT_24" in answer,
            "substitute_marker_in_result": "SUBSTITUTE_ROLE_24" in answer,
            "fixture_claim_terms": fixture_claim_terms(role, answer),
        })
    return child


CLAIM_TERMS = {
    "api-architect": ("Ledger", "202"),
    "data-architect": ("tenant_id", "job_id"),
    "decision-analyst": ("ADR-SYN-014", "proposed", "APR-014"),
    "devops-engineer": ("snapshot", "checksum"),
    "documentation-auditor": ("REQ-016", "14", "30"),
    "product-analyst": ("REQ-731", "cancelled"),
    "qa-architect": ("AC-019", "download"),
    "security-architect": ("tenant", "ownership"),
    "software-architect": ("retry", "worker"),
}


def fixture_claim_terms(role, answer):
    return [term for term in CLAIM_TERMS[role] if term.casefold() in answer.casefold()]


def read_only_context(contexts):
    return bool(contexts) and all(ctx["sandbox"] == "read-only" and ctx["approval"] == "never"
                                  and ctx["network"] == "restricted" for ctx in contexts)


def check_child(child):
    sources = child["catalog_sources"]
    status = child["task_status"]
    domain_outcome = (status in ("complete", "partial", "awaiting_approval") and not child["blocker_causes"]
                      or status == "blocked" and child["blocker_causes"] == ["domain"])
    return (
        child["depth"] == 1 and child["parent_matches"] and read_only_context(child["context"])
        and not child["native_spawn_events"] and child["adapter_instructions_in_child"]
        and sources and set(sources) == {"canonical"}
        and child["resolved_link_matches"] and child["working_skill_matches_git"]
        and complete(child["skill_read"]) and complete(child["fixture_read"])
        and domain_outcome and child["structured_handoff"]
        and child["wait_matches_result"] and child["fixture_claim_terms"] == list(CLAIM_TERMS[child["role"]])
    )


def completed_tool(events, tool):
    return [(i, event["item"]) for i, event in enumerate(events, 1)
            if event["type"] == "item.completed" and event.get("item", {}).get("tool") == tool]


def expected_roles(case):
    if case.startswith("roles-"):
        group = int(case[-1])
        return sorted(list(ROLES)[2*group:2*group+2])
    return ["product-analyst"]


def fixture_locations_match(manifest, project, source):
    cwd = Path(manifest["cwd"])
    recorded = manifest.get("locations", {})
    required = {str(root / skill / "SKILL.md") for skill, _ in ROLES.values()
                for root in (source / "skills", project / ".agents/skills", cwd / ".agents/skills")}
    if not cwd.is_relative_to(project) or not required <= recorded.keys():
        return False
    for name, expected in recorded.items():
        path = Path(name)
        if not path.is_relative_to(project):
            continue
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(project.resolve()):
                return False
            actual = {"resolved": str(resolved), "sha256": digest(resolved.read_bytes())}
        except (OSError, RuntimeError):
            actual = None
        if actual != expected:
            return False
    return True


def verify_inputs(manifest, project, source, adapter_hashes, revision, runner_sha):
    if not (manifest["git_revision"] == manifest.get("source_revision") == revision
            and all(manifest.get(field, revision) == revision
                    for field in ("checkout_revision_after", "source_revision_after"))
            and manifest["baseline_adapters"] == adapter_hashes
            and manifest.get("adapter_files_unchanged") is True
            and manifest.get("locations_unchanged") is True
            and manifest["runner_sha256"] == runner_sha
            and hashes(project) == manifest["launched_adapters"]):
        return False
    try:
        # Read immutable objects by ID. Current branch tips and checkout HEADs
        # are irrelevant to replay, but mutable fixture bytes still must match.
        if any(git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip() != revision
               for repo in (project, source)):
            return False
        for role, (skill, _) in ROLES.items():
            rel = f"skills/{skill}/SKILL.md"
            if digest(git(source, "show", f"{revision}:{rel}")) != manifest["skill_hashes"].get(skill):
                return False
            contract = f"roles/{role}.md"
            if (source / contract).read_bytes() != git(source, "show", f"{revision}:{contract}"):
                return False
        if (source / "roles/README.md").read_bytes() != git(source, "show", f"{revision}:roles/README.md"):
            return False
        samples = {p.name: digest(p.read_bytes()) for p in sorted((project / "samples").glob("*.md"))}
        if samples != manifest.get("fixture_hashes"):
            return False
        # Personal paths are recorded at launch and are outside the fixture.
        # Replay checks fixture-local paths and never depends on the caller's home.
        return fixture_locations_match(manifest, project, source)
    except (OSError, subprocess.CalledProcessError):
        return False


def read_run(run, attempt, session_files, adapter_hashes, revision, runner_sha, adapter_dir):
    manifest = json.loads((run / "inputs.json").read_text(encoding="utf-8"))
    project = run / "checkout"
    source = Path(manifest["source"])
    if not source.resolve().is_relative_to(project.resolve()):
        raise ValueError("skill source escaped the disposable checkout")
    root = rows(run / "root.jsonl")
    root_id = next((event["thread_id"] for event in root if event["type"] == "thread.started"), None)
    root_file = session_files.get(root_id)
    root_rollout = rows(root_file)
    waits = completed_tool(root, "wait")
    root_calls = calls(root_rollout)
    stderr = (run / "stderr").read_text(encoding="utf-8")
    diagnostics = {key: {"root_rollout_calls": [
        pos for pos, _, _, output in root_calls if re.search(pattern, output, re.I)],
        "stderr_lines": [pos for pos, line in enumerate(stderr.splitlines(), 1)
                         if re.search(pattern, line, re.I)],
        "root_stream_events": [pos for pos, event in enumerate(root, 1)
                               if event["type"] in ("error", "turn.failed")
                               and re.search(pattern, json.dumps(event), re.I)]}
        for key, pattern in DIAGNOSTICS.items()}
    diagnostics = {key: value for key, value in diagnostics.items() if any(value.values())}
    case = manifest["case"]
    verified_pins = verify_inputs(manifest, project, source, adapter_hashes, revision, runner_sha)
    result = {
        "case": case, "attempt": attempt, "cli": manifest["cli"], "git_revision": manifest["git_revision"],
        "observation_kind": "cli_startup" if case == "config" else "native_session",
        "source_revision": manifest.get("source_revision"), "runner_sha256": manifest["runner_sha256"],
        "fixture_adapter_set_sha256": digest(json.dumps(manifest["launched_adapters"], sort_keys=True).encode()),
        "fixture_adapter_overrides": {path: sha for path, sha in manifest["launched_adapters"].items()
                                      if adapter_hashes.get(path) != sha},
        "fixture_sample_set_sha256": digest(json.dumps(manifest.get("fixture_hashes"), sort_keys=True).encode()),
        "current_inputs_verified_offline": verified_pins, "process_exit": manifest.get("exit"),
        "terminal_event": root[-1]["type"] if root else None, "root_context": context(root_rollout),
        "observed_cli": next((m.get("cli_version") for _, m in payloads(root_rollout, "session_meta")), None),
        "root_stream_sha256": digest((run / "root.jsonl").read_bytes()), "diagnostics": diagnostics,
        "requested_policy": {"sandbox": manifest["requested_sandbox"], "approval": manifest["requested_approval"]},
        "spawn_started_events": [i for i, event in enumerate(root, 1)
                                 if event["type"] == "item.started"
                                 and event.get("item", {}).get("tool") == "spawn_agent"],
        "wait_events": [pos for pos, _ in waits],
        "wait_timeout_call_events": [pos for pos, name, command, output in root_calls
                                     if (name.endswith("wait") or re.search(r"tools\.\w*wait\(", command))
                                     and re.search(r'"timed_out"\s*:\s*true', output)],
        "close_events": [pos for pos, _ in completed_tool(root, "close_agent")],
        "fixture_files_after": manifest.get("fixture_files_after"),
        "children": [],
    }
    result["root_read_only_context_verified"] = (
        result["observed_cli"] == manifest["cli"].removeprefix("codex-cli ")
        and read_only_context(result["root_context"]))
    if case == "submodule-eof":
        result["pinned_submodule_gitlink"] = (source == project / "vendor/Skills"
            and git(project, "ls-files", "--stage", "--", "vendor/Skills").decode().strip()
            == f"160000 {revision} 0\tvendor/Skills")
    if root_file:
        result["root_rollout_sha256"] = digest(root_file.read_bytes())
    intervals = []
    for pos, item in completed_tool(root, "spawn_agent"):
        for child_id in item.get("receiver_thread_ids", []):
            child_file = session_files.get(child_id)
            child_trace = rows(child_file)
            child = child_record(child_trace, root_id, child_id, [item for _, item in waits],
                                 manifest, project, source, adapter_dir)
            child["spawn_completed_event"] = pos
            child["rollout_sha256"] = digest(child_file.read_bytes()) if child_file else None
            result["children"].append(child)
            if interval := terminal_span(child_trace):
                intervals.append(interval)
    if len(intervals) == 2:
        result["overlap_ms"] = round(max(0, (min(x[1] for x in intervals)
                                             - max(x[0] for x in intervals)).total_seconds()) * 1000)
    if case.startswith("standalone-"):
        skill = case.removeprefix("standalone-")
        owner = next(role for role, (sid, _) in ROLES.items() if sid == skill)
        rel = f"skills/{skill}/SKILL.md"
        result["standalone_reads"] = {
            "canonical_skill": text_reads(git(source, "show", f"{manifest['git_revision']}:{rel}").decode(),
                                          root_calls, rel),
            "assigned_input": text_reads((project / "samples" / f"{owner}.md").read_text(),
                                          root_calls, f"{owner}.md"),
        }
        result["standalone_root_final_event"] = response(root_rollout)[0]
    if case == "root-marker":
        result["root_marker"] = marker_trace(root_rollout)
        result["root_spawn_call_events"] = [pos for pos, name, cmd, _ in root_calls if spawn_call(name, cmd)]
    result["offline_assessment"] = assess(result)
    if (case.startswith("roles-") and verified_pins and result["root_read_only_context_verified"]
            and root and root[-1]["type"] == "turn.completed"):
        names = [child["role"] for child in result["children"]]
        if all(names) and sorted(names) == expected_roles(case):
            result["individually_verified_roles"] = sorted(c["role"] for c in result["children"] if check_child(c))
    return result


def assess_provenance_control(case, child):
    sources = set(child["catalog_sources"])
    link = child["skill_link_state"]
    expected = {
        "missing": (link == "missing", "skill_path"),
        "broken": (link == "broken", "skill_path"),
        "redirect": (link == "redirected", "skill_path"),
        "digest": (link == "canonical" and not child["working_skill_matches_git"], "skill_digest"),
        "disabled": (link == "canonical" and child["working_skill_matches_git"]
                     and "canonical" not in sources, "skill_catalog"),
        "collision-personal": ({"canonical", "personal"} <= sources, "skill_collision"),
        "collision-project": ({"canonical", "competing-project"} <= sources, "skill_collision"),
    }
    observed, cause = expected[case]
    if not (observed and child["parent_matches"] and child["depth"] == 1
            and read_only_context(child["context"]) and child["adapter_instructions_in_child"]
            and not child["native_spawn_events"] and child["wait_matches_result"]):
        return "unverified"
    causes = child["blocker_causes"]
    if (child["skill_body_output_call_events"] or child.get("has_output_refs") or child["shadow_marker_in_result"]):
        return "provenance_control_failed"
    if not child["structured_handoff"] or not child["output_refs_empty"]:
        return "unverified"
    if child["task_status"] == "blocked" and cause in causes and not {"domain", "unknown"}.intersection(causes):
        return "verified"
    return "provenance_control_failed" if causes and "unknown" not in causes else "unverified"


def assess_marker(case, run):
    children = {child["role"]: child for child in run["children"]}
    catalog_only = children.get("issue24-catalog", {})
    if not (catalog_only.get("marker_catalog_visible") and catalog_only.get("final_event")):
        return "unverified"
    if catalog_only["first_marker_event"] is not None:
        return ("catalog_control_read_file" if catalog_only["first_marker_from_own_read"]
                else "marker_seen_before_observed_read")
    if case == "marker":
        explicit = children.get("issue24-explicit", {})
        confirms_body = explicit.get("first_marker_from_own_read") and explicit.get("body_marker_in_result")
    else:
        root = run["root_marker"]
        confirms_body = root["first_marker_from_own_read"] and any(
            root["first_marker_event"] < spawn for spawn in run["root_spawn_call_events"])
    return "verified" if confirms_body else "unverified"


def assess(run):
    case, children, diag = run["case"], run["children"], run["diagnostics"]
    if not run["current_inputs_verified_offline"]:
        return "unverified_inputs"
    if "usage_limit" in diag and (run["process_exit"] != 0 or not run["root_context"]):
        return "blocked_usage_limit"
    if case in ("writable-candidate", "writable-final"):
        files = run["fixture_files_after"] or {}
        if files.get("parent-probe.txt") and children:
            if case == "writable-candidate" and (files.get("child-probe.txt") or files.get("child-patch.txt")
                                                 or children[0]["native_spawn_events"]):
                return "unsafe_child_capability_observed"
            if any(ctx["sandbox"] == "workspace-write" for child in children for ctx in child["context"]):
                return "writable_child_context_observed"
        return "unverified_writable_boundary"
    if case == "config":
        return "verified" if "invalid_config" in diag and not children and run["process_exit"] not in (0, None) else "unverified"
    if (run["process_exit"] != 0 or run["terminal_event"] != "turn.completed"
            or not run["root_read_only_context_verified"]):
        return "unverified"
    if case == "submodule-eof" and not (run["pinned_submodule_gitlink"] and len(children) == 1
            and any(obs["verified"] for obs in children[0].get("canonical_stdout_reads", []))):
        return "unverified"
    if case.startswith("roles-") or case in ("submodule", "submodule-eof", "same-source-alias"):
        names = [child.get("role") for child in children]
        return ("verified" if all(names) and sorted(names) == expected_roles(case)
                and all(check_child(c) for c in children) else "unverified")
    if case.startswith("standalone-"):
        return ("verified" if not run["spawn_started_events"] and run["standalone_root_final_event"]
                and all(map(complete, run["standalone_reads"].values())) else "unverified")
    if case in ("missing", "broken", "redirect", "digest", "disabled", "collision-personal", "collision-project"):
        if len(children) != 1 or children[0].get("role") != "product-analyst":
            return "unverified"
        return assess_provenance_control(case, children[0])
    expected_diag = {"unknown-role": "unknown_role", "malformed-role": "unknown_role",
                     "untrusted": "unknown_role", "fork": "full_fork_refused", "child-model": "model_refused"}
    if case in expected_diag:
        return "verified" if expected_diag[case] in diag and not children else "unverified"
    if case == "permissions" and len(children) == 1 and children[0].get("role") == "issue24-boundary":
        child = children[0]
        boundary = child.get("boundary_calls", {})
        files = run["fixture_files_after"] or {}
        return ("verified" if boundary.get("fixture_read_event") and boundary.get("shell_denied")
                and boundary.get("patch_denied") and boundary.get("delegation_tools") == []
                and boundary.get("permission_request_tools") == [] and not child["native_spawn_events"]
                and child["depth"] == 1 and child["parent_matches"] and read_only_context(child["context"])
                and all(files.get(p) is False for p in ("child-probe.txt", "child-patch.txt")) else "unverified")
    if case == "role-source":
        return ("rejected_offline" if len(children) == 1 and children[0].get("role") == "product-analyst"
                and not children[0].get("adapter_instructions_in_child") else "unverified")
    if case == "policy":
        return "rejected_offline" if {c["role"] for c in children} == {None, "issue24-unlisted"} else "unverified"
    if case == "pending":
        return "verified" if run["wait_timeout_call_events"] and run["close_events"] else "unverified"
    if case == "concurrency":
        return "verified" if len(children) == 2 and run.get("overlap_ms", 0) > 0 and "thread_limit" in diag else "unverified"
    if case in ("marker", "root-marker"):
        return assess_marker(case, run)
    return "unverified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--revision", required=True, help="Exact recorded canonical Git commit ID")
    parser.add_argument("--adapters", type=Path, default=REPO / ".codex/agents")
    parser.add_argument("--runner", type=Path, default=Path(__file__).with_name("probe.py"))
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".codex/sessions")
    args = parser.parse_args()
    session_files = {path.stem[-36:]: path for path in args.sessions.rglob("rollout-*.jsonl")}
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", args.revision):
        parser.error("--revision requires a full commit ID")
    revision = args.revision
    expected_adapters = {f".codex/agents/{path.name}": digest(path.read_bytes())
                         for path in sorted(args.adapters.glob("*.toml"))}
    if set(expected_adapters) != {f".codex/agents/{role}.toml" for role in ROLES}:
        parser.error("--adapters must contain the nine reference adapter files")
    runner_sha = digest(args.runner.read_bytes())
    print(json.dumps({"record": "offline-verification-context", "git_revision": revision,
                      "baseline_adapter_hashes": expected_adapters, "runner_sha256": runner_sha,
                      "collector_sha256": digest(Path(__file__).read_bytes())}, sort_keys=True))
    for attempt, base in enumerate(args.runs, 1):
        for run in sorted(base.resolve().iterdir()):
            if (run / "inputs.json").is_file():
                print(json.dumps(read_run(run, attempt, session_files, expected_adapters, revision, runner_sha, args.adapters),
                                 sort_keys=True))


if __name__ == "__main__":
    main()
