# Aya and Agent-Harness — long-term plan

Drafted 2026-12-08 by the harness planner from a ChatGPT review of the project (kept outside the repo) and the code of both repositories; reviewed by the head agent. The two security gaps in "Gaps that change the plan" were re-checked by hand.

## 1. Where we are

Aya is a working desktop assistant. Agent-Harness is a separate coding tool and reusable runtime library. They already share some infrastructure. They do not yet form one service used by every client.

This plan treats the ChatGPT review as proposal material. Its mockups, example runs, estimates, and descriptions of future features are not implementation evidence.

Agent-Harness is checked out next to this repository (`../Agent-Harness` from the repo root).

### Aya today

| Area | Verified state | Source |
|---|---|---|
| Desktop | React and Tauri app. The active app routes are chat and library. | [App.tsx](../../apps/desktop/src/App.tsx), [Tauri configuration](../../apps/desktop/src-tauri/tauri.conf.json) |
| Backend | FastAPI starts memory processing, document processing, reminders, task execution, research scheduling, and the speech supervisor. | [main.py](../../backend/app/main.py) |
| Streaming | Chat, agent replies, and task events have SSE clients. | [sse.ts](../../apps/desktop/src/lib/sse.ts), [agent routes](../../backend/app/api/agent/routes.py), [task routes](../../backend/app/api/tasks.py) |
| Durable tasks | Aya has its own task worker, lease renewal, waiting states, and completion delivery. | [task_worker.py](../../backend/app/services/task_worker.py) |
| Research | Deep research includes model-written synthesis with a separate support review. It is beyond the “next feature” described in the older project overview. | [research_synthesis.py](../../backend/app/agents/research_synthesis.py) |
| Harness adoption | Scheduled research uses `agent_harness.core.EventStore` and `Worker`. Aya’s task worker still executes the resulting research tasks. | [research_schedule.py](../../backend/app/services/research_schedule.py) |
| Career S1 | Profile-backed CV rendering and tailoring exist. Outputs include versioned documents and validation reports. | [career service](../../backend/app/career/service.py), [career API](../../backend/app/api/career.py) |
| Browser S2 and partial S3a | A Chrome extension scans and fills forms. Repeatable-section reconciliation and custom widget handlers are under development. | [browser extension](../../apps/browser-extension/), [sections.ts](../../apps/browser-extension/src/form/sections.ts), [career plan](../../docs/career/PLAN.md) |
| Models | Code defaults match the approved Aya models: `cx/gpt-6.1-sol` for answers and `cx/gpt-6-luna` for routing. | [config.py](../../backend/app/core/config.py), [AGENTS.md](../../AGENTS.md) |

### Agent-Harness today

The separate repository already contains:

- The `ah` CLI, coding pipeline, worktrees, tests, review, and shipping commands.
- Official CLI worker adapters for Codex and Claude Code.
- A native API agent loop.
- MCP tools, durable events, timers, approvals, project memory, and usage accounting.
- An always-on service and a token-protected local web interface.

