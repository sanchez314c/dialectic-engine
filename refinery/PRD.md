# The Refinery — Product Requirements Document

## 1. Problem Statement

Single-pass LLM outputs plateau at "good enough" quality. Human iteration improves results but creates a bottleneck — the human becomes the slowest component. Prior experiments have demonstrated that replacing the human with a second AI agent in a structured back-and-forth loop produces outputs that exceed single-pass quality, sometimes dramatically.

There is no existing tool that makes this multi-agent refinement loop accessible, configurable, and repeatable.

## 2. Product Vision

A Python CLI and library that orchestrates multi-agent deliberation loops for text-based intellectual work. Users provide a directive and optional constraint, the system runs a structured Builder/Refiner debate with Judge oversight, and delivers a refined output with full transparency into how it got there.

## 3. Users

- AI power users who want higher-quality outputs than single prompts produce
- Researchers exploring multi-agent dynamics
- Content creators who need iterative refinement without manual back-and-forth
- Strategists who want adversarial stress-testing of ideas
- Anyone using AI for serious intellectual work where "first draft" isn't enough

## 4. Requirements

### 4.1 Core Loop Engine

**MUST:**
- Accept a directive (string, required) and constraint (string, optional)
- Accept configurable turn count (default 8, min 2, max 30)
- Accept configurable judge frequency (default every 3 turns)
- Run a Builder → Refiner → Builder → Refiner loop for the specified turns
- Pass full conversation history to each agent on their turn (not just the last message)
- Support early termination when Judge calls convergence
- Produce a final synthesized output after loop completion
- Preserve the complete transcript in structured format

**SHOULD:**
- Support configurable agent count (2-4 debaters, not just Builder/Refiner)
- Support custom system prompts per agent role (override defaults)
- Allow mid-run injection of new constraints or redirections
- Estimate token cost before running and display it

**COULD:**
- Support branching (fork a debate into two parallel tracks at a decision point)
- Support human-in-the-loop mode (human can interject between turns)

### 4.2 Agent Configuration

**MUST:**
- Support separate provider/model selection per agent role
- Route through claude-proxy (localhost:17870) for multi-provider support
- Support direct Anthropic API as fallback if proxy is down
- Maintain separate conversation contexts per agent (not shared)
- Include role-specific system prompts that establish personality and purpose

**SHOULD:**
- Ship with sensible default prompts for Builder, Refiner, Judge, Synthesizer
- Allow temperature/top-p configuration per agent
- Support provider shortcuts from claude-proxy (gl-5, ge-25pro, xa-grok3, etc.)

**COULD:**
- Auto-select models based on task type (creative tasks get higher temperature)

### 4.3 Judge System

**MUST:**
- Run at configurable intervals (every N turns)
- Score on three dimensions: Fidelity (1-10), Novelty (1-10), Convergence (1-10)
- Return a structured verdict: continue or converged
- Include reasoning for the verdict
- Trigger early termination when convergence is detected (convergence score drops below threshold, default 4)

**SHOULD:**
- Track score history across checkpoints and detect trends
- Detect "circling" (agents restating the same ideas in different words)
- Detect "agreement collapse" (agents stop challenging each other)

**COULD:**
- Support custom scoring dimensions beyond the default three
- Produce a quality trajectory graph (scores over time)

### 4.4 Synthesis

**MUST:**
- Run after loop completion (convergence or max turns)
- Receive the full transcript
- Produce a final refined output that integrates the best ideas from all turns
- Produce an evolution timeline showing how key ideas transformed

**SHOULD:**
- Highlight which agent contributed which ideas in the final output
- Identify ideas that were proposed, rejected, then brought back in improved form
- Note ideas that were consistently challenged and survived (high-confidence elements)

### 4.5 Constraint System

**MUST:**
- Accept a constraint as a plain text string
- Inject the constraint into both Builder and Refiner system prompts
- Include the constraint in Judge evaluation (did the output honor it?)

**SHOULD:**
- Support constraint difficulty levels (mild, moderate, hard, impossible)
- Adjust expected turn count based on constraint difficulty
- Track where the constraint created the most friction (constraint impact report)

**COULD:**
- Support multiple simultaneous constraints
- Support dynamic constraints (new constraint injected mid-run)
- Ship with a library of interesting constraints organized by domain

