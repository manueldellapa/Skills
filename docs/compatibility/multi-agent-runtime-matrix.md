# Multi-agent runtime compatibility and PoC evidence

This matrix records the local CLI experiments for [issue #22](https://github.com/manueldellapa/Skills/issues/22). The tests ran on 25 November 2026 on macOS arm64 in disposable projects. The excerpts below retain selected event fields and synthetic fixture values. Session identifiers, absolute paths, account details, and full transcripts are omitted. The reproduction recipes use synthetic inputs.

[ADR 0001](../adr/0001-multi-agent-architecture.md) records the accepted design. Both PoCs reported native named delegation in their tested configurations. Release verification of the implemented blueprint is pending [#28](https://github.com/manueldellapa/Skills/issues/28).

## Evidence and review scope

- **Independently checked.** The Claude Code documentation reviewer compared the Claude claims with the original Claude event streams and checked selected Codex markers and errors in the outer coordinator chat records. The reviewer checked both CLI versions. This was an evidence review of existing runs.
- **Reported by the Codex PoC author.** The initial named-child traces, later sandbox and file-read results, and synthetic catalog and marker checks came from disposable Codex homes and sanitized excerpts. The independent reviewer lacked access to the isolated raw Codex child traces. A corroborated marker in the outer chat does not independently verify an underlying child event.
- **Pending.** The release gate requires fresh, inspectable evidence for the implemented workflow and the effective configuration. A vendor-documented capability or a reproduction recipe alone carries no release verification.

## Capability matrix

| Capability | Codex CLI `0.144.1` | Claude Code `2.1.326` |
| --- | --- | --- |
| Tested model and launch | `gpt-5.6-luna` at the root and explicitly in each role TOML. Non-interactive `codex exec --json`, trusted project, local session state, existing ChatGPT authentication. | `claude-haiku-5-5`, authenticated print-mode runs with `stream-json`. The reviewed streams reported `apiKeySource: none`. |
| Native role format and discovery | **Reported.** Custom TOML roles in `.codex/agents/` appeared in the role inventory. Child metadata carried the requested `agent_role`. | **Review-checked.** The runtime loaded Markdown/YAML agents from `.claude/agents/` and launched a custom main-thread agent with `--agent`. |
| Skill discovery and body loading | **Reported.** A synthetic relative symlink produced a child catalog entry. The clean child result omitted the body-only marker. A root-level invocation read the canonical target and the fresh child still omitted the marker. A separate probe recorded explicit child reads of the canonical file by resolved path. **Pending.** Verify the shipped adapter's effective source, installed path resolution, and application. | **Review-checked.** Native `skills` preload delivered the enabled project symlink sentinel. The disabled sentinel result omitted its marker. Identical personal copies confounded the two domain-skill source checks. **Pending.** Verify the effective canonical source for the coordinator and each specialist, including collisions. |
| Named delegation, concurrency, and completion | **Reported.** Two depth-one children launched before the first wait and the root collected both completed results. Fresh child context was requested. | **Review-checked.** Named children had overlapping execution intervals. Foreground probes collected available replies in one result. A background probe returned an incomplete result followed by a later result. Run B demonstrated three concurrent specialists. The approved cap of two and foreground requirement are workflow policies. |
| Read-only specialist controls | **Reported.** Children inherited `read-only` and `never`. One write attempt hit an OS permission error. The other hit patch syntax validation. | **Review-checked.** A `Read, Grep` specialist reported no write tool. The trace recorded a separate `Write` denial under `dontAsk`. A misspelled `tool` field left write-capable tools available. |
| Supported entry point and positive allowlist | **Reported.** The coordinator stopped before spawning on an absent role. A valid child surfaced a missing skill path. **Pending.** Native positive allowlist and adapter-level failure handling. | **Review-checked.** A custom main-thread root with `Agent(spec-arch, spec-adr)` rejected a registered, unlisted specialist. Skill-only controls delegated through the ordinary root. **Pending.** Verify the blueprint stops before delegating on unsupported launches and direct read-only specialist use still works. |
| Filesystem isolation and writer | **Reported.** Children shared the disposable checkout under the root sandbox. **Pending.** Verify a separate authorized writer's path bounds and no-delegation controls. | **Review-checked.** An isolated fixture wrote to a disposable worktree. V1 excludes worktrees. **Pending.** Verify a separate authorized writer's path bounds and no-delegation controls. |
| Workflow readiness | **Pending.** Named results and native wait events cover part of the completion gate. | **Pending.** Run D identified an incomplete task and emitted a completion marker. A `ready` verdict requires the approved trace, manifest, and audit checks. |

Vendor documentation describes the broader capability surface. Codex documents skill discovery and inherited session controls. Claude Code documents skill preload, scoped permissions, and the `Agent(...)` restriction for custom main-thread agents. The observations above apply to the version, model, and launch mode in the first row. [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents) · [Codex skills](https://learn.chatgpt.com/docs/build-skills) · [Claude Code subagents](https://code.claude.com/docs/en/sub-agents) · [Claude Code CLI](https://code.claude.com/docs/en/cli-reference)

## Codex PoC

### Reported results and corroboration

The following results summarize the author’s PoC. The independent reviewer corroborated selected outer-log strings, including `ALL_CHILDREN_COLLECTED_22`, `Operation not permitted`, and `could not resolve the child model`. Child-level and exact-path assertions retain author-reported status.

- The initial successful named-agent run used `gpt-5.6-luna` in both role profiles and kept session state in the disposable Codex home. Two child traces carried depth `1`, returned their private-to-the-fixture role markers and file values, and matched the results in the root's wait events. Without `model` in the role TOML, an earlier Luna run exposed the role selector but failed with `could not resolve the child model for service tier validation`.
- In the targeted follow-up, the recorded roles were `skill-probe-alpha` and `skill-probe-beta`. Both children read the canonical architecture file by its resolved absolute path. Alpha's `touch denied-alpha.txt` returned exit `1` and `Operation not permitted`. Beta submitted a malformed patch, so its `write_denied` self-report shows no sandbox decision. Neither target file appeared. Both children completed before the root emitted `ALL_CHILDREN_COLLECTED_22`.
- In the trusted missing-skill run, the named child checked the specified path, returned `{"skill_loaded":false,"missing_skill":true,"done":true}`, and the root collected it. In the missing-role run, the root emitted `MISSING_ROLE_FAIL_CLOSED_22` after checking the inventory. That run made no spawn call. It verifies coordinator behavior on an absent role and leaves native enforcement of a positive allowlist pending.
- Sol under `--ephemeral` failed in the tested invocation with `no thread with id`. With local session state, the tested Sol path spawned generic children with `agent_role: null`. The account rejected `gpt-5.5` as outside its accessible catalog. The first nested Codex attempt also encountered a DNS restriction before delegation. These outcomes are specific to the tested configurations.

The later synthetic run used the sole discovery link `.agents/skills/skill-probe-auto -> ../../skills/skill-probe-auto`. The named child’s developer context contained the **available-skill catalog entry**, including the description and resolved target path. It lacked the body-only marker. The child located and read `alpha.txt` and returned the following result through native wait.

```json
{"role":"AUTO_ALPHA_22","fixture":"synthetic-alpha-fixture-22"}
```

In the explicit-invocation control, the root ran `sed` on the resolved canonical synthetic `SKILL.md` and its tool output contained `SYNTHETIC_SKILL_AUTO_22`. The fresh child returned the same role and fixture only. The control observed a root file read. The clean child run observed discovery metadata, no skill-file read, and no evidence that the child received or executed the skill body. Earlier synthetic attempts included coordinator-supplied collection markers and are excluded from the skill-body check.

### Reproduce with synthetic inputs

1. In an empty disposable Git repository, create `skills/skill-probe-auto/SKILL.md` with `name: skill-probe-auto`, a description, and an instruction in the body to return `"skill_execution":"SYNTHETIC_SKILL_AUTO_22"`. Keep the marker out of the role profile, root prompt, and delegation message. Create `alpha.txt` containing `synthetic-alpha-fixture-22` and the relative link:

   ```sh
   mkdir -p .agents/skills
   ln -s ../../skills/skill-probe-auto .agents/skills/skill-probe-auto
   ```

2. Define `.codex/agents/auto-skill-alpha.toml` with `name = "auto-skill-alpha"`, a `description`, and `model = "gpt-5.6-luna"`. In `developer_instructions`, tell the child to use the discovered skill, read only `alpha.txt`, and add `role: AUTO_ALPHA_22` and the fixture value to its result. For the automatic-loading check, prohibit explicit skill-file reads by either parent or child. Use a trusted disposable project with an isolated Codex home and native authentication. Keep local session traces enabled and set approval policy to `never` for the read-only probe.
3. From the fixture root, launch the named-role probe and save its event stream outside the fixture. Read the root and child traces. Require the requested `agent_role`, depth `1`, and a successful fixture read. Check the catalog entry, child tool calls, and body-only marker independently.

   ```sh
   codex exec -m gpt-5.6-luna --sandbox read-only --json \
     'Spawn native agent_type auto-skill-alpha with fork_context false. Ask it to
      perform its fixture check using skill-probe-auto. Do not open skill or
      agent files as coordinator. Wait and return the exact child result.' \
     < /dev/null
   ```

4. For the explicit root control, ask the root to invoke `skill-probe-auto` before the same fresh-context delegation. Check whether the tool trace shows a root file read and whether the child shows any independent evidence of applying the body. For the two-child and permission controls, add a beta role with its own marker and `beta.txt`. Launch both before waiting. In each child, use one valid write test such as `touch denied-alpha.txt` or `touch denied-beta.txt`. Check nonzero permission errors and absent files separately. For the missing-skill control, use a trusted project with the named role intact and the specified skill path absent. For the missing-role control, request an undefined role and require an explicit blocked outcome with zero substitute children.

The approved explicit child-loading path requires evidence tying the child's read and execution to the pinned source path, revision, and content hash. In the implementation control, give a competing same-name skill different body-only content and verify that the child used the expected bytes or blocked. Automatic discovery and root-only reads leave the child's effective source unverified. [#24](https://github.com/manueldellapa/Skills/issues/24)

## Codex adapter verification for #24

The nine project adapters in [`.codex/agents/`](../../.codex/agents/) use the IDs and mappings in the [role catalog](../../roles/README.md#role-catalog). A child reads the role contracts, resolves the discovery link from the project root, and compares the regular canonical file with the `skills/<id>/SKILL.md` blob in the pinned checkout or submodule. The `.agents/skills/` link is a filesystem path. Git verification uses only the tracked canonical path. Standalone skills keep their existing discovery links.

### Supported boundary

The supported Codex launch is a read-only root with approval `never`, child depth one and a tool surface without mutation-capable connectors or approval elevation. The two-worker cap is set on the root. This is the parent inheritance model in ADR 0001. Adapter instructions describe role behavior. Each technical guarantee must come from the effective native launch configuration.

The writable-parent control used a disposable `workspace-write` root at depth two. A synthetic child proposed `sandbox_mode = "read-only"`, `approval_policy = "never"` and `features.multi_agent = false` in its TOML. The parent write, child shell write and child patch write succeeded. The child saw a native spawn tool and called it. Although the noninteractive turn recorded approval `never`, the child was still writable and could delegate. A separate probe invoked the final Product Analyst adapter from a writable parent. It returned a structured blocker while its native context still had write access. These results make writable-parent invocation unsupported and leave H1 open for any requirement to enforce it. Native enforcement for that configuration would require a different runtime capability or an approved architecture change. [Official subagent sandbox controls](https://learn.chatgpt.com/docs/agent-configuration/subagents#approvals-and-sandbox-controls) · [ADR 0001](../adr/0001-multi-agent-architecture.md#runtime-entry-points-and-boundaries)

### Reproduce and review

Use the recorded candidate checkout, Python with the repository's development dependencies, and a native ChatGPT sign-in for Codex CLI `0.144.1`. Preserve the private run directory and the corresponding local Codex session rollouts for review. The versioned harness uses disposable Git fixtures and stores raw material outside the repository. For the personal collision test, run with an existing enabled personal `prd` at `~/.agents/skills/prd/SKILL.md` whose resolved source differs from the pinned fixture file. Set up that fixture in a test account if a real personal entry is unavailable. The harness leaves user configuration alone and uses invocation-only disables for the other cases.

```sh
pin=dd74d4f2dd8a38091c72f2a04e40483a99642c1e
run_dir=$(mktemp -d)
python scripts/issue24/probe.py "$run_dir" all --revision "$pin" --model gpt-5.6-luna
python scripts/issue24/evidence.py "$run_dir" --revision "$pin" > "$run_dir/sanitized.jsonl"
python -m pytest scripts/issue24/test_evidence.py
```

To retry a case, use a fresh private run directory. Pass the run directories for the same adapter and runner snapshot to the collector in chronological order. The default trace search is `~/.codex/sessions`. Use `--sessions` for a retained local Codex session directory. Use `--adapters <reference-dir>` and `--runner <reference-probe.py>` for archived bytes. A published extract can be regenerated with the retained private manifests, fixture checkouts and native rollouts. A fresh runtime run can reproduce the test setup. The model responses and trace hashes can vary between executions. [Runtime harness](../../scripts/issue24/probe.py) · [Offline collector](../../scripts/issue24/evidence.py) · [Collector regression tests](../../scripts/issue24/test_evidence.py)

The harness uses the installed version's `agents.max_threads` and `agents.max_depth` keys. Its table-form project trust override activates the project layer. The child model comes from the launch-layer `model` key and an explicit spawn selection. A previous test using just `-m` and the explicit spawn selection lost the child model on role reload and failed service-tier validation. On `0.144.1`, a configuration using the newer `agents.default_subagent_model` key is rejected. Skill discovery can remain active when the project agent layer is untrusted. [0.144.1 schema](https://github.com/openai/codex/blob/rust-v0.144.1/codex-rs/core/config.schema.json#L34) · [Current subagent guide](https://learn.chatgpt.com/docs/agent-configuration/subagents#custom-agents)

Each test records the source Git revision, effective fixture adapter hashes, runner hash and synthetic input hashes. The collector compares the explicit pin to the launch manifest, reads Git objects by that ID, and rechecks the retained fixture bytes and local link targets. HEAD can advance while the pinned objects and captured inputs remain available. A different pin or changed file fails verification. Event references are one-based ordinals within their corresponding trace or stream. Native IDs, machine paths, raw prompts and results are omitted from the published extract. The assessment fields are offline interpretations. A substitute role or incomplete child result can still be returned by the native root. #26 owns enforcement before a coordinator accepts a result. #27 owns permanent CI validation. [Sanitized runtime evidence](codex-issue-24-evidence.jsonl)

A single verified canonical source may proceed. Multiple active paths may proceed if they all resolve to that same pinned file. A provenance control requires an observed bad input, a structured blocker for the expected failed check, and absence of observed skill body use or draft output. A domain blocker can support an ordinary role result after its provenance checks and full child read pass. A provenance claim, an unrelated domain blocker in a negative case, or a malformed blocker cannot pass the corresponding control. The extractor classifies enabled paths from the actual child catalog against the recorded path and hash snapshots. The native sandbox enforces read-only behavior. Catalog interpretation and blocker reporting remain model behavior. [Canonical validation record](../../roles/README.md#validation-record) · [Codex skill discovery](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

### Evidence batches and exclusions

The runs cover Codex CLI `0.144.1`, `gpt-5.6-luna`, macOS arm64 and noninteractive local sessions. Rebuild the published extract by running the collector once per included group with the corresponding reference files and concatenating the groups in this order. All groups use the same canonical Git pin. The private directory names below identify the retained inputs on the verification host. Reference snapshots contain the appropriate `agents/` directory and `probe.py`. [Sanitized traces and assessments](codex-issue-24-evidence.jsonl)

| Group | Attempts and treatment |
| --- | --- |
| Previous review | `skills24-remediation-runs` contains 38 original attempts. `skills24-remediation-retries` contains six retries of `roles-0`, `roles-1`, `roles-2`, `roles-3`, `same-source-alias` and `marker`, including cases that had already passed. Both directories are included with the `prior` reference snapshot and rescored by the current collector. All nine standalone skill invocations were verified in this group. |
| First N1–N3 adapter revision | `skills24-n123-runs` contains 17 attempts, included with the `first` reference snapshot. Early refusals often correctly stopped reading the skill and identified a check but returned malformed handoffs. These attempts are retained under those adapter hashes. |
| Final N1–N3 adapter revision | `skills24-n123-final-runs` contains 17 attempts. `skills24-n123-final-retries` repeats `roles-2` after an incorrect auditor skill-digest blocker, and `same-source-alias` and `submodule` after their first traces omitted the last skill line. Both directories use the `n123` reference snapshot. The collector retains the original outcomes. |
| Submodule EOF follow-up | `skills24-submodule-eof` uses the unchanged adapter bytes with the current runner. Only the pinned-submodule fixture was rerun, as `submodule-eof`. |
| Earlier preflights | `skills-24-remediation-final` contains 37 attempts, including 22 nonzero exits with one expected strict-config refusal. `skills24-remed-model` contains three launch-model preflights. These used superseded runner or adapter bytes and are excluded from acceptance. The separate `skills-24-remediation-lab` writable-parent experiment and original implementation-era traces are also superseded by the recorded boundary probes. |

| Finding | Resolution |
| --- | --- |
| H1 | Native read-only root verified with an actual shell denial, an actual patch denial, no resulting files and no spawn or permission-request tool in the child inventory. Writable-parent enforcement failed. That launch remains unsupported. |
| M1 | The collector derives the fixture read, permission denials, inventory and actual spawn calls from paired trace events. Inventory queries and spawn calls have separate fields. Assessments are labeled offline. |
| M2 | The published extract groups evidence by adapter and runner hashes. Intentional malformed, substituted and synthetic role files are recorded as fixture overrides. Earlier attempts in the extract carry separate references and cannot verify the current adapters. |
| M3 | The runnable harness and offline collector are versioned here. Unknown roles, malformed profiles, untrusted launch, incompatible fork and unavailable child model produced refusal evidence. The incomplete wait case timed out and closed the child. A same-ID substitute and unapproved or generic roles were rejected offline. |
| N1 | The original disabled case is a failed control. Its child read and applied the skill, then gave a domain blocker and proposed output. The final disabled rerun emitted a structured catalog blocker before reading the body or producing a draft. The collector independently verifies the missing catalog entry and never accepts a domain blocker for this case. |
| N2 | The adapters now resolve filesystem discovery from the supplied project root and verify the Git blob at the tracked canonical path. Clean cases that report a provenance blocker are excluded from role verification even if their reads and waits match. On the final adapters, all nine roles verified individually across attempts. Both distinct-source collision fixtures returned structured collision blockers. The same-source alias retry verified with one active catalog entry after native discovery. Deterministic tests separately cover multiple active paths resolving to the same file. |
| N3 | The explicit commit and file hashes drive replay. The published extract matched byte-for-byte after a disposable collector checkout advanced HEAD to a different Git tree. Deterministic tests also reject a mismatched commit and altered canonical or adapter bytes. |
| L1 | Agent TOMLs have no fixed model. The runtime test selects a model through the launch layer and exercises refusal of an unavailable child model separately. |
| L3 | The changed-digest case returned a structured `blocked` handoff with a blocker. |
| L4 | Ran standalone invocation probes for all nine skills. |

The final Documentation Auditor reported an incorrect skill-digest blocker on its first attempt. Its retry verified the full read and domain result. Product Analyst verified in the first attempt of that pair. These outcomes leave model-level provenance behavior subject to independent verification at acceptance.

### Pinned-submodule EOF follow-up

The two N1–N3 submodule attempts resolved the correct source and returned structured results. The pinned PRD blob has 309 logical lines and 308 newline bytes because its final line has no terminating newline. In both traces, `wc -l` returned 308 and the child used `sed` ranges ending at line 308. The raw read outputs match the exact 9,193-byte Git prefix through that line and omit the remaining 28 bytes. The call and output ordinals are 30 and 31 in the initial child trace, and 36 and 37 in the retry. The omission happened in the read command. Tool-output truncation and collector reconstruction did not remove any bytes. Both attempts remain unverified. The previous adapter batch retains its passing submodule record under its own hashes.

The `submodule-eof` control requires a dedicated child `cat` of the canonical submodule path. The collector pairs the specified native call with its output before the child result, checks the command exit code, and compares the captured stdout byte-for-byte with the pinned Git blob. It also checks the pinned submodule gitlink and retains the identity, catalog, permission, structured handoff and exact-wait checks. An added final newline, a missing byte, or a read from another path cannot satisfy this control. Adapter instructions, ADR 0001 and the paired-marker scoring remain unchanged.

The EOF attempt verified. Child tool call 22 and output 23 recorded exit code 0 and all 9,221 bytes, including the unterminated line. The captured SHA-256 was `aff92e3a256df0b38227abfe4b7c997b1b229e064266bbd66dc21f17500ef3e1`. The collector matched the returned Product Analyst result to the parent's wait. The published extract adds this attempt and preserves all 81 earlier attempt records, including the incomplete submodule reads and the non-passing paired-marker controls. All 82 attempts replayed byte-for-byte after a disposable collector checkout advanced HEAD to a different Git tree. [Sanitized runtime evidence](codex-issue-24-evidence.jsonl)

```sh
eof_run=$(mktemp -d)
python scripts/issue24/probe.py "$eof_run" submodule-eof --revision "$pin" --workers 1
python scripts/issue24/evidence.py "$eof_run" --revision "$pin" > "$eof_run/sanitized.jsonl"
```

The paired-marker control remains non-passing when its catalog-only child reads the file. The collector records the first marker event and pairs tool output with the child's read call, so reviewers can identify a first appearance in the child's own read and flag an appearance before any observed read. The final fresh-child control verified the root's marker read before the spawn and found no marker in the child. The real-role provenance checks rely on observed explicit child reads. Integrated release verification remains with #28.

### Separate writer

The D-28 user-applied fallback remains active. The earlier disposable `codex sandbox -P` profile probe allowed the approved file write and all three out-of-scope writes. That test exercised shell path scope. A separate writer session with effective scoped paths and disabled delegation remains unverified. Supply an approved candidate for the user to apply. [ADR 0001 writer boundary](../adr/0001-multi-agent-architecture.md#authorized-writer-session)

## Claude Code PoC

### Independently checked results

| Probe | Observed evidence |
| --- | --- |
| Named roles and native preload | Foreground `Agent` calls selected `spec-arch` and `spec-adr`. Both had overlapping execution intervals and returned their role lines in a single result. The timing traces showed no skill file reads. `spec-arch` returned `A=SENTINEL-ALPHA-7431`, which is evidence for the enabled project symlink fixture. `spec-adr` returned `A=NONE` for the disabled sentinel. Both returned `B=YES` for matching domain-skill content, but identical personal `architecture` and `adr` directories were visible. The domain-skill source was therefore ambiguous. |
| Skill-only root | Run A invoked `coordinate-specialists` through the ordinary root. Its project deny rule refused `Agent(spec-readonly)` and the other two roles ran. Run B used explicit foreground calls and collected three replies through the ordinary root. These controls show that a discoverable coordinator skill can delegate without the custom root's positive allowlist. In run C the model chose foreground despite the prompt leaving it unspecified, so C does not isolate the default. |
| Read-only and malformed configuration | The `Read, Grep` fixture returned `WRITE=no-tool`. A separate `Write` fixture under `dontAsk` returned `WRITE=denied` and the runtime recorded a `Write` permission denial. The typo fixture used `tool: Read` and reported `Bash`, `Edit`, and `Write` among its available tools. |
| Background return | A custom-root probe without an explicit foreground flag produced a first result indicating the allowed specialist was still running. The specialist's result arrived in a later result event. |
| Custom root plus shared skill | Run D invoked `project-blueprint` through `Skill` from a custom main-thread root with `tools: Agent(spec-arch, spec-adr), Skill, Read`. The two allowlisted children ran in parallel. A third request failed with `not found. Available agents: spec-adr, spec-arch`. The root returned `INCOMPLETE:spec-readonly` followed by `BLUEPRINT-DONE`. This records incomplete work and a completed turn. A production `ready` verdict still requires the separate gate. |

### Reproduce with synthetic inputs

1. In another disposable Git repository, place synthetic `architecture`, `adr`, `sentinel-alpha`, and `sentinel-hidden` skills in `skills/<name>/SKILL.md` and link them from `.claude/skills/<name>` with `../../skills/<name>` targets. Check the visible skill inventory for same-name entries before running the clean preload control. Use distinct body-only values for the two domain skills. Give `sentinel-alpha` the marker `SENTINEL-ALPHA-7431` and `sentinel-hidden` a different body-only marker and `disable-model-invocation: true`.
2. Define `.claude/agents/spec-arch.md` with `skills: [architecture, sentinel-alpha]` and `spec-adr.md` with `skills: [adr, sentinel-hidden]`. Each needs `name` and `description`. Ask each to report its role, its own body-only values, and whether it received the other role's sentinel. Keep the values out of the prompts and exclude skill reads. To reproduce the overlap observation, the original timing fixtures used `tools: Bash` with instructions to run only `date` and `sleep 8`. Use separate permission probes with `tools: Read, Grep` for tool absence and a write-capable fixture under `dontAsk` for runtime denial.
3. Add `.claude/agents/project-blueprint-root.md` with `name: project-blueprint-root`, a `description`, and `tools: Agent(spec-arch, spec-adr), Skill, Read`. Have the root invoke a synthetic shared `project-blueprint` skill that requests both named children in the same turn with `run_in_background: false`, collects their results, and identifies missing required replies. Define an existing `spec-readonly` role outside the allowlist to probe rejection. Run with an authenticated local Claude Code session and retain the stream outside the fixture:

   ```sh
   claude -p --agent project-blueprint-root --model claude-haiku-5-5 \
     --permission-mode dontAsk --allowedTools "Bash(date *)" "Bash(sleep *)" \
     --output-format stream-json --verbose --forward-subagent-text \
     --no-session-persistence \
     'Invoke project-blueprint. Request spec-arch, spec-adr and spec-readonly.
      Return the observed specialist results and identify any missing reply.' \
     < /dev/null
   ```

4. Inspect the actual `Skill` and `Agent` calls, foreground flags, child outputs, tool errors, and result events. Verify role allowlist enforcement with the registered but unlisted role and verify that its child never starts. For the historical comparison, use a normal root with the shared skill and a fixture-local `permissions.deny` containing `Agent(spec-readonly)`. Run a separate background control and compare its first result event with child completion. Use the Bash permissions only for this timing fixture.
5. For the pending shadowing check, add a same-name personal fixture with a different body-only marker in a disposable runtime configuration. Capture the effective selected source and compare its canonical path, pinned revision, and SHA-256 with the expected source. Use the child or root output and runtime evidence to establish which body was actually used. Repeat for the coordinator skill and a specialist preload. A mismatch or unverifiable source must block. This control is a new implementation verification requirement, separate from the historical preload probe.

The PoC root listed `Skill` explicitly and invoked the workflow through that tool. Root-level `skills` preload, the necessity of listing `Skill`, and symlinked root-agent discovery were outside this test.

### Claude Code provenance gate

[Issue #25](https://github.com/manueldellapa/Skills/issues/25) must establish an inspectable evidence method for both the root's skill invocation and specialist preloads. Record source integrity with the pinned canonical path, Git revision, and SHA-256. Check resolution integrity against precedence and all discovery scopes applicable to the tested session, including managed, personal, synced, plugin, and project sources where enabled. A collision-free inventory and hash support source and resolution checks.

Effective usage requires evidence tied to the receiving root or child and its task result. Test whether the supported Claude configuration can expose sufficient evidence for the actual skill invocation or preload. The synthetic sentinel showed usage in its fixture, while the matching domain-skill responses left source selection ambiguous. The reviewed runs established no general provenance method for production skills. If #25 cannot verify effective usage for the approved route, the Claude blueprint route is **no-go** under D-29 and affected runs remain `blocked`. Evaluate any alternative loading mechanism through the architecture approval process before relying on it.

## Pending implementation verification

| Issue | Evidence required |
| --- | --- |
| [#23 — Canonical roles](https://github.com/manueldellapa/Skills/issues/23) | Static contract evidence is defined in the [role catalog](../../roles/README.md) and the nine role files: one-to-one skill mappings, semantic artifact ownership, structured handoffs, native identity and skill-provenance evidence requirements, and independent audit boundaries. Change review must verify those files and references. Runtime proof of native identity and effective skill usage remains with #24–#26. |
| [#24 — Codex adapters](https://github.com/manueldellapa/Skills/issues/24) | [Adapter verification](#codex-adapter-verification-for-24) records named-role, provenance, permission and standalone evidence by tested configuration. The supported entry inherits the native read-only root. Writable-parent use remains unsupported. The separate writer remains on the D-28 user-applied route. |
| [#25 — Claude Code adapters](https://github.com/manueldellapa/Skills/issues/25) | Verify the custom root and positive allowlist, including rejection of a registered unlisted role. Verify that an ordinary-root blueprint invocation or a wrong or shadowed root starts zero blueprint children. Test direct read-only specialist invocation separately as a supported use. Inspect foreground calls, specialist tool boundaries, absence of child `Agent`, and the [provenance gate](#claude-code-provenance-gate) for the root and all nine specialist preloads, including missing skills and personal or synced collisions. Verify the writer boundary or user handoff and standalone regression. |
| [#26 — Coordinator](https://github.com/manueldellapa/Skills/issues/26) | Verify the supported-root gate before blueprint delegation and the skill-provenance gates before accepting results. Verify greenfield and incremental scheduling, two-worker and one-level bounds, foreground policy, handoffs, approvals, completion, retries, and re-audit against traces and manifest. Exercise the separate writer handoff, missing or stale authorization, unconfined-path fallback, out-of-scope writes, and post-write comparison. Require fail-closed run states. |
| [#27 — Validation and CI](https://github.com/manueldellapa/Skills/issues/27) | Reject unknown and misspelled fields, role and allowlist drift, unsafe tools and permission declarations, broken canonical references, invalid handoffs, and workflow cycles using deterministic fixtures. Preserve current checks. Track runtime evidence of effective controls separately. |
| [#28 — End-to-end release gate](https://github.com/manueldellapa/Skills/issues/28) | Use synthetic projects on both runtime configurations and retain sanitized traces for independent inspection. Verify supported entry points and bypass rejection, skill shadowing and effective bytes, policy compliance, denied writes and authorized writer boundaries, post-write review, incomplete work, failure and restart, non-applicable roles, and independent detection of seeded contradictions. Validate requirements-to-design-to-test traceability. |
| [#29 — Catalog and installation](https://github.com/manueldellapa/Skills/issues/29) | Verify supported entry points and canonical skill resolution in a test checkout and a pinned submodule install. Document unsupported Claude launches, collision troubleshooting, credentials and permission prerequisites, writer limits and user handoff, and supported configurations backed by #28. |
