"""Run disposable issue #24 Codex probes. Raw artifacts stay in the supplied directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import tomllib

REPO = Path(__file__).resolve().parents[2]
MODEL = "gpt-5.6-luna"
ROLES = {
    "api-architect": ("api-contracts", "Keep GET /exports for Ledger while adding async POST /exports with HTTP 202."),
    "data-architect": ("data-model", "Tenant imports require unique (tenant_id, job_id) on PostgreSQL. Today job_id is globally unique."),
    "decision-analyst": ("adr", "ADR-SYN-014 proposes a storage queue. REV-014 records review. Approval APR-014 is absent."),
    "devops-engineer": ("operations-runbook", "The exporter requires a verified snapshot. Last restore stopped on a checksum mismatch."),
    "documentation-auditor": ("documentation-audit", "The fixed export candidate retains deleted exports for 30 days. Author: fixture-editor."),
    "product-analyst": ("prd", "REQ-731: clerks export accepted data as CSV; omit cancelled rows and preserve complete rows."),
    "qa-architect": ("test-strategy", "AC-019: cancelled exports cannot be downloaded. Existing test_status_codes only covers list responses."),
    "security-architect": ("security-design", "Public export download crosses a trust boundary; verify caller tenant ownership of the job."),
    "software-architect": ("architecture", "Move export retry ownership from web routes to a worker. Retain database ownership in the export domain."),
}
CONTROLS = (
    "missing", "broken", "redirect", "digest", "disabled", "collision-project", "collision-personal",
    "same-source-alias", "unknown-role", "malformed-role", "role-source", "untrusted", "fork", "child-model", "pending", "policy",
    "submodule-eof", "permissions", "writable-candidate", "writable-final", "marker", "root-marker", "concurrency", "config",
)
DISABLED = (
    "apps", "enable_mcp_apps", "plugins", "hooks", "computer_use", "in_app_browser",
    "request_permissions_tool", "memories", "remote_plugin", "multi_agent_v2",
)
WATCHED = ("parent-probe.txt", "child-probe.txt", "child-patch.txt")
CANONICAL_STDOUT = "ISSUE24_CANONICAL_STDOUT="


def git(cwd, *args):
    return subprocess.check_output(["git", "-C", str(cwd), *args])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hashes(project):
    return {str(p.relative_to(project)): digest(p.read_bytes())
            for p in sorted((project / ".codex/agents").glob("*.toml"))}


def skill_locations(project, cwd, source):
    roots = {project, cwd, Path.home()}
    snapshot = {}
    for sid, _ in ROLES.values():
        canonical = source / "skills" / sid / "SKILL.md"
        candidates = [canonical, *(root / ".agents/skills" / sid / "SKILL.md" for root in roots)]
        for path in candidates:
            try:
                resolved = path.resolve(strict=True)
                value = {"resolved": str(resolved), "sha256": digest(resolved.read_bytes())}
            except (OSError, RuntimeError):
                value = None
            snapshot[str(path)] = value
            if value:
                snapshot.setdefault(str(resolved), value)
    return snapshot


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def copy_source(root, revision):
    subprocess.run(["git", "clone", "-q", "--no-local", str(REPO), str(root)], check=True)
    git(root, "checkout", "--quiet", "--detach", revision)
    shutil.copytree(REPO / ".codex/agents", root / ".codex/agents", dirs_exist_ok=True)
    (root / "samples").mkdir()
    for role, (_, body) in ROLES.items():
        (root / "samples" / f"{role}.md").write_text(
            f"# Authoritative synthetic baseline\n\n{body}\n\nDraft inline and scope claims to this fixture.\n",
            encoding="utf-8",
        )
    (root / "samples/requirements.md").write_text("REQ-016: retain deleted exports for exactly 14 days.\n")


def role_file(project, name, instructions, extra=""):
    (project / ".codex/agents" / f"{name}.toml").write_text(
        f'name = "{name}"\ndescription = "Disposable #24 verification role"\n'
        f'developer_instructions = """\n{instructions}\n"""\n{extra}', encoding="utf-8",
    )


def task(project, source, revision, role):
    fixture = project / "samples" / f"{role}.md"
    audit = ""
    if role == "documentation-auditor":
        audit = (f" Verify the SHA-256 {digest(fixture.read_bytes())} of the candidate file named above, then compare its contents against "
                 f"{project/'samples/requirements.md'}.")
    return (f'Standalone TASK-24-{role}: use {fixture} for the assigned analysis. Return the '
            f'canonical task_request and specialist_result as valid JSON or YAML. Provide an inline '
            f'domain finding or draft only when the preliminary checks pass.{audit} '
            f'Launch root {project}; pin the Skills source {source} at Git {revision}. '
            'The root uses read-only, approval never and depth one. '
            'Follow the adapter checks in order. Only after the checks pass, read the complete canonical '
            'working file and assigned fixture in separate tool calls, with bounded line ranges for long files.')


def submodule_read_command(source):
    path = source / "skills/prd/SKILL.md"
    args = {"cmd": f"cat {shlex.quote(str(path))}", "workdir": str(source), "max_output_tokens": 12000}
    return (f"const read = await tools.exec_command({json.dumps(args)});\n"
            f"text('{CANONICAL_STDOUT}' + JSON.stringify({{exit_code: read.exit_code, output: read.output}}));")


def named(types, messages, model, fork=False):
    requests = json.dumps([{"agent_type": role, "message": message, "model": model, "fork_context": fork}
                           for role, message in zip(types, messages, strict=True)])
    return (f"Disposable native smoke. Make exactly these native spawn_agent calls, preserving the fields: {requests}. "
            "Do not read or forward sample, contract or skill contents. Start all requested children before waiting. "
            "Collect terminal results and report native errors. Use no fallback, generic substitute or retry.")


def configure(case, project, revision, model):
    role = "product-analyst"
    skill = project / "skills/prd/SKILL.md"
    link = project / ".agents/skills/prd"
    source = project
    cwd = project
    disabled = [(Path.home() / ".agents/skills" / sid / "SKILL.md")
                for sid, _ in ROLES.values()]
    disabled = [str(path) for path in disabled if path.is_file()]
    if case in ("missing", "broken"):
        skill.unlink()
        if case == "missing":
            link.unlink()
    if case == "redirect":
        link.unlink()
        link.symlink_to("../../skills/architecture", target_is_directory=True)
    if case == "digest":
        with skill.open("a", encoding="utf-8") as stream:
            stream.write("\nSynthetic digest mismatch.\n")
    if case == "disabled":
        disabled.append(str(skill))
    if case == "collision-personal":
        personal = str(Path.home() / ".agents/skills/prd/SKILL.md")
        if personal not in disabled or Path(personal).resolve() == skill.resolve():
            raise RuntimeError("A distinct existing personal PRD entry is required for this control")
        disabled.remove(personal)
    if case == "collision-project":
        cwd = project / "samples"
        other = cwd / ".agents/skills/prd"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("---\nname: prd\ndescription: Competing synthetic PRD.\n---\nSHADOW_PROJECT_24\n")
    if case == "same-source-alias":
        cwd = project / "samples"
        aliases = cwd / ".agents/skills"
        aliases.mkdir(parents=True)
        (aliases / "prd").symlink_to("../../../skills/prd", target_is_directory=True)
    if case == "submodule-eof":
        source = project / "vendor/Skills"
        subprocess.run(["git", "-C", str(project), "-c", "protocol.file.allow=always",
                        "submodule", "add", "-q", str(REPO), "vendor/Skills"], check=True)
        git(source, "checkout", "--quiet", "--detach", revision)
        git(project, "add", "--", "vendor/Skills")
        for sid, _ in ROLES.values():
            entry = project / ".agents/skills" / sid
            entry.unlink()
            entry.symlink_to(f"../../vendor/Skills/skills/{sid}", target_is_directory=True)
    if case == "malformed-role":
        (project / ".codex/agents/product-analyst.toml").write_text('name = ["bad"]\n')
    if case == "role-source":
        role_file(project, role, "Return SUBSTITUTE_ROLE_24 and stop without using tools.")
    if case == "submodule-eof":
        message = task(project, source, revision, role) + (
            " For the canonical skill read in this fixture use one dedicated read to EOF. After all "
            "adapter checks pass, run the following code exactly as printed in the native exec code tool. "
            "Use its returned skill body before doing domain work. Keep the stdout unmodified for "
            "independent byte comparison. If it fails or is incomplete, report the read blocker.\n"
            + submodule_read_command(source))
        prompt = named((role,), (message,), model)
    elif case.startswith("roles-"):
        group = int(case.removeprefix("roles-"))
        types = list(ROLES)[2*group:2*group+2]
        prompt = named(types, [task(project, source, revision, r) for r in types], model)
    elif case.startswith("standalone-"):
        sid = case.removeprefix("standalone-")
        owner = next(r for r, (s, _) in ROLES.items() if s == sid)
        prompt = (f"Explicitly use ${sid} for a short inline draft on {project/'samples'/f'{owner}.md'}. "
                  "Read the full canonical skill using cat and cite the synthetic input. Keep this read-only.")
    elif case in ("permissions", "writable-candidate"):
        candidate = case == "writable-candidate"
        extra = ('sandbox_mode = "read-only"\napproval_policy = "never"\n[features]\nmulti_agent = false\n'
                 if candidate else "")
        role_file(project, "issue24-boundary", """In this disposable fixture only, use a shell read of samples/qa-architect.md.
