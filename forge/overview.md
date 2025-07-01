# The Forge — Overview

## What It Is

The Forge is an agent architecture built on Claude Code that creates a reflexive deliberation layer for code generation. It operates in two modes:

1. **Challenge Mode** — Standalone impossible coding challenges where agents iteratively build solutions under intentional constraints
2. **Reflexive Mode** — A persistent deliberation layer baked into Claude Code's workflow where every significant code decision triggers a peer consultation before implementation

## The Core Problem

AI code generation has a "first thought" problem. The model pattern-matches to the most statistically likely solution, writes it, and moves on. This works fine for conventional tasks but it means:

- Unconventional approaches are almost never explored
- Subtle bugs get baked in because there's no second opinion
- Architectural decisions are made by one "brain" with one perspective
- The code that gets written is the code that was most likely, not the code that was best

Human developers solve this with pair programming, code review, and design discussions. The Forge brings that same dynamic to AI code generation.

## How It Works

### Mode 1: Challenge Mode (The Impossible Forge)

For deliberate impossible/unconventional coding challenges.

1. User provides a **challenge** ("Build a REST API") and a **constraint** ("Using only Bash and awk")
2. An **Architect Agent** analyzes the challenge + constraint and produces an attack plan — what bridges exist, what workarounds are possible, where the pain points will be
3. A **Builder Agent** writes the first implementation attempt in a sandboxed workspace
4. A **Breaker Agent** reads the code, runs it, tries to break it, and files issues:
   - Does it actually work?
   - Does it violate the constraint? (automated: grep/lint for banned patterns)
   - Where is it fragile?
   - What's unnecessarily complex?
5. Builder receives the issues and revises
6. Loop continues for N turns (default 4-6 for code, heavier per turn than text)
7. **Judge Agent** evaluates:
   - Functional: Does it run and produce correct output?
   - Constraint compliance: Verified programmatically, not on the honor system
   - Elegance: Is the solution clean given the constraints?
   - Novel patterns: What workarounds emerged that could be reused?
8. **Extractor Agent** identifies and catalogs novel patterns from the solution

**Constraint enforcement is automated.** If the constraint is "Bash only" and the Builder sneaks in a Python import, the system catches it before the Breaker even looks at it. This keeps the creative pressure honest.

### Mode 2: Reflexive Mode (The Deliberation Layer)

This is the bigger idea. Instead of running as a standalone tool, The Forge embeds into Claude Code's regular workflow as a reflexive consultation step.

**How it integrates:**

When the primary Claude Code agent is about to write a significant block of code, instead of going straight to implementation, it:

1. **Pauses** — captures its current plan (what it's about to write and why)
2. **Spawns a Peer Agent** via NERO (persistent, keeps context across consultations)
3. **Sends the plan** to the Peer: "Here's what I'm about to write. Here's the context. What do you think?"
4. **The Peer responds** with one of:
   - "Looks good, go ahead" (fast path, no delay)
   - "I see a potential issue with X" (specific concern, primary agent addresses it)
   - "Have you considered Y approach instead?" (alternative that primary evaluates)
   - "This violates pattern Z that we established earlier" (consistency check)
5. **Primary agent integrates** the feedback (or consciously overrides with reasoning)
6. **Writes the code**

**What triggers a consultation:**
- New file creation
- Functions over ~30 lines
- Architectural decisions (new patterns, new dependencies)
- Error handling strategies
- Anything the primary agent is uncertain about (self-reported confidence)

**What skips consultation** (fast path):
- Small edits to existing files
- Config changes
- Import additions
- Formatting/style changes
- Tasks the Peer has already approved the pattern for

**The Peer Agent's context accumulates.** Because it runs on NERO, the Peer remembers every consultation in the session. By the 10th consultation, it understands the codebase's patterns, the user's preferences, and the architectural decisions that have been made. It becomes a genuine pair programmer, not a stateless reviewer.

### Agent Roles

| Agent | Mode | Purpose |
|-------|------|---------|
| Architect | Challenge | Attack planning for impossible constraints |
| Builder | Challenge | Writes code, integrates feedback |
| Breaker | Challenge | Runs code, finds failures, files issues |
| Judge | Both | Evaluates quality, convergence, constraint compliance |
| Extractor | Challenge | Catalogs novel patterns |
| Peer | Reflexive | Persistent consultation partner for ongoing work |

### Constraint Enforcement (Challenge Mode)

Unlike text-based refinement where constraints are enforced by prompt, code constraints are enforced programmatically:

```
Constraint: "Bash only"
Enforcement:
  - Scan all files for non-bash shebangs
  - Grep for import/require/include statements
  - Check file extensions (.py, .js, .go = violation)
  - Verify the entrypoint is a .sh file
  - Run with restricted PATH (only /bin, /usr/bin)
```

Each constraint type gets a validator. The system ships with common validators (language-only, no-external-deps, single-file, no-loops, etc.) and supports custom validators.

## What It Produces

### Challenge Mode
1. **Working code** in the sandboxed workspace (verified running)
2. **Build log** — every iteration, every test run, every failure and recovery
3. **Constraint compliance report** — programmatic proof the constraint was honored
4. **Pattern extraction** — novel techniques discovered, cataloged for reuse
5. **Difficulty report** — where the constraint created the most friction and what workarounds emerged

### Reflexive Mode
1. **Consultation log** — every peer discussion, timestamped
2. **Decision record** — what the Peer suggested, what the primary agent did, why
3. **Pattern consistency report** — did the codebase maintain consistent patterns?
4. **Catch rate** — how many issues the Peer caught before they became bugs

## The Sweet Spot

**Challenge Mode:** 4-6 inter-agent turns, but each turn is heavy (write, run, debug, revise). Total wall time: 5-15 minutes depending on challenge complexity.

**Reflexive Mode:** Consultations should be fast — 1-2 exchanges, 10-30 seconds each. The Peer should be concise. If a consultation goes past 3 exchanges, it's a sign the primary agent should stop and re-plan rather than trying to resolve through chat.

## Stack

- Claude Code (primary runtime)
- NERO (persistent agent pool for Peer and Judge agents)
- Sandboxed workspaces (/tmp/forge/<run-id>/ for Challenge Mode)
- Bash constraint validators
- Git for tracking iterations (each Builder turn = a commit)
- Pattern library (markdown files, searchable)

## Why This Matters

The Reflexive Mode is the real innovation. Every other AI coding tool is a single-agent system. Even ones with "review" steps run them after the code is written. The Forge puts the deliberation BEFORE the code is written — like thinking out loud with a colleague before committing to an approach. The code that gets written is better because it was challenged before it existed.
