# The Forge — Product Requirements Document

## 1. Problem Statement

AI code generation is a single-brain, single-pass process. The model pattern-matches to the most likely solution and writes it. There is no deliberation, no second opinion, no challenge of assumptions before code hits the file. This produces code that is statistically average — correct, but never surprising. Unconventional approaches, creative workarounds, and architectural insights that come from peer discussion are absent.

Additionally, when given intentionally impossible or constrained challenges (build X using only Y), single-pass agents either refuse, produce broken output, or silently violate the constraint. There is no iterative pressure to force genuine adaptation.

## 2. Product Vision

An agent architecture built on Claude Code that adds a deliberation layer to code generation. Two modes:

**Challenge Mode:** Standalone impossible coding challenges where multiple agents iteratively build, break, and refine solutions under enforced constraints. The output is working code plus a catalog of novel patterns discovered through constraint-driven innovation.

**Reflexive Mode:** A persistent peer consultation layer embedded in Claude Code's regular workflow. Before writing significant code, the primary agent consults a persistent Peer agent that accumulates context across the session. The code that gets written is code that survived challenge before it existed.

## 3. Users

- The User (Master Control's operator) for both daily coding workflow enhancement and deliberate exploration of unconventional solutions
- Power users of Claude Code who want pair-programming dynamics from their AI
- Developers exploring what's possible with constrained/unconventional tooling
- AI researchers studying emergent patterns in multi-agent code generation

## 4. Requirements

### 4.1 Challenge Mode — Core Loop

**MUST:**
- Accept a challenge (string, required) and constraint (string, required)
- Accept configurable turn count (default 5, min 2, max 15)
- Create an isolated workspace per run (/tmp/forge/<run-id>/)
- Initialize the workspace as a git repo (each iteration = a commit)
- Run the Architect → Builder/Breaker loop → Judge → Extractor pipeline
- Produce working, runnable code at the end (verified by execution)
- Produce a constraint compliance report (programmatic, not honor system)
- Produce a pattern extraction report (novel techniques cataloged)

**SHOULD:**
- Support multiple constraint types with automated validators
- Track build/test output at each iteration
- Detect infinite fix loops (Builder keeps breaking the same thing) and escalate
- Estimate compute cost before running

**COULD:**
- Support team challenges (multiple Builders with different approaches, best-of-N)
- Support progressive constraint tightening (start mild, increase each round)
- Generate a timelapse diff showing the code's evolution

### 4.2 Challenge Mode — Agent Roles

#### Architect Agent
**MUST:**
- Receive the challenge + constraint before any code is written
- Produce an attack plan: what bridges/workarounds exist, where pain points will be
- Identify the hardest sub-problems and suggest approaches
- Run once at the beginning, output feeds into Builder's initial context

**SHOULD:**
- Research existing unconventional implementations (web search for "X built in Y")
- Estimate difficulty and suggest turn count adjustment

#### Builder Agent
**MUST:**
- Write code in the sandboxed workspace
- Run the code after writing it (verify it at least starts)
- Receive Breaker feedback and produce revised implementations
- Honor the constraint (automated enforcement backs this up)
- Commit each iteration to git with descriptive message

**SHOULD:**
- Explain its approach and workarounds in code comments
- Write basic tests where the constraint allows

#### Breaker Agent
**MUST:**
- Read all code in the workspace
- Run the code and capture output/errors
- Check constraint compliance (automated validators)
- File specific, actionable issues (not vague complaints)
- Prioritize issues: blocking (won't run) > constraint violation > quality > style

**SHOULD:**
- Write adversarial test cases that expose edge cases
- Try to break the solution with unexpected inputs
- Suggest where the Builder is "cheating" (technically honoring constraint but violating its spirit)

#### Judge Agent
**MUST:**
- Run after the Builder/Breaker loop completes (or at checkpoints)
- Evaluate: functional (runs?), constraint-compliant (verified?), elegant (clean given constraints?), novel (new patterns?)
- Each dimension scored 1-10
- Declare pass/fail with reasoning

**SHOULD:**
- Compare against "what would the conventional solution look like" to highlight what's genuinely different
- Identify the most creative workaround in the solution

#### Extractor Agent
**MUST:**
- Run after Judge passes the solution
- Identify novel patterns, workarounds, and techniques in the code
- Catalog each pattern with: name, description, what it works around, where it could be reused
- Write patterns to a persistent library

**SHOULD:**
- Cross-reference against existing pattern library to avoid duplicates
- Rate pattern reusability (one-off hack vs. genuinely useful technique)

### 4.3 Constraint Enforcement System

**MUST:**
- Support constraint type definitions with automated validators
- Ship with validators for common constraints:
  - `language-only`: Only specified language allowed (check shebangs, file extensions, imports)
  - `no-external-deps`: No package managers, no downloads, stdlib only
  - `single-file`: Entire solution must be one file
  - `no-loops`: No for/while/do loops (must use recursion or functional patterns)
  - `line-limit`: Solution must be under N lines total
  - `no-conditionals`: No if/else/switch (must use dispatch tables, polymorphism, etc.)
- Run validators after every Builder turn
- Reject and return to Builder with specific violation details on failure
- Validators are bash scripts that exit 0 (pass) or exit 1 (fail with message to stdout)

**SHOULD:**
- Support custom validator scripts (user provides a bash script)
- Support compound constraints (language-only + single-file + line-limit)
- Track which constraint caused the most revision cycles (difficulty contribution)

**COULD:**
- Support "soft" constraints (penalized in scoring but not auto-rejected)
- Support progressive constraints (constraint tightens each round)

### 4.4 Reflexive Mode — Peer Consultation Layer

**MUST:**
- Spawn a persistent Peer Agent via NERO at session start (or on first consultation)
- The Peer persists across all consultations in the session (accumulates context)
- Primary agent sends consultation requests containing:
  - What it's about to write (plan/pseudocode)
  - Why (the user's request, the context)
  - Current codebase state relevant to the change
- Peer responds with one of four structured responses:
  - `LGTM` — no concerns, proceed (fast path)
  - `CONCERN: {description}` — specific issue, primary should address
  - `ALTERNATIVE: {description}` — different approach to consider
  - `CONSISTENCY: {description}` — violates established pattern
- Primary agent integrates feedback before writing code
- Consultation log preserved for the session

**Trigger conditions (MUST consult):**
- New file creation
- Functions exceeding ~30 lines
- New architectural patterns (first use of a pattern in the codebase)
- New external dependencies
- Error handling strategy decisions
- Self-reported low confidence (primary agent is uncertain)

**Skip conditions (fast path, no consultation):**
- Edits under 10 lines to existing files
- Config/env changes
- Import additions for already-used packages
- Formatting/style-only changes
- Pattern already approved by Peer in this session

**SHOULD:**
- Peer tracks all approved patterns and auto-approves future uses
- Peer maintains a session-level "architectural decisions" list
- Consultations complete in under 15 seconds (Peer should be concise)
- Peer can flag "I need more context" if the consultation is too vague
- Support configurable consultation aggressiveness (more/fewer triggers)

**COULD:**
- Support multiple Peers with different specializations (security peer, performance peer)
- Peer suggests tests that should be written for the proposed code
- Peer learns the user's preferences over time (via NERO memory bus)
- "Replay" mode where Peer reviews already-written code as if it were a consultation

### 4.5 Workspace Management (Challenge Mode)

**MUST:**
- Create isolated workspace per run: `/tmp/forge/<run-id>/`
- Initialize as git repo on creation
- Commit after each Builder turn with descriptive message
- Clean up workspaces older than 7 days (configurable)
- Support `forge keep <run-id>` to preserve a workspace permanently

**SHOULD:**
- Copy final working solution to a permanent location on success
- Support `forge diff <run-id> <turn-a> <turn-b>` to see how code changed between iterations
- Git tags for key milestones (first-working, judge-passed, final)

### 4.6 Pattern Library

**MUST:**
- Store extracted patterns in `/media/MasterControl-Share/dialectic-engine/patterns/`
- Each pattern as a markdown file with: name, source-challenge, constraint, description, code example, reusability rating
- Searchable via grep

**SHOULD:**
- Index file (patterns/INDEX.md) with one-line summaries
- Tag patterns by language, constraint type, domain
- Track how many times a pattern has been referenced in future runs

**COULD:**
- Feed patterns back into future Builder agents as "known techniques"
- Auto-suggest relevant patterns when a new challenge is similar to a past one

### 4.7 CLI / Skill Interface

**MUST:**
- Challenge Mode: `/forge "Build a REST API" --constraint "Bash and awk only" --turns 5`
- Reflexive Mode: `/forge reflexive --start` (enables for current session)
- Reflexive Mode: `/forge reflexive --stop` (disables)
- `forge history` — list past challenge runs
- `forge patterns` — list discovered patterns
- `forge log <run-id>` — full build log for a challenge run

**SHOULD:**
- `forge replay <run-id>` — step through the challenge turn by turn
- `forge extract <run-id>` — re-run pattern extraction on a past challenge
- Real-time progress display during challenge runs (current turn, agent, status)
- `forge peer-log` — show consultation log for reflexive mode

**COULD:**
- `forge benchmark "challenge" --constraints "A,B,C"` — same challenge under different constraints, compare results
- `forge impossible` — random impossible challenge from a curated list

### 4.8 Integration with NERO

**MUST:**
- Reflexive Mode Peer agent runs as a NERO agent (persistent context)
- Challenge Mode agents can optionally use NERO for multi-turn memory
- All agents communicate via NERO memory bus (not stdout piping)
- Proper cleanup: kill NERO agents when session/challenge ends

**SHOULD:**
- NERO memory bus stores architectural decisions, approved patterns, and constraint learnings
- Peer agent's accumulated context is resumable across sessions (save/restore)

## 5. Architecture

### Challenge Mode Execution Flow

```
User invokes /forge "challenge" --constraint "X"
  │
  ├─ 1. Create workspace /tmp/forge/<uuid>/
  ├─ 2. git init
  ├─ 3. Load constraint validators
  │
  ├─ 4. Spawn Architect (NERO or disposable)
  │     └─ Returns: attack_plan.md
  │
  ├─ 5. Spawn Builder (NERO)
  │     ├─ Reads attack_plan.md
  │     ├─ Writes code
  │     ├─ Runs code (capture output)
  │     ├─ git commit "iteration-1: initial implementation"
  │     └─ Returns: workspace state
  │
  ├─ 6. Run constraint validators
  │     ├─ PASS → continue to Breaker
  │     └─ FAIL → return to Builder with violations
  │
  ├─ 7. Spawn Breaker (NERO)
  │     ├─ Reads all code in workspace
  │     ├─ Runs code, tries to break it
  │     ├─ Files issues (structured)
  │     └─ Returns: issue list
  │
  ├─ 8. Builder receives issues, revises
  │     ├─ Writes revised code
  │     ├─ git commit "iteration-2: address breaker feedback"
  │     └─ Loop back to step 6
  │
  ├─ 9. After N turns or early convergence:
  │     Spawn Judge
  │     ├─ Evaluates: functional, compliant, elegant, novel
  │     ├─ Scores each 1-10
  │     └─ Returns: verdict + scores
  │
  ├─ 10. If Judge passes:
  │      Spawn Extractor
  │      ├─ Identifies novel patterns
  │      ├─ Writes to pattern library
  │      └─ Returns: pattern list
  │
  └─ 11. Output: working code, build log, patterns, scores
```

### Reflexive Mode Integration

```
Primary Claude Code agent is working normally
  │
  ├─ About to write significant code
  │
  ├─ [Trigger check] Does this meet consultation criteria?
  │     ├─ NO → write code normally (fast path)
  │     └─ YES ↓
  │
  ├─ Prepare consultation payload:
  │   { plan, context, relevant_code, confidence_level }
  │
  ├─ Send to Peer (NERO agent, persistent)
  │     └─ Peer responds: LGTM | CONCERN | ALTERNATIVE | CONSISTENCY
  │
  ├─ Primary agent processes response:
  │     ├─ LGTM → proceed as planned
  │     ├─ CONCERN → address the concern, then proceed
  │     ├─ ALTERNATIVE → evaluate, adopt or override with reasoning
  │     └─ CONSISTENCY → align with established pattern
  │
  └─ Write code (now informed by peer consultation)
```

### File Structure

```
forge/
  challenge/
    runner.py          # Challenge mode orchestration
    architect.py       # Architect agent logic
    builder.py         # Builder agent logic
    breaker.py         # Breaker agent logic
    judge.py           # Judge evaluation
    extractor.py       # Pattern extraction
    workspace.py       # Workspace lifecycle management
    validators/        # Constraint validator scripts
      language-only.sh
      no-external-deps.sh
      single-file.sh
      no-loops.sh
      line-limit.sh
      no-conditionals.sh
      custom.sh        # Template for custom validators
  reflexive/
    peer.py            # Peer agent logic
    triggers.py        # Consultation trigger rules
    consultation.py    # Consultation protocol
    session.py         # Session-level state (approved patterns, decisions)
  shared/
    nero.py            # NERO integration helpers
    patterns.py        # Pattern library management
    models.py          # Data models
    config.py          # Configuration
  cli.py               # CLI / skill interface
  patterns/            # Persistent pattern library
    INDEX.md
tests/
  test_challenge.py
  test_reflexive.py
  test_validators.py
  test_patterns.py
  test_judge.py
```

## 6. Non-Functional Requirements

- Runs within Claude Code's existing infrastructure (no external servers)
- Challenge Mode workspace is fully isolated (no access to user's codebase)
- Reflexive Mode consultation adds no more than 15 seconds per trigger
- Challenge Mode completes in under 15 minutes for standard 5-turn runs
- All agent communication via NERO memory bus or Claude Code Agent tool (no custom IPC)
- Constraint validators must complete in under 5 seconds
- Pattern library remains human-readable (markdown, not database)
- Git history in challenge workspaces is clean and descriptive

## 7. Implementation Phases

### Phase 1: Challenge Mode MVP
- Core loop: Architect → Builder → Breaker → Judge (no Extractor yet)
- 3 constraint validators: language-only, no-external-deps, single-file
- CLI: `/forge "challenge" --constraint "X" --turns N`
- Workspace management with git
- Basic output: working code + build log + scores

### Phase 2: Pattern Extraction + Library
- Extractor agent
- Pattern library structure and indexing
- Pattern search
- Feed patterns into future Builder context

### Phase 3: Reflexive Mode MVP
- Peer agent on NERO
- Consultation trigger system (basic: new files, large functions)
- Four response types (LGTM, CONCERN, ALTERNATIVE, CONSISTENCY)
- Consultation log
- Enable/disable via CLI

### Phase 4: Reflexive Mode Full
- Pattern tracking (auto-approve established patterns)
- Architectural decision accumulation
- Configurable trigger aggressiveness
- Session save/restore for Peer context
- Multi-Peer support (optional specialization)

### Phase 5: Advanced Challenge Features
- Custom validators
- Compound constraints
- Progressive constraint tightening
- Team challenges (multiple Builders)
- Cross-challenge pattern recommendations

## 8. Success Metrics

**Challenge Mode:**
- Solutions that actually run and pass constraint validation (>80% of challenges)
- At least 1 novel pattern extracted per challenge run
- Builder revision count decreases over similar challenges (learning from pattern library)
- Solutions are non-obvious (human reviewer rates them as "I wouldn't have thought of that")

**Reflexive Mode:**
- Consultation adds <15s per trigger on average
- Peer catches at least 1 issue per 10 consultations that would have been a bug
- Peer's LGTM rate increases over a session (it learns the codebase patterns)
- Code written with Reflexive Mode enabled has fewer bugs in subsequent testing
- User doesn't find it annoying (the overhead is worth it)

## 9. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Reflexive Mode slows workflow to frustrating levels | User disables it permanently | Aggressive fast-path rules; sub-15s consultations; easy disable |
| Challenge Mode agents get stuck in fix loops | Wasted compute, no output | Loop detection in Builder/Breaker cycle; max retry per issue; escalate to Judge |
| Constraint validators are too strict/lenient | False rejections or constraint cheating | Validators are bash scripts, easy to tune; support soft constraints |
| Peer agent gives bad advice | Primary writes worse code | Primary always has override authority; consultation log for debugging |
| Pattern library fills with junk | Unusable | Extractor rates reusability; periodic cleanup; human curation option |
| NERO agent pool gets crowded | Resource waste | Strict cleanup on session/challenge end; NERO hygiene enforcement |

## 10. Open Questions

1. Should Reflexive Mode's Peer be the same model as the primary agent or a different one? Different models catch different things, but same-model is faster and cheaper.
2. Should Challenge Mode support "hint" injection mid-challenge if agents are stuck? This helps completion rate but reduces the "pure" unconventional discovery.
3. How aggressive should default Reflexive Mode triggers be? Too aggressive = annoying, too conservative = misses things. Needs real-world tuning.
4. Should the pattern library be global (shared across projects) or per-project? Global is more useful, but patterns from "build a DB in bash" may not help "build a UI in Rust."
5. Should Challenge Mode support multi-language constraints? ("Build it in Bash, then port it to Rust using only the patterns you discovered.") This is a second-order innovation extraction.