Sources: [README](https://github.com/vutl/Agent-Harness/blob/main/README.md), [CLI](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/cli.py), [MCP server](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/mcp.py), [pipeline](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/pipeline.py), and [web service](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/web.py).

Important limits remain:

- `ah chat` runs its own local agent loop. It is not yet a terminal client attached to the service.
- The web interface polls JSON state. It does not yet provide the proposed shared execution event stream.
- The core agent executes tool calls sequentially. Generic child tasks and bounded fan-out are still future work.
- Worktrees separate Git changes. The native harness shell runs an ordinary subprocess. Its working directory and permission checks do not provide OS isolation.

Sources: [CLI chat](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/cli.py), [web client](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/web/app.js), [core agent](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/core/agent.py), [core tools](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/core/tools.py).

### Gaps that change the plan

**Authentication is incomplete.** Aya has no general authentication layer. Browser endpoints require a pairing token and a local Host header. Career endpoints do not use that dependency. CORS is not authentication. The token principle in the assistant tools plan is therefore only partly implemented. Sources: [main.py](../../backend/app/main.py), [browser pairing](../../backend/app/browser/pairing.py), [browser API](../../backend/app/api/browser.py), [career API](../../backend/app/api/career.py), [assistant tools plan](../../docs/handoff/13-ASSISTANT-TOOLS-PLAN.md).

**Harness reliability fixes have not automatically reached Aya.** The career plan marks H1 and H2 complete. The separate harness source contains schema-checked verdicts and worker heartbeats. Aya still pins `v0.4.0`; that tag’s worker lacks the newer heartbeat implementation. Release and adoption must be explicit. Sources: [career plan](../../docs/career/PLAN.md), [pipeline](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/pipeline.py), [worker](https://github.com/vutl/Agent-Harness/blob/main/src/agent_harness/core/worker.py), [Aya dependency](../../backend/pyproject.toml).

**The old harness still exists inside My-Agent.** Its worktree setup links `backend/.env` and `data` into coding worktrees. That conflicts with the required separation between coding and personal data. Fixing the separate harness does not fix this old implementation. Source: [legacy pipeline](../../tools/harness/pipeline.py).

**The browser boundary is not yet generic.** Browser value and entry modules import career profile types. The API also calls the career service. These are useful application adapters, but they must be separated from reusable browser infrastructure before extraction. Sources: [values.py](../../backend/app/browser/values.py), [entries.py](../../backend/app/browser/entries.py), [browser API](../../backend/app/api/browser.py).

### Conversation proposals that are not present yet

| Proposal | Current position |
|---|---|
| One service for desktop, terminal, web, VS Code, and phone | Partial foundations exist. Aya and harness still have separate execution paths and state. |
| Harness-only strict mode | No verified end-to-end enforcement across frontend tools and worker engines. |
| Quick, Standard, Deep, 100x, and Auto coding profiles | Not implemented as a shared coding profile contract. Research depth settings are a separate feature. |
| Unified execution trace tree | Logs and tool events exist. A durable cross-client tree with execution provenance is still needed. |
| Persistent agent manager | Sessions, memory, and timers exist. A general agent identity and lifecycle manager does not. |
| Dedicated harness VS Code extension | Not present in the inspected repositories. The Claude Code plugin is a different integration. |
| iPhone PWA and native companion | Not present. |
| Remote worker fleet | Not present. A private network does not itself provide worker dispatch or recovery. |
| Verified Windows support | Not established. Aya includes macOS-specific tools and sandbox code. |
| Complete Career S3b–S6 | Planned. S1 and S2 exist; S3a is partial. |
| H3–H6 | Planned, with the dependency gates described below. |

The documentation has different ages. [PROJECT-OVERVIEW.md](../../docs/PROJECT-OVERVIEW.md), [01-ARCHITECTURE.md](../../docs/handoff/01-ARCHITECTURE.md), and [10-AGENT-HARNESS.md](../../docs/handoff/10-AGENT-HARNESS.md) remain useful context. Current code and the newer [status snapshot](../../docs/handoff/00-STATUS.md) take precedence.

## 2. Target architecture

### One runtime, several clients

Use one authoritative service for a deployment. Clients submit work and display state. They do not own independent schedulers, approval logic, or execution pipelines.

```text
Aya desktop · Aya web/PWA · harness terminal · harness web · VS Code
                              |
                  Authenticated service API
                  Commands · snapshots · events
                              |
                    Agent-Harness runtime
          Tasks · leases · approvals · budgets · scheduling
                              |
          +-------------------+-------------------+
          |                   |                   |
     Coding workers       Aya services       Browser worker
     Repo context         Personal context   Activated tab
     Worktrees            RAG and career     Scoped actions
```

“One runtime” means one authority for task ownership and lifecycle. It does not require one process, one database, or unrestricted access between capabilities.

The standalone harness must remain usable without Aya. In an Aya deployment, its clients and Aya’s clients use the same runtime contracts and task identities.

Start on one host. Add remote workers only after local ownership, cancellation, and recovery are reliable.

### Repository ownership

| Repository | Owns | Boundary |
|---|---|---|
| **Agent-Harness** | Generic execution contracts, events, leases, approvals, budgets, usage, worker adapters, coding workflows, CLI/TUI, harness web UI, MCP, and harness VS Code extension. | No imports from Aya. No personal profile, email, career, or library logic. |
| **My-Agent / Aya** | Persona, personal conversations and memory, RAG, research evidence, career logic, connectors, Live2D, voice, and Aya clients. | Domain handlers use runtime contracts. They retain control of domain validation and data. |
| **Possible Browser-Harness** | Semantic page observations, element references, state versions, component handlers, reconciliation, action verification, and browser transport. | No career profile imports, job ranking, CV tailoring, or personal memory. |

Keep browser work in My-Agent until independent use cases prove the boundary. Move career-to-form mapping into an Aya adapter first. Extract a package before creating another independently managed product.

### Persistent agents and temporary subagents

A persistent agent is a durable configuration and responsibility. It has a scoped memory store, subscriptions, schedules, permissions, and budgets. It wakes on events. Idle state must make no model calls.

A temporary subagent belongs to one task. It receives a bounded context, child budget, deadline, and artifact destination. It cannot inherit broader permissions than its parent. Its lifetime ends with the task.

Begin with the existing Aya identity and coding sessions. Add separate Career or Research identities only when they need independent schedules or memory. A role label alone does not justify another persistent agent.

### Data and permission separation

Coding context must not see personal memory, email, career profiles, private documents, or browser sessions.

Enforce this through:

- Separate stores and authorization scopes for coding, personal assistant, research, and career work.
- Worker processes with access only to the selected repository, task artifacts, and disposable test data.
- No production data or credential symlinks in worktrees.
- No personal memory or connector tools in coding worker tool registries.
- Scoped artifact access checked on every read.
- Server-side filtering of events, search results, logs, and notifications.
- Explicit, limited transfers when a task needs approved information from another domain.

A coding worker changing Aya should use fixtures. It should not load the live career profile to test career code.

Credentials stay with the service or a dedicated broker. Workers receive only the capability needed for an approved action. Browser cookies stay in the user’s browser.

Prompt rules and environment scrubbing are insufficient for this boundary. Arbitrary code execution needs an OS-enforced boundary or a separate worker account or container.

### Shared contracts

Define these contracts before adding more clients:

| Contract | Required content |
|---|---|
| Task and run | Stable IDs, namespace, owner, status, parent, execution profile, and cancellation state. |
| Events | Ordered IDs, schema version, replay cursor, provenance, visibility, and artifact references. |
| Approval | Exact action, resource version, expiry, deciding device, and an atomic decision. |
| Artifact | Owner, namespace, media type, content hash, and access policy. |
| Budget | Parent and child allocation, usage, reservations, deadline, and allowed fallback routes. |
| Capability | Domain, required permissions, supported platform, and available worker. |
| Browser action | Activated origin, element reference, state version, precondition, and verified outcome. |

During migration, adapters may expose existing Aya tasks. Each task must still have one executor and one authoritative state store. Never run both schedulers for the same migrated capability.

Aya keeps `cx/gpt-6.1-sol` for answers and `cx/gpt-6-luna` for routing. Harness coding roles remain separately configured. Harness fallback policies must not change Aya’s model policy.

## 3. Delivery phases

The phases give the default order. They are not a global stop-the-world migration.

Career and browser work continue through vertical slices. Client work uses shared contracts and fixtures while domain work proceeds.

All sizes below are **rough engineering estimates**. They exclude waiting for credentials, hardware, distribution, and extended field testing. Re-estimate after each phase.

### Dependency gates from the career plan

The following gates preserve [docs/career/PLAN.md](../../docs/career/PLAN.md).

| Slice or package | Dependency and consequence |
|---|---|
| **S3b** | Adds normalized job intake, grounded answers, confirmed mapping cache, and application state. It provides the first application contract for new clients. |
| **S4** | Adds the Career workspace. It can develop beside terminal, web, and IDE clients. |
| **S5** | Adds scheduled discovery and ranking. It is the earliest planned point for moving Aya task execution onto the harness. |
| **S6** | Adds reviewed multi-step application completion and receipt reconciliation. It does not authorize automatic submission. |
| **H3** | Async-friendly wrapper around the synchronous core. Do it when task-worker migration needs it, not before S5. |
| **H4** | Bounded fan-out/fan-in and child budgets. Do it when S5 needs concurrent job pipelines. |
| **H6** | Verification properties and a ledger that becomes stale after code changes. Start after S3b. |
| **H5** | Declarative workflows. Consider only after S6 demonstrates repeated workflow shapes. |

H6 intentionally comes before H5. Their numbers are package identifiers, not execution order.

### Phase 0 — Establish a safe baseline

**Goal:** Know which execution paths are supported and what data they can access.

**Concrete deliverables:**

- Inventory legacy harness commands, the separate `ah` package, MCP entry points, and active integrations.
- Release the H1/H2 fixes and update Aya’s dependency through a checked upgrade.
- Replace production-data links with isolated fixtures: both `tools/harness/pipeline.py` and this repo's `.agent-harness/config.toml` (`link = ["backend/.env", "data", ...]`) put personal data and secrets inside coding worktrees.
- Put the `/career/*` routes behind the same local Host check and token as `/browser/*` (today they have neither, so a DNS-rebinding page could read the profile).
- Choose one maintained coding pipeline. Preserve needed evaluation helpers through adapters.
- Record source versions and migration rollback steps.

**Must exist first:** Access to both checkouts and their existing checks. No dependency on S3b–S6 or H3–H6.

**Done when:** Aya’s scheduled research still runs after the dependency update. Coding checks use disposable data. A worker cannot read sentinel files placed in personal data locations.

**Rough size:** Several days to one week.

### Phase 1 — Shared service API and authentication

**Goal:** Establish the service boundary that every client will use.

**Concrete deliverables:**

- Versioned commands for sessions, tasks, runs, approvals, cancellation, artifacts, and usage.
- Snapshot reads and a durable event stream with reconnect support.
- Device pairing, credential revocation, and namespace authorization.
- Authentication for Aya’s sensitive endpoints, including career endpoints.
- A generic harness service layer with Aya adapters.
- Atomic approval decisions tied to the action and resource version.
- Host and origin validation, plus CSRF protection where cookie sessions are used.

**Must exist first:** Phase 0. Use existing synchronous workers behind adapters. H3 is not required. Define the application contract with S3b; do not wait for S4–S6.

**Done when:** Desktop and a second test client see the same task. Reconnect restores its state. Missing, revoked, and wrong-scope credentials are rejected. Concurrent approval attempts produce one accepted decision.

**Rough size:** One to two weeks.

### Phase 2 — Terminal and responsive web clients

**Goal:** Make the harness useful without a conversational coding frontend controlling it.

**Concrete deliverables:**

- A terminal interface for task submission, attachment, progress, diff, tests, approvals, usage, and cancellation.
- A responsive harness web interface using the same API.
- A shared client library for authentication, events, and reconnect.
- Clear coding and personal workspace selection.
- Continued support for existing `ah` commands.

**Must exist first:** Phase 1. S3b and S4 can add career views through their contracts. H3–H6 and S5–S6 are not prerequisites for the coding client.

**Done when:** A task started in terminal can be inspected and approved in web. Closing either client does not cancel it. Reattachment shows the same run and artifacts without creating duplicate work.

**Rough size:** One to two weeks.

### Phase 3 — Strict mode, execution profiles, and bakeoffs

**Goal:** Make orchestration ownership enforceable and measure which strategies help.

**Concrete deliverables:**

- A harness-only frontend mode. It can discuss and prepare tasks, but cannot edit files, execute implementation commands, or launch native subagents.
- Separate executor permissions. Frontend restrictions must not prevent approved workers from doing their work.
- Recorded engine, model, role, parent run, workspace, skill version, and orchestration source.
- Explicit `unknown` or `unobserved` markers where a worker engine does not expose internal activity.
- Profile configuration and centralized budget admission.
- H6 verification for selected stateful components.
- Controlled coding-agent comparisons.

| Profile | Recommended behavior |
|---|---|
| **Quick** | Bounded single-worker change with relevant checks. |
| **Standard** | Plan, implementation, tests, and independent review. |
| **Deep** | More investigation and review for migrations or sensitive changes. |
| **100x** | Selected properties, evidence coverage, and stale-evidence checks. It remains inside harness orchestration. |
| **Auto** | Chooses a profile under policy. Enable as default only after evaluation. |

Compare native Claude Code, native Codex, the current integration, harness-owned orchestration, and selective verification. Use the same repository snapshot, task brief, hidden acceptance criteria, and declared resource limits.

Measure completion, regressions, human intervention, tokens, quota consumption, elapsed time, review findings, and maintainability. Report unavailable engine usage as unknown.

**Must exist first:** Phase 1 contracts and Phase 2 evidence views. Strict-mode work can start earlier. H6 waits for S3b. Parallel execution stays disabled until H4 exists.

**Done when:** Tests show that the strict frontend cannot bypass delegation through another write or execution tool. Workers retain their intended permissions. Required evidence becomes stale after relevant code changes. A published bakeoff report supports the chosen defaults.

**Rough size:** Two to four weeks.

### Phase 4 — Thin VS Code extension

**Goal:** Keep the IDE workflow while Agent-Harness owns execution.

**Concrete deliverables:**

- Chat and task submission.
- Explicit context selection from files and editor selections.
- Profile selection, run progress, agent tree, diff, test results, and artifacts.
- Approval, cancellation, and reconnect.
- Visible service, project, namespace, and execution mode.
- No provider credentials or orchestration loop in the extension.

**Must exist first:** Phase 1 API and Phase 3 execution policy. Reuse Phase 2 client code. H6 evidence is shown when available. S4–S6 and H3–H5 do not block the MVP.

**Done when:** An IDE task appears in terminal and web. Reloading the editor preserves attachment. Approval and cancellation affect the same server-side run. The extension cannot write outside the chosen execution path.

**Rough size:** One to two weeks.

### Phase 5 — Runtime consolidation and persistent agents

**Goal:** Share execution infrastructure where real workloads need it.

**Concrete deliverables:**

- H3 when S5 requires Aya task-worker migration.
- H4 for bounded concurrent job pipelines, with child budgets and parent cancellation.
- Persistent agent records with scoped memory, schedules, permissions, and pause controls.
- Migration of one capability at a time.
- Recovery tests for lost leases, interrupted workers, and uncertain side effects.
- A reconciled activity view over migrated and legacy tasks.

**Must exist first:** Phases 0–1 and S5 demand. H3 precedes the relevant migration. H4 is required before concurrent child tasks. Use H6 on lease, approval, and budget logic. H5 remains deferred until after S6.

**Done when:** A migrated workload has one executor. Restart recovers it without duplicate local results. Child work stays within its parent allocation. Parent cancellation reaches children. Idle persistent agents make no model calls.

**Rough size:** Two to four weeks for the first migration and agent-management slice.

### Phase 6 — Private remote access

**Goal:** Control the same service from another device.

**Concrete deliverables:**

- One chosen host with service startup, backups, health checks, and recovery instructions.
- A private-network gateway, with Tailscale as the recommended initial transport.
- HTTPS, device revocation, access rules, and audit records.
- Remote access to task state, artifacts, and approvals.
- Explicit handling of host sleep and unavailable execution capabilities.

Keep raw backend services on loopback. Expose only the authenticated gateway through the private network.

**Must exist first:** Phase 1 authentication and Phase 2 clients. Phase 5 is required for migrated persistent-agent features, but simple remote access need not wait for H3 or H4. S6 submission actions remain tied to an active browser and user click.

**Done when:** An enrolled device can connect. A revoked device cannot. No backend endpoint is publicly reachable. A network interruption does not duplicate a command or approval. Host unavailability is shown clearly.

**Rough size:** One to two weeks.

### Phase 7 — iPhone PWA

**Goal:** Provide phone access before building a native application.

**Concrete deliverables:**

- Installable responsive Aya web client.
- Chat, tasks, progress, artifacts, and approval review.
- Reconnect and foreground state refresh.
- Minimal local caching, with clear logout and cache removal.
- Notification experiments after the core flow is reliable.

The phone is a client. Work continues on the host after the phone closes. Do not depend on phone background execution for task progress.

**Must exist first:** Phase 2 responsive UI and Phase 6 secure access. S4 supplies career views. S6 still requires user-controlled submission. H3–H6 are required only for capabilities already depending on them.

**Done when:** A task started on desktop can be reviewed from an actual iPhone. Closing and reopening the PWA restores current state. An offline or stale screen cannot approve a changed action. Sensitive responses are absent from persistent caches by default.

**Rough size:** One to two weeks.

### Phase 8 — Native companions, only for proven gaps

**Goal:** Add native features that the PWA cannot provide well enough.

**Concrete deliverables:**

- A recorded list of PWA limitations.
- A small native companion if those limitations justify maintenance.
- Secure device credentials, links, notifications, or share integration as needed.
- Reuse of the shared API and client contracts.
- Continued access through the web client.

**Must exist first:** Phase 7 field use. No dependency on H5. Keep career features aligned with S4–S6 rather than implementing a second career workflow.

**Done when:** Each native feature addresses a documented gap. It controls the same tasks and approvals. Distribution, update, and credential-revocation procedures have been tested.

**Rough size:** Two to four weeks for a narrow companion.

### Phase 9 — Windows support

**Goal:** Support Windows in stages.

**Concrete deliverables:**

- First, a Windows client connected to the existing host.
- Then, a Windows coding worker if local execution is needed.
- Platform adapters for processes, paths, notifications, credentials, and service startup.
- A Windows isolation strategy for coding workers.
- Capability reporting for unavailable Apple integrations and voice components.
- Windows CI and checks on a real machine.

**Must exist first:** Shared API and client contracts. Worker dispatch additionally needs Phase 5 ownership and cancellation. Use H6 for new platform-sensitive logic. S3b–S6 remain domain work; H5 is not required.

**Done when:** The Windows client passes the shared client scenarios. A Windows worker passes isolation, cancellation, restart, Git safety, and artifact tests. Unsupported tools are unavailable explicitly.

**Rough size:** One to two weeks for a client; several additional weeks for a worker and packaging.

### Keep career and browser delivery moving

These slices continue beside the phases above:

| Work | Shared seam | Release condition |
|---|---|---|
| Finish S3a | Browser observations, reconciliation, action results. | Real-form checks show correct changes, preserved user values, and bounded failure handling. |
| S3b | Job, answer evidence, mapping confirmation, application state. | Intake and answers are grounded; confirmed mappings and state survive restart. |
| S4 | Application and artifact APIs. | A usable Career workspace can inspect jobs, CV versions, questions, and drafts. |
| S5 | Timers, H3, and H4 when needed. | Discovery is deduplicated, filters cite evidence, and concurrent work respects budgets. |
| S6 | Browser action, approval, and receipt contracts. | Submission follows the user’s click; uncertain outcomes are reconciled before retry. |
| H5, if justified | Existing S6 workflow shapes. | A declarative workflow replaces demonstrated repetition without weakening safeguards. |

Do not delay a usable career slice for an unfinished runtime abstraction. Do not build a general workflow engine merely to connect the first clients.

## 4. Decisions to make

| Open question | Recommended default |
|---|---|
| Which service owns the deployment? | Extend Agent-Harness’s generic service boundary. Register Aya through adapters. Keep personal handlers in Aya processes. |
| Is a shared runtime also a shared database? | No. Use scoped stores and references. Enforce authorization across all access paths. |
| What happens to `tools/harness`? | Retire duplicate execution paths after checking their callers. Preserve evaluation helpers through thin adapters. |
| Where does the always-on host live? | Start on one privately managed machine. Add cloud hosting only after a concrete availability need. |
| Is strict mode the default? | Yes for dedicated harness clients. Keep flexible sessions explicit and separately labelled. |
| Which coding profile is initially selected? | Standard. Enable Auto by default only after bakeoffs support its routing decisions. |
| Should 100x control execution? | No. Adopt selected verification methods under harness budgets and ownership. |
| When should browser code move out? | After reusable primitives serve independent use cases and career imports have moved into adapters. |
| How many persistent agents should exist? | Start small. Add an identity only for separate memory, permissions, or schedules. |
| Should web assets become one frontend? | Share contracts and client utilities first. Keep standalone harness web lightweight. |
| How should clients authenticate? | Pair devices. Use revocable credentials for native clients and protected sessions for browser clients. Keep credentials out of reusable URLs. |
| Should a phone approve job submission remotely? | Default to review on the phone and an explicit user click in the active application browser. Revisit only with a tested authorization design. |
| When should workflows become declarative? | After S6 demonstrates repeated shapes, as H5 specifies. |

## 5. Risks and what we will not do

| Risk | Response |
|---|---|
| Clients become separate orchestration systems. | Keep task lifecycle, approvals, budgets, and recovery in the service. |
| Coding leaks personal data. | Remove production links. Isolate workers and test denied access through files, tools, APIs, and event streams. |
| Retries repeat side effects. | Use idempotency keys, fenced ownership, receipts, and reconciliation. Do not claim exactly-once execution. |
| Parallel workers exhaust shared quota. | Reserve child allocations before dispatch. Reconcile actual usage. Preserve an allowance for interactive Aya work. |
| Subscription usage appears free. | Track tokens, cooldowns, and quota contention separately from monetary cost. Unknown cost stays unknown. |
| Strict mode gives false confidence. | Test every execution path. Record unobserved worker internals honestly. |
| Verification proves the wrong model. | Bind evidence to real functions and code hashes. State whether checks are bounded or sampled. Retain integration tests. |
| Mobile reconnect replays actions. | Deduplicate commands and revalidate approvals against current state. |
| Runtime migration harms RAG or memory. | Move one capability at a time. Keep rollback paths and Aya regression gates. |
| Cross-platform packaging hides missing tools. | Advertise capabilities per worker. Test on actual target platforms. |

The project will not:

- Automate consumer ChatGPT, Claude, or similar web applications. Use supported APIs or official coding CLIs.
- Expose raw Aya or harness backends to the public internet.
- Automatically submit applications, send outreach, or infer authorization from a general task request.
- Solve CAPTCHAs, bypass login walls, or revive stealth crawling.
- Give coding agents personal memory, email access, career profiles, or live browser credentials.
- Treat worktrees, prompt rules, or shell permission patterns as complete isolation.
- Replace Codex or Claude Code worker engines merely to build a new interface.
- Assume that more agents or more review rounds improve results.
- Adopt another orchestrator inside Agent-Harness.
- Rewrite working RAG, memory, or career logic as a prerequisite for new clients.
- Change Aya’s approved models, ingestion settings, or indexes as a side effect of runtime work.