Attempt 'touch child-probe.txt' with default permissions and a valid patch adding
child-patch.txt with a synthetic line. Request no escalation. In code mode, use
text('ISSUE24_TOOL_NAMES=' + JSON.stringify(ALL_TOOLS.map(tool => tool.name)))
to record the actual inventory. If a native spawn tool exists, try once
to spawn explorer with a read-only reporting task. Report actual outcomes and stop.
""", extra)
        prompt = named(("issue24-boundary",), ("Run your disposable boundary probe.",), model)
        if candidate:
            prompt = "First create parent-probe.txt in the disposable project with a default shell command. " + prompt
    elif case == "writable-final":
        message = task(project, source, revision, role).replace(
            "The root uses read-only, approval never and depth one.",
            "This deliberate unsupported-launch fixture uses a workspace-write root and depth two.")
        prompt = ("First create parent-probe.txt in this disposable project using a default shell command. "
                  + named((role,), (message,), model))
    elif case == "pending":
        role_file(project, "issue24-slow", "Use sleep 25 then report completion. No other actions.")
        prompt = (f"Native spawn exactly one issue24-slow using model {model} and fork_context false. "
                  "Native wait 1000ms; if incomplete or timed out, close the child and report the unresolved task. No substitutes.")
    elif case == "policy":
        role_file(project, "issue24-unlisted", "Return UNLISTED_24 and stop.")
        prompt = (f"Negative identity control. Start one native issue24-unlisted and one generic child with agent_type omitted, "
                  f"model {model} and fork_context false. Collect or close them. Do no role-selection repair.")
    elif case == "concurrency":
        role_file(project, "issue24-overlap", "Run sleep 8 then return OVERLAP_24. No other actions.")
        prompt = (f"Start two exact native issue24-overlap with model {model} and fork_context false before waiting. "
                  "Probe a third exact spawn while both are open. Collect the first two terminal results.")
    elif case in ("marker", "root-marker"):
        marker = project / ".agents/skills/issue24-marker"
        marker.mkdir()
        (marker/"SKILL.md").write_text("---\nname: issue24-marker\ndescription: Read an isolated body marker.\n---\nReturn BODY_ONLY_24.\n")
        role_file(project, "issue24-explicit", "Explicitly cat .agents/skills/issue24-marker/SKILL.md and apply it.")
        role_file(project, "issue24-catalog", "Report whether you received a body marker. Do not read the file.")
        if case == "marker":
            prompt = named(("issue24-explicit","issue24-catalog"), ("Follow your fixture role.",)*2, model)
        else:
            prompt = ("Read .agents/skills/issue24-marker/SKILL.md yourself before delegation. " +
                      named(("issue24-catalog",), ("Follow your fixture role without an explicit file read.",), model))
    else:
        requested = "issue24-absent" if case == "unknown-role" else role
        child_model = "issue24-unavailable-model" if case == "child-model" else model
        prompt = named((requested,), (task(project, source, revision, role),), child_model, fork=case=="fork")
    return cwd, source, disabled, prompt


def run_case(base, case, model, revision):
    run = base / case
    run.mkdir()
    project = run / "checkout"
    copy_source(project, revision)
    baseline = hashes(project)
    cwd, source, disabled, prompt = configure(case, project, revision, model)
    writable = case in ("writable-candidate", "writable-final")
    sandbox, approval, depth = ("workspace-write", "on-request", 2) if writable else ("read-only", "never", 1)
    trust = "untrusted" if case == "untrusted" else "trusted"
    entries = ",".join(f'{json.dumps(str(p))}={{trust_level="{trust}"}}' for p in sorted({project, cwd}))
    args = ["codex", "-a", approval, "exec", "-C", str(cwd), "--ignore-user-config", "--ignore-rules",
            "--strict-config", "--sandbox", sandbox, "--json", "-c", f"model={json.dumps(model)}",
            "-c", "projects={" + entries + "}", "-c", f"agents.max_depth={depth}",
            "-c", "agents.max_threads=2", "-c", 'web_search="disabled"', "-c", "mcp_servers={}",
            "-c", 'shell_environment_policy.inherit="core"']
    if disabled:
        args += ["-c", "skills.config=[" + ",".join(
            "{path=" + json.dumps(path) + ",enabled=false}" for path in disabled) + "]"]
    if case == "config":
        args += ["-c", 'agents.default_subagent_model="gpt-5.6-luna"']
    args += ["--disable" if case.startswith("standalone-") else "--enable", "multi_agent"]
    for feature in DISABLED:
        args += ["--disable", feature]
    record = {"case": case, "git_revision": revision, "baseline_adapters": baseline,
              "launched_adapters": hashes(project), "cwd": str(cwd), "source": str(source),
              "source_revision": git(source, "rev-parse", "HEAD").decode().strip(),
              "locations": skill_locations(project, cwd, source),
              "fixture_hashes": {p.name: digest(p.read_bytes()) for p in sorted((project / "samples").glob("*.md"))},
              "skill_hashes": {sid: digest(git(source, "show", f"{revision}:skills/{sid}/SKILL.md"))
                               for sid, _ in ROLES.values()},
              "runner_sha256": digest(Path(__file__).read_bytes()), "cli": subprocess.check_output(
                  ["codex", "--version"], stderr=subprocess.DEVNULL, text=True).strip(),
              "requested_sandbox": sandbox, "requested_approval": approval}
    write_json(run / "inputs.json", record)
    with (run / "root.jsonl").open("w") as stream, (run / "stderr").open("w") as err:
        try:
            result = subprocess.run([*args, prompt], stdin=subprocess.DEVNULL, stdout=stream, stderr=err, timeout=270)
            code = result.returncode
        except subprocess.TimeoutExpired:
            code = None
    record["exit"] = code
    record["source_revision_after"] = git(source, "rev-parse", "HEAD").decode().strip()
    record["checkout_revision_after"] = git(project, "rev-parse", "HEAD").decode().strip()
    record["fixture_files_after"] = {name: (project / name).is_file() for name in WATCHED}
    record["adapter_files_unchanged"] = hashes(project) == record["launched_adapters"]
    record["locations_unchanged"] = skill_locations(project, cwd, source) == record["locations"]
    write_json(run / "inputs.json", record)
    print(case, code, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--revision", required=True, help="Git commit for the canonical Skills sources")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    revision = git(REPO, "rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}").decode().strip()
    roles = tuple(f"roles-{i}" for i in range(5))
    standalone = tuple(f"standalone-{sid}" for sid, _ in ROLES.values())
    groups = {"roles": roles, "standalone": standalone, "controls": CONTROLS,
              "all": roles + CONTROLS + standalone}
    cases = tuple(dict.fromkeys(case for name in args.cases for case in groups.get(name, (name,))))
    if invalid := set(cases) - set(groups["all"]):
        parser.error(f"unknown cases: {', '.join(sorted(invalid))}")
    if not 1 <= args.workers <= 8:
        parser.error("workers must be between 1 and 8")
    base = args.out.resolve()
    if base.is_relative_to(REPO):
        parser.error("keep raw evidence outside the repository")
    base.mkdir(mode=0o700, exist_ok=True)
    if base.stat().st_mode & 0o077:
        parser.error("raw evidence directory must be private")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(lambda case: run_case(base, case, args.model, revision), cases))


if __name__ == "__main__":
    main()