### 4.6 CLI Interface

**MUST:**
- `refinery run "directive" --constraint "constraint" --turns 8`
- `refinery run "directive" --builder gl-5 --refiner xa-grok3 --judge ge-25pro`
- `refinery history` — list past runs with scores
- `refinery replay <run-id>` — display transcript of a past run
- `refinery export <run-id> --format json|md` — export transcript
- Display real-time progress (current turn, agent speaking, latest scores)

**SHOULD:**
- `refinery resume <run-id>` — continue a run that was stopped
- `refinery compare <run-id-1> <run-id-2>` — compare outputs of two runs
- Support piping directive from stdin
- Rich terminal output (colors, progress bars, score indicators)

**COULD:**
- `refinery benchmark "directive" --providers gl-5,xa-grok3,ge-25pro` — run same directive on different provider combos and compare
- Interactive mode where user watches the debate and can interject

### 4.7 Storage

**MUST:**
- Store all run data in SQLite database (~/.refinery/runs.db or project-local)
- Schema: runs table (id, directive, constraint, config, status, created_at, completed_at)
- Schema: turns table (id, run_id, turn_number, agent_role, content, tokens_used)
- Schema: scores table (id, run_id, turn_number, fidelity, novelty, convergence, reasoning)
- Schema: outputs table (id, run_id, final_output, evolution_timeline, constraint_report)

**SHOULD:**
- Full-text search across past transcripts
- Tag runs for organization
- Track cumulative token usage and estimated cost per run

### 4.8 Library API

**MUST:**
- Expose the core loop as an importable Python class
- `Refinery(directive, constraint, config)` → `.run()` → `RefineryResult`
- `RefineryResult` contains: final_output, transcript, scores, evolution_timeline
- Support async execution

**SHOULD:**
- Support callback hooks (on_turn_complete, on_judge_verdict, on_synthesis)
- Support streaming (yield each turn as it completes)

## 5. Architecture

```
refinery/
  __init__.py
  cli.py              # Click/Typer CLI
  engine.py            # Core loop logic
  agents.py            # Agent role definitions and system prompts
  judge.py             # Judge evaluation logic
  synthesis.py         # Final synthesis logic
  providers.py         # Provider routing (claude-proxy integration)
  storage.py           # SQLite storage layer
  models.py            # Data models (Run, Turn, Score, Output)
  constraints.py       # Constraint handling and impact tracking
  config.py            # Configuration management
  display.py           # Terminal output formatting
tests/
  test_engine.py
  test_judge.py
  test_synthesis.py
  test_constraints.py
  test_storage.py
  test_cli.py
```

## 6. Non-Functional Requirements

- Python 3.11+ (match system Python)
- No heavy dependencies (no torch, no transformers, no langchain)
- Single-run token budget should be estimable before execution
- CLI should be responsive (show progress, not hang silently)
- Graceful handling of API failures (retry with backoff, resume capability)
- Runs should be reproducible given same inputs and same model versions

## 7. Success Metrics

- Refined outputs score measurably higher than single-pass outputs on the same directive (blind human evaluation)
- Constraint-driven runs produce at least 2 ideas per run that neither agent would produce without the constraint
- Judge accurately detects convergence (doesn't terminate too early or let runs drag)
- Cross-model debates produce higher novelty scores than same-model debates
- Full run completes in under 3 minutes for 8-turn text refinement

## 8. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Agreement collapse (agents stop challenging) | Low quality output | Judge detects via convergence score; Refiner prompt emphasizes adversarial role |
| Token cost spirals on long runs | High API cost | Pre-run cost estimate; hard cap on turn count; early termination on convergence |
| Provider outage mid-run | Lost progress | Checkpoint after each turn; resume capability |
| Agents ignore constraint | Defeats purpose | Constraint reinforced in every prompt; Judge penalizes constraint violations |
| Mode collapse (same output regardless of constraint) | No novelty | Cross-model debates; temperature tuning; constraint difficulty scaling |

## 9. Future Considerations

- Web UI for watching debates in real-time
- Pattern library that accumulates novel ideas across runs
- Team mode: multiple humans can inject perspectives at any turn
- Fine-tuned Judge model trained on human quality ratings
- Integration with The Forge (code version) for mixed text+code challenges
