# The Refinery — Overview

## What It Is

The Refinery is a Python application that creates a multi-agent deliberation loop for textual and intellectual outputs. Two AI agents iterate on each other's work — one proposes, one challenges — while a third agent judges convergence and quality. The result is a refined output that exceeds what any single model pass produces.

## The Core Problem

A single LLM call produces "first draft" quality. Prompt engineering helps, but you're still getting one perspective, one pass, one set of assumptions. Human-in-the-loop iteration works but it's slow, expensive, and the human becomes the bottleneck.

The Refinery removes the human bottleneck by replacing them with a second AI agent whose sole job is to challenge, refine, and push toward higher fidelity. The back-and-forth creates selection pressure that neither agent produces alone.

## How It Works

### The Loop

1. User provides a **directive** (what to produce) and an optional **constraint** (an intentional limitation that forces creative thinking)
2. **Agent A (Builder)** produces the first proposal
3. **Agent B (Refiner)** receives the proposal, finds gaps, pushes back, suggests improvements
4. Agent A receives the feedback and revises
5. This continues for N turns (configurable, default 8)
6. Every 3 turns (configurable), a **Judge Agent** evaluates:
   - Fidelity: How well does the output address the directive? (1-10)
   - Novelty: How unconventional is the approach? (1-10)
   - Convergence: Are agents still producing new ideas or circling? (1-10, lower = more circular)
   - Verdict: "continue" or "converged"
7. When the Judge calls convergence (or max turns hit), a **Synthesis Agent** distills the full transcript into a final output plus an evolution timeline

### Constraint-Driven Innovation

The constraint is optional but it's where the magic happens. Without a constraint, agents take the conventional path. With one, they're forced into unfamiliar territory where the workarounds themselves become the innovation.

**Mild constraints** (use a different framework, write for a different audience) produce moderate novelty.

**Hard constraints** (solve climate change without mentioning energy, design a city without roads) force genuinely unconventional thinking.

The constraint intensity directly correlates with the novelty of the output.

### Agent Roles

| Agent | Purpose | Personality |
|-------|---------|-------------|
| Builder | Proposes solutions, integrates feedback, iterates | Creative, constructive, willing to take risks |
| Refiner | Challenges assumptions, finds gaps, demands specificity | Skeptical, rigorous, allergic to handwaving |
| Judge | Evaluates progress, calls convergence | Analytical, detached, metrics-focused |
| Synthesizer | Distills transcript into final output | Concise, clear, tracks evolution of ideas |

### Provider Flexibility

The Refinery routes through claude-proxy (port 17870), which means any agent can run on any provider. This unlocks **cross-model debates** — Agent A on Grok, Agent B on Gemini, Judge on Opus. Different training data and different blind spots create more creative friction than same-model debates.

## What It Produces

1. **Final refined output** — the distilled best version after all turns
2. **Evolution timeline** — a compressed narrative showing how key ideas transformed across turns
3. **Score history** — fidelity/novelty/convergence scores at each judge checkpoint
4. **Full transcript** — every turn preserved in structured JSON for analysis
5. **Constraint impact report** — how the constraint shaped the direction of thinking

## Use Cases

- Research brainstorming with forced unconventional angles
- Strategy development with adversarial stress-testing
- Content creation where draft quality isn't good enough
- Debate simulation on complex topics
- Policy design under intentional constraints
- Creative writing with enforced stylistic limitations

## Sweet Spot

Based on prior experiments: 6-10 turns for most text tasks. The Judge's convergence score is the real signal — when "new information per turn" drops below a threshold, it's time to synthesize regardless of turn count.

## Stack

- Python 3.11+
- Anthropic SDK / OpenAI SDK (via claude-proxy for multi-provider)
- CLI interface (Click or Typer)
- Optional web UI (FastAPI + simple frontend)
- Structured logging (JSON transcripts)
- SQLite for run history and pattern storage
