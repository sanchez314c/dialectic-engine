#!/usr/bin/env python3
"""
Dialectic Engine — Hypothesis Test Harness

Tests whether multi-agent deliberation loops produce measurably better
outputs than single-pass generation, and whether constraints increase novelty.

Supports two modes:
  text  — deliberation on ideas, strategies, analysis
  code  — deliberation on actual code with execution verification

Usage:
    python3 experiment.py                                    # default code test
    python3 experiment.py --mode text --suite                # text test suite
    python3 experiment.py --mode code --suite                # code test suite
    python3 experiment.py --mode code -d "implement X" -c "using only Y"
    python3 experiment.py --turns 6 --provider anthropic
"""

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import anthropic
except ImportError:
    print("Need anthropic SDK: pip install anthropic")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

RESULTS_DIR = Path(__file__).parent / "results"

# Provider configs — add more as needed
PROVIDERS = {
    "anthropic": {
        "base_url": None,  # use default
        "model": "claude-sonnet-4-20250514",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
    "proxy-glm": {
        "base_url": "http://127.0.0.1:17870",
        "model": "gl-5",
        "api_key_env": "ANTHROPIC_API_KEY",  # proxy uses same header
    },
    "proxy-gemini": {
        "base_url": "http://127.0.0.1:17870",
        "model": "ge-25pro",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
    "proxy-grok": {
        "base_url": "http://127.0.0.1:17870",
        "model": "xa-grok3",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
    "proxy-minimax": {
        "base_url": "http://127.0.0.1:17870",
        "model": "mm-27",
        "api_key_env": "ANTHROPIC_API_KEY",
    },
}

DEFAULT_PROVIDER = "proxy-minimax"

# System prompts for each role
BUILDER_SYSTEM = """You are the Builder in a deliberation loop. Your job is to produce the best possible response to the given directive.

Rules:
- Be specific and concrete, not vague or hand-wavy
- If a constraint is given, you MUST honor it — the constraint is intentional and non-negotiable
- When you receive feedback from the Refiner, integrate what's valid and push back on what isn't
- Each revision should be substantially better, not just reworded
- Focus on depth and originality, not length"""

REFINER_SYSTEM = """You are the Refiner in a deliberation loop. You receive the Builder's work and make it better.

Rules:
- Find specific weaknesses: vagueness, conventional thinking, missing angles, logical gaps
- Don't just criticize — propose concrete improvements for every issue you raise
- Push toward unconventional and non-obvious approaches
- Challenge assumptions the Builder hasn't questioned
- If a constraint is given, check whether the Builder is truly honoring it or just paying lip service
- Be rigorous but constructive — the goal is a better output, not a takedown
- When the Builder's work is genuinely good, say so and focus your energy on the remaining gaps"""

JUDGE_SYSTEM = """You are the Judge evaluating two outputs produced for the same directive. You do NOT know which is the single-pass version and which is the refined version. Evaluate them purely on merit.

Score each output on these dimensions (1-10 scale):
- DEPTH: How thoroughly does it explore the topic? Does it go beyond surface-level?
- SPECIFICITY: Are claims concrete and actionable, or vague and generic?
- NOVELTY: Does it offer non-obvious insights or just conventional wisdom?
- COHERENCE: Is it well-structured and internally consistent?
- CONSTRAINT_ADHERENCE: If a constraint was given, how well is it honored? (10 if no constraint)

You MUST respond in this exact JSON format and nothing else:
{
    "output_a": {
        "depth": <int>,
        "specificity": <int>,
        "novelty": <int>,
        "coherence": <int>,
        "constraint_adherence": <int>,
        "total": <int>,
        "strengths": "<one sentence>",
        "weaknesses": "<one sentence>"
    },
    "output_b": {
        "depth": <int>,
        "specificity": <int>,
        "novelty": <int>,
        "coherence": <int>,
        "constraint_adherence": <int>,
        "total": <int>,
        "strengths": "<one sentence>",
        "weaknesses": "<one sentence>"
    },
    "preferred": "a" or "b",
    "confidence": <float 0-1>,
    "reasoning": "<one sentence explaining the deciding factor>"
}"""

# Convergence checker — runs mid-loop
CONVERGENCE_SYSTEM = """You are monitoring a deliberation loop for convergence. You receive the last two exchanges and must determine if the agents are still producing new ideas or just restating.

Respond in this exact JSON format:
{
    "new_ideas": <int 0-5, how many genuinely new ideas appeared in this round>,
    "circling": <bool, are they restating previous points?>,
    "recommendation": "continue" or "converge",
    "reasoning": "<one sentence>"
}"""

# ---------------------------------------------------------------------------
# Code Mode — System Prompts
# ---------------------------------------------------------------------------

CODE_BUILDER_SYSTEM = """You are the Builder in a code deliberation loop. You write Python code.

Rules:
- Produce COMPLETE, RUNNABLE Python code — no stubs, no "pass", no TODOs
- Include a `if __name__ == "__main__":` block that demonstrates the code works with test cases
- Handle edge cases explicitly — empty inputs, boundary values, type mismatches
- If a constraint is given, you MUST honor it strictly
- When you receive feedback from the Reviewer, fix every valid issue and explain what you changed
- Your code must be copy-paste runnable with `python3 <file>`

Output format: Return ONLY a markdown code block with the full Python code. No explanation outside the code block.
```python
# your complete code here
```"""

CODE_REVIEWER_SYSTEM = """You are the Code Reviewer in a deliberation loop. You receive Python code and make it better.

Rules:
- Actually trace through the code mentally. Run the logic in your head with test inputs
- Find SPECIFIC bugs, not vague concerns. "Line 23 will crash on empty list because..." not "consider edge cases"
- Check: off-by-one errors, empty input handling, type edge cases, integer overflow, floating point issues
- Check: the code ACTUALLY RUNS (has imports, has main block, no undefined variables)
- If a constraint was given, verify the code genuinely honors it (not just cosmetically)
- For every issue you find, show the fix — don't just point at problems
- If the code is genuinely solid, say so and focus on micro-optimizations or readability
- Test with adversarial inputs: empty string, None, negative numbers, huge numbers, single element, duplicate elements

Output format: List each issue with the fix, then provide the COMPLETE corrected code in a code block.
```python
# your corrected complete code here
```"""

CODE_JUDGE_SYSTEM = """You are judging two Python code implementations of the same challenge. You do NOT know which was produced by a single-pass AI and which was iteratively refined. Judge purely on merit.

You will also receive TEST RESULTS showing whether each implementation actually ran and passed tests.

Score each on these dimensions (1-10):
- CORRECTNESS: Does it produce right answers for all inputs including edge cases?
- EDGE_CASES: Does it handle empty inputs, boundaries, weird types, large values?
- ROBUSTNESS: Will it crash? Are there unhandled exceptions? Race conditions?
- READABILITY: Is it clean, well-named, easy to follow?
- CONSTRAINT_ADHERENCE: If a constraint was given, does the code truly honor it? (10 if no constraint)

You MUST respond in this exact JSON format and nothing else:
{
    "output_a": {
        "correctness": <int>,
        "edge_cases": <int>,
        "robustness": <int>,
        "readability": <int>,
        "constraint_adherence": <int>,
        "total": <int>,
        "strengths": "<one sentence>",
        "weaknesses": "<one sentence>",
        "bugs_found": "<list any bugs you see, or 'none'>"
    },
    "output_b": {
        "correctness": <int>,
        "edge_cases": <int>,
        "robustness": <int>,
        "readability": <int>,
        "constraint_adherence": <int>,
        "total": <int>,
        "strengths": "<one sentence>",
        "weaknesses": "<one sentence>",
        "bugs_found": "<list any bugs you see, or 'none'>"
    },
    "preferred": "a" or "b",
    "confidence": <float 0-1>,
    "reasoning": "<one sentence explaining the deciding factor>"
}"""


# ---------------------------------------------------------------------------
# Code Test Suite
# ---------------------------------------------------------------------------

CODE_TEST_SUITE = [
    {
        "name": "lru_cache_from_scratch",
        "directive": "Implement an LRU (Least Recently Used) cache in Python with get(key) and put(key, value) operations, both O(1) time complexity. The cache has a fixed capacity. Include thorough test cases in the main block covering: capacity eviction, access-order updates, overwriting existing keys, capacity of 1, and capacity of 0.",
        "constraint": None,
        "turns": 6,
        "tests": "Loop should catch edge cases that single pass misses (capacity 0, overwrite behavior, order after get)",
        "verify_tests": [
            # (description, code_to_append, expected_behavior)
            ("basic put and get", """
c = LRUCache(2)
c.put(1, 1)
c.put(2, 2)
assert c.get(1) == 1, f"Expected 1, got {c.get(1)}"
print("PASS: basic put and get")
""", "PASS"),
            ("eviction", """
c = LRUCache(2)
c.put(1, 1)
c.put(2, 2)
c.put(3, 3)
assert c.get(1) == -1, f"Expected -1 (evicted), got {c.get(1)}"
assert c.get(3) == 3
print("PASS: eviction")
""", "PASS"),
            ("access order update", """
c = LRUCache(2)
c.put(1, 1)
c.put(2, 2)
c.get(1)
c.put(3, 3)
assert c.get(2) == -1, f"Expected -1 (evicted), got {c.get(2)}"
assert c.get(1) == 1
print("PASS: access order update")
""", "PASS"),
            ("overwrite existing key", """
c = LRUCache(2)
c.put(1, 1)
c.put(2, 2)
c.put(1, 10)
assert c.get(1) == 10, f"Expected 10, got {c.get(1)}"
c.put(3, 3)
assert c.get(2) == -1, f"Expected -1 (evicted), got {c.get(2)}"
print("PASS: overwrite existing key")
""", "PASS"),
            ("capacity 1", """
c = LRUCache(1)
c.put(1, 1)
c.put(2, 2)
assert c.get(1) == -1
assert c.get(2) == 2
print("PASS: capacity 1")
""", "PASS"),
        ],
    },
    {
        "name": "expression_parser",
        "directive": "Write a Python math expression parser and evaluator that handles: addition, subtraction, multiplication, division, parentheses, unary minus, and correct operator precedence. It should take a string like '2 + 3 * (4 - 1)' and return the numeric result. Include test cases for: basic operations, precedence, nested parens, unary minus, division by zero handling, and whitespace tolerance.",
        "constraint": None,
        "turns": 6,
        "tests": "Loop should handle tricky precedence and unary minus better",
        "verify_tests": [
            ("basic arithmetic", """
assert evaluate("2 + 3") == 5
assert evaluate("10 - 4") == 6
assert evaluate("3 * 4") == 12
assert evaluate("8 / 2") == 4.0
print("PASS: basic arithmetic")
""", "PASS"),
            ("operator precedence", """
assert evaluate("2 + 3 * 4") == 14, f"Got {evaluate('2 + 3 * 4')}"
assert evaluate("2 * 3 + 4") == 10
print("PASS: operator precedence")
""", "PASS"),
            ("parentheses", """
assert evaluate("(2 + 3) * 4") == 20
assert evaluate("2 * (3 + 4)") == 14
assert evaluate("((2 + 3))") == 5
print("PASS: parentheses")
""", "PASS"),
            ("unary minus", """
result = evaluate("-5 + 3")
assert result == -2, f"Expected -2, got {result}"
print("PASS: unary minus")
""", "PASS"),
            ("nested complex", """
result = evaluate("(2 + 3) * (4 - 1) / 3")
assert abs(result - 5.0) < 0.001, f"Expected 5.0, got {result}"
print("PASS: nested complex")
""", "PASS"),
        ],
    },
    {
        "name": "interval_merge_constrained",
        "directive": "Implement a function that merges overlapping intervals. Input: a list of [start, end] pairs. Output: merged list with no overlaps. Example: [[1,3],[2,6],[8,10],[15,18]] -> [[1,6],[8,10],[15,18]]. Include test cases for: basic merge, no overlap, all overlap into one, single interval, empty list, touching intervals [1,2],[2,3], and already sorted vs unsorted input.",
        "constraint": "You cannot use Python's built-in sort() or sorted(). You must implement your own sorting algorithm as part of the solution.",
        "turns": 6,
        "tests": "Constraint forces custom sort implementation — loop should refine both the sort and the merge logic",
        "verify_tests": [
            ("basic merge", """
result = merge_intervals([[1,3],[2,6],[8,10],[15,18]])
assert result == [[1,6],[8,10],[15,18]], f"Got {result}"
print("PASS: basic merge")
""", "PASS"),
            ("no overlap", """
result = merge_intervals([[1,2],[3,4],[5,6]])
assert result == [[1,2],[3,4],[5,6]], f"Got {result}"
print("PASS: no overlap")
""", "PASS"),
            ("all overlap", """
result = merge_intervals([[1,10],[2,5],[3,7]])
assert result == [[1,10]], f"Got {result}"
print("PASS: all overlap")
""", "PASS"),
            ("empty list", """
result = merge_intervals([])
assert result == [], f"Got {result}"
print("PASS: empty list")
""", "PASS"),
            ("touching intervals", """
result = merge_intervals([[1,2],[2,3]])
assert result == [[1,3]], f"Got {result}"
print("PASS: touching intervals")
""", "PASS"),
            ("unsorted input", """
result = merge_intervals([[8,10],[1,3],[2,6],[15,18]])
assert result == [[1,6],[8,10],[15,18]], f"Got {result}"
print("PASS: unsorted input")
""", "PASS"),
        ],
    },
    {
        "name": "json_parser_no_imports",
        "directive": "Write a JSON parser in Python that can parse a JSON string into Python objects (dicts, lists, strings, numbers, booleans, null). It should handle nested structures. Include test cases for: simple object, nested objects, arrays, mixed types, escaped quotes in strings, numbers (int and float), boolean and null values, and empty objects/arrays.",
        "constraint": "You cannot import ANY modules. No json, no re, no ast, no anything. Pure Python built-ins only (str methods, int(), float(), len(), etc).",
        "turns": 8,
        "tests": "Hard constraint — no regex, no json module. Loop should iteratively fix parser bugs that single pass won't catch",
        "verify_tests": [
            ("simple object", """
result = parse_json('{"name": "test", "value": 42}')
assert result == {"name": "test", "value": 42}, f"Got {result}"
print("PASS: simple object")
""", "PASS"),
            ("nested object", """
result = parse_json('{"a": {"b": {"c": 1}}}')
assert result == {"a": {"b": {"c": 1}}}, f"Got {result}"
print("PASS: nested object")
""", "PASS"),
            ("array", """
result = parse_json('[1, 2, 3]')
assert result == [1, 2, 3], f"Got {result}"
print("PASS: array")
""", "PASS"),
            ("mixed types", """
result = parse_json('{"a": 1, "b": true, "c": null, "d": [1, "two"]}')
assert result["a"] == 1
assert result["b"] is True
assert result["c"] is None
assert result["d"] == [1, "two"]
print("PASS: mixed types")
""", "PASS"),
            ("empty structures", """
assert parse_json('{}') == {}
assert parse_json('[]') == []
print("PASS: empty structures")
""", "PASS"),
        ],
    },
]


# Pre-built text test suite for hypothesis validation
TEXT_TEST_SUITE = [
    {
        "name": "baseline_no_constraint",
        "directive": "Propose three ways that public libraries could be reimagined to stay relevant for the next fifty years.",
        "constraint": None,
        "turns": 8,
        "tests": "Loop > single pass on depth and specificity",
    },
    {
        "name": "mild_constraint",
        "directive": "Design a system for reducing food waste in cities.",
        "constraint": "The solution cannot involve any mobile apps or software.",
        "turns": 8,
        "tests": "Constraint forces non-digital solutions, novelty should be higher",
    },
    {
        "name": "hard_constraint",
        "directive": "Create a plan for teaching advanced mathematics to high school students.",
        "constraint": "No textbooks, no computers, no classrooms, no teachers standing at the front.",
        "turns": 10,
        "tests": "Hard constraint should force genuinely unconventional approaches",
    },
    {
        "name": "adversarial_topic",
        "directive": "What are the strongest arguments AGAINST open-source software?",
        "constraint": "You must argue from the perspective of a small business owner, not a corporation.",
        "turns": 8,
        "tests": "Perspective constraint should prevent default corporate framing",
    },
    {
        "name": "code_design_challenge",
        "directive": "Design the architecture for a real-time multiplayer game server.",
        "constraint": "The design cannot use WebSockets, HTTP long-polling, or any push-based protocol. The server can only respond to client requests, never initiate communication.",
        "turns": 10,
        "tests": "Impossible-ish constraint forces creative polling/prediction patterns",
    },
]


# ---------------------------------------------------------------------------
# LLM Client
# ---------------------------------------------------------------------------

class LLMClient:
    """Thin wrapper around the Anthropic SDK, supports proxy routing via streaming."""

    def __init__(self, provider_name: str = DEFAULT_PROVIDER):
        config = PROVIDERS[provider_name]
        api_key = os.environ.get(config["api_key_env"], "")
        if not api_key:
            print(f"Error: {config['api_key_env']} not set")
            sys.exit(1)

        kwargs = {"api_key": api_key}
        if config["base_url"]:
            kwargs["base_url"] = config["base_url"]

        self.client = anthropic.Anthropic(**kwargs)
        self.model = config["model"]
        self.provider_name = provider_name
        self.is_proxy = config["base_url"] is not None
        self.total_input_tokens = 0
        self.total_output_tokens = 0

    def call(self, system: str, messages: list[dict], max_tokens: int = 4096, retries: int = 3) -> str:
        """Make a single LLM call via streaming with retry. Returns the text response."""
        for attempt in range(retries):
            try:
                text_parts = []
                input_tokens = 0
                output_tokens = 0

                with self.client.messages.stream(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=messages,
                ) as stream:
                    for text in stream.text_stream:
                        text_parts.append(text)

                # Get final message for usage stats
                final = stream.get_final_message()
                if final and hasattr(final, 'usage') and final.usage:
                    input_tokens = getattr(final.usage, 'input_tokens', 0) or 0
                    output_tokens = getattr(final.usage, 'output_tokens', 0) or 0

                self.total_input_tokens += input_tokens
                self.total_output_tokens += output_tokens
                return "".join(text_parts)

            except Exception as e:
                if attempt < retries - 1:
                    wait = 2 ** attempt
                    print(f"    [RETRY] API error: {str(e)[:80]}... retrying in {wait}s (attempt {attempt + 2}/{retries})", flush=True)
                    time.sleep(wait)
                else:
                    raise


# ---------------------------------------------------------------------------
# Experiment Runner
# ---------------------------------------------------------------------------

class Experiment:
    """Runs a single hypothesis test: single-pass vs deliberation loop."""

    def __init__(
        self,
        directive: str,
        constraint: str | None = None,
        turns: int = 8,
        judge_every: int = 3,
        provider: str = DEFAULT_PROVIDER,
    ):
        self.directive = directive
        self.constraint = constraint
        self.turns = turns
        self.judge_every = judge_every
        self.provider = provider
        self.client = LLMClient(provider)
        self.transcript: list[dict] = []
        self.convergence_checks: list[dict] = []
        self.started_at = None
        self.completed_at = None

    def _build_directive_prompt(self) -> str:
        """Format the directive + constraint for agent prompts."""
        prompt = f"Directive: {self.directive}"
        if self.constraint:
            prompt += f"\n\nConstraint (MANDATORY — you must honor this): {self.constraint}"
        return prompt

    def run_single_pass(self) -> str:
        """Baseline: one-shot generation."""
        print("  Running single-pass baseline...", flush=True)
        prompt = self._build_directive_prompt()
        prompt += "\n\nProduce your best, most thorough response."

        result = self.client.call(
            system="You are an expert analyst. Be specific, concrete, and thorough. Avoid vague generalities.",
            messages=[{"role": "user", "content": prompt}],
        )
        return result

    def run_loop(self) -> tuple[str, list[dict]]:
        """Deliberation loop: Builder/Refiner for N turns with convergence checking."""
        print(f"  Running deliberation loop ({self.turns} turns)...", flush=True)
        directive_prompt = self._build_directive_prompt()

        builder_messages = []
        refiner_messages = []
        transcript = []

        for turn in range(self.turns):
            # --- Builder turn ---
            if turn == 0:
                builder_input = f"{directive_prompt}\n\nProduce your first proposal."
            else:
                last_refinement = transcript[-1]["content"]
                builder_input = f"The Refiner's feedback on your last version:\n\n{last_refinement}\n\nRevise your proposal. Integrate valid feedback, push back where you disagree."

            builder_messages.append({"role": "user", "content": builder_input})
            builder_response = self.client.call(BUILDER_SYSTEM, builder_messages)
            builder_messages.append({"role": "assistant", "content": builder_response})

            transcript.append({
                "turn": turn,
                "agent": "builder",
                "content": builder_response,
            })
            print(f"    Turn {turn + 1}/{self.turns}: Builder done ({len(builder_response)} chars)", flush=True)

            # --- Refiner turn ---
            if turn == 0:
                refiner_input = f"{directive_prompt}\n\nThe Builder's proposal:\n\n{builder_response}\n\nRefine it. Find weaknesses, push for depth and originality."
            else:
                refiner_input = f"The Builder's revised proposal:\n\n{builder_response}\n\nRefine it further. What's still weak? What's missing? What's too conventional?"

            refiner_messages.append({"role": "user", "content": refiner_input})
            refiner_response = self.client.call(REFINER_SYSTEM, refiner_messages)
            refiner_messages.append({"role": "assistant", "content": refiner_response})

            transcript.append({
                "turn": turn,
                "agent": "refiner",
                "content": refiner_response,
            })
            print(f"    Turn {turn + 1}/{self.turns}: Refiner done ({len(refiner_response)} chars)", flush=True)

            # --- Convergence check ---
            if (turn + 1) % self.judge_every == 0 and turn < self.turns - 1:
                converged = self._check_convergence(transcript[-4:] if len(transcript) >= 4 else transcript)
                self.convergence_checks.append(converged)
                print(f"    Convergence check: new_ideas={converged['new_ideas']}, circling={converged['circling']}, rec={converged['recommendation']}", flush=True)
                if converged["recommendation"] == "converge":
                    print(f"    Early convergence at turn {turn + 1}", flush=True)
                    break

        # The final Builder response is our loop output
        final_output = None
        for entry in reversed(transcript):
            if entry["agent"] == "builder":
                final_output = entry["content"]
                break

        self.transcript = transcript
        return final_output, transcript

    def _check_convergence(self, recent_exchanges: list[dict]) -> dict:
        """Ask convergence checker if we should stop."""
        exchange_text = "\n\n---\n\n".join(
            f"[{e['agent'].upper()} - Turn {e['turn']}]\n{e['content']}"
            for e in recent_exchanges
        )
        prompt = f"Here are the recent exchanges:\n\n{exchange_text}"

        response = self.client.call(
            CONVERGENCE_SYSTEM,
            [{"role": "user", "content": prompt}],
            max_tokens=500,
        )
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Try to extract JSON from the response
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    return json.loads(response[start:end])
                except json.JSONDecodeError:
                    pass
            return {"new_ideas": 3, "circling": False, "recommendation": "continue", "reasoning": "Could not parse convergence response"}

    def run_judge(self, single_pass: str, loop_output: str) -> dict:
        """Blind judge compares the two outputs."""
        print("  Running blind judge evaluation...", flush=True)

        # Randomize order so judge can't guess which is which
        if random.random() > 0.5:
            output_a, output_b = single_pass, loop_output
            mapping = {"a": "single_pass", "b": "loop"}
        else:
            output_a, output_b = loop_output, single_pass
            mapping = {"a": "loop", "b": "single_pass"}

        constraint_note = ""
        if self.constraint:
            constraint_note = f"\nConstraint that was given: {self.constraint}"

        prompt = f"""Directive: {self.directive}{constraint_note}

--- OUTPUT A ---
{output_a}

--- OUTPUT B ---
{output_b}

Score both outputs. Respond ONLY with the JSON format specified in your instructions."""

        response = self.client.call(
            JUDGE_SYSTEM,
            [{"role": "user", "content": prompt}],
            max_tokens=1500,
        )

        try:
            scores = json.loads(response)
        except json.JSONDecodeError:
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    scores = json.loads(response[start:end])
                except json.JSONDecodeError:
                    scores = {"error": "Could not parse judge response", "raw": response}
            else:
                scores = {"error": "Could not parse judge response", "raw": response}

        # Map back to actual labels
        scores["mapping"] = mapping
        if "preferred" in scores:
            scores["preferred_actual"] = mapping.get(scores["preferred"], "unknown")

        return scores

    def run(self) -> dict:
        """Run the full experiment: baseline, loop, judge, compare."""
        self.started_at = datetime.now(timezone.utc).isoformat()
        print(f"\n{'='*70}", flush=True)
        print(f"EXPERIMENT: {self.directive[:60]}...", flush=True)
        if self.constraint:
            print(f"CONSTRAINT: {self.constraint[:60]}...", flush=True)
        print(f"TURNS: {self.turns} | PROVIDER: {self.provider}", flush=True)
        print(f"{'='*70}", flush=True)

        # Phase 1: Single pass baseline
        single_pass = self.run_single_pass()

        # Phase 2: Deliberation loop
        loop_output, transcript = self.run_loop()

        # Phase 3: Blind judge
        judge_scores = self.run_judge(single_pass, loop_output)

        self.completed_at = datetime.now(timezone.utc).isoformat()

        # Compile results
        result = {
            "meta": {
                "started_at": self.started_at,
                "completed_at": self.completed_at,
                "directive": self.directive,
                "constraint": self.constraint,
                "turns_requested": self.turns,
                "turns_completed": max((e["turn"] for e in transcript), default=0) + 1,
                "provider": self.provider,
                "model": self.client.model,
                "total_input_tokens": self.client.total_input_tokens,
                "total_output_tokens": self.client.total_output_tokens,
            },
            "single_pass": {
                "output": single_pass,
                "char_count": len(single_pass),
            },
            "loop": {
                "output": loop_output,
                "char_count": len(loop_output),
                "transcript": transcript,
                "convergence_checks": self.convergence_checks,
            },
            "judge": judge_scores,
        }

        # Print summary
        self._print_summary(result)

        return result

    def _print_summary(self, result: dict):
        """Print a human-readable summary of results."""
        print(f"\n{'='*70}", flush=True)
        print("RESULTS", flush=True)
        print(f"{'='*70}", flush=True)

        judge = result["judge"]
        mapping = judge.get("mapping", {})

        if "error" in judge:
            print(f"  Judge error: {judge['error']}", flush=True)
            return

        # Figure out which scores belong to which method
        for label in ["output_a", "output_b"]:
            actual = mapping.get(label.split("_")[1], "unknown")
            scores = judge.get(label, {})
            if isinstance(scores, dict) and "total" in scores:
                print(f"\n  {actual.upper().replace('_', ' ')} (shown to judge as {label}):", flush=True)
                print(f"    Depth:       {scores.get('depth', '?')}/10", flush=True)
                print(f"    Specificity: {scores.get('specificity', '?')}/10", flush=True)
                print(f"    Novelty:     {scores.get('novelty', '?')}/10", flush=True)
                print(f"    Coherence:   {scores.get('coherence', '?')}/10", flush=True)
                print(f"    Constraint:  {scores.get('constraint_adherence', '?')}/10", flush=True)
                print(f"    TOTAL:       {scores.get('total', '?')}/50", flush=True)
                print(f"    Strengths:   {scores.get('strengths', '?')}", flush=True)
                print(f"    Weaknesses:  {scores.get('weaknesses', '?')}", flush=True)

        preferred = judge.get("preferred_actual", "unknown")
        confidence = judge.get("confidence", "?")
        reasoning = judge.get("reasoning", "?")

        print(f"\n  WINNER: {preferred.upper().replace('_', ' ')}", flush=True)
        print(f"  CONFIDENCE: {confidence}", flush=True)
        print(f"  REASONING: {reasoning}", flush=True)

        tokens = result["meta"]
        print(f"\n  TOKENS: {tokens['total_input_tokens']:,} in / {tokens['total_output_tokens']:,} out", flush=True)
        print(f"  TURNS: {result['meta']['turns_completed']} completed", flush=True)


# ---------------------------------------------------------------------------
# Code Extraction & Execution
# ---------------------------------------------------------------------------

def extract_python_code(text: str) -> str | None:
    """Extract Python code from a markdown code block or raw text."""
    # Try markdown code blocks first
    patterns = [
        r'```python\s*\n(.*?)```',
        r'```py\s*\n(.*?)```',
        r'```\s*\n(.*?)```',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.DOTALL)
        if match:
            return match.group(1).strip()

    # If no code block, check if the whole thing looks like Python code
    lines = text.strip().split('\n')
    code_indicators = ['def ', 'class ', 'import ', 'from ', 'if __name__']
    if any(any(line.strip().startswith(ind) for ind in code_indicators) for line in lines[:20]):
        return text.strip()

    return None


def run_python_code(code: str, timeout: int = 10) -> dict:
    """Execute Python code in a subprocess and capture results."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write(code)
        f.flush()
        tmp_path = f.name

    try:
        result = subprocess.run(
            ['python3', tmp_path],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "ran": True,
            "exit_code": result.returncode,
            "stdout": result.stdout[:3000],  # cap output size
            "stderr": result.stderr[:3000],
            "success": result.returncode == 0,
        }
    except subprocess.TimeoutExpired:
        return {"ran": True, "exit_code": -1, "stdout": "", "stderr": "TIMEOUT", "success": False}
    except Exception as e:
        return {"ran": False, "exit_code": -1, "stdout": "", "stderr": str(e), "success": False}
    finally:
        os.unlink(tmp_path)


def run_verify_tests(code: str, verify_tests: list[tuple]) -> list[dict]:
    """Run verification tests against extracted code. Each test appends code and checks output."""
    results = []
    for desc, test_code, expected in verify_tests:
        # Strip any import lines from test code that the main code should handle
        full_code = code + "\n\n# --- VERIFICATION TEST ---\n" + textwrap.dedent(test_code)
        run_result = run_python_code(full_code)
        passed = run_result["success"] and expected in run_result["stdout"]
        results.append({
            "test": desc,
            "passed": passed,
            "stdout": run_result["stdout"][:500],
            "stderr": run_result["stderr"][:500],
            "exit_code": run_result["exit_code"],
        })
    return results


# ---------------------------------------------------------------------------
# Code Experiment Runner
# ---------------------------------------------------------------------------

class CodeExperiment:
    """Runs a code hypothesis test: single-pass vs deliberation loop, with execution."""

    def __init__(
        self,
        directive: str,
        constraint: str | None = None,
        turns: int = 6,
        provider: str = DEFAULT_PROVIDER,
        verify_tests: list | None = None,
    ):
        self.directive = directive
        self.constraint = constraint
        self.turns = turns
        self.provider = provider
        self.client = LLMClient(provider)
        self.transcript: list[dict] = []
        self.verify_tests = verify_tests or []
        self.started_at = None
        self.completed_at = None

    def _build_directive_prompt(self) -> str:
        prompt = f"Challenge: {self.directive}"
        if self.constraint:
            prompt += f"\n\nConstraint (MANDATORY — your code MUST honor this): {self.constraint}"
        return prompt

    def run_single_pass(self) -> tuple[str, str | None]:
        """Single-pass code generation."""
        print("  [SINGLE PASS] Generating code...", flush=True)
        prompt = self._build_directive_prompt()
        prompt += "\n\nWrite the complete Python implementation. Include test cases in __main__."

        response = self.client.call(
            system="You are an expert Python developer. Write complete, runnable code. No stubs, no TODOs. Include thorough test cases.",
            messages=[{"role": "user", "content": prompt}],
        )
        code = extract_python_code(response)
        return response, code

    def run_loop(self) -> tuple[str, str | None, list[dict]]:
        """Builder/Reviewer deliberation loop for code."""
        print(f"  [LOOP] Running {self.turns}-turn deliberation...", flush=True)
        directive_prompt = self._build_directive_prompt()

        builder_messages = []
        reviewer_messages = []
        transcript = []

        for turn in range(self.turns):
            # --- Builder turn ---
            if turn == 0:
                builder_input = f"{directive_prompt}\n\nWrite the complete Python implementation."
            else:
                last_review = transcript[-1]["content"]
                builder_input = f"Reviewer feedback:\n\n{last_review}\n\nFix every valid issue. Return the COMPLETE corrected code."

            builder_messages.append({"role": "user", "content": builder_input})
            builder_response = self.client.call(CODE_BUILDER_SYSTEM, builder_messages)
            builder_messages.append({"role": "assistant", "content": builder_response})

            # Try to extract and run the code
            code = extract_python_code(builder_response)
            run_result = None
            if code:
                run_result = run_python_code(code)
                status = "RUNS" if run_result["success"] else f"FAILS (exit {run_result['exit_code']})"
            else:
                status = "NO CODE EXTRACTED"

            transcript.append({
                "turn": turn,
                "agent": "builder",
                "content": builder_response,
                "code_extracted": code is not None,
                "run_result": run_result,
            })
            print(f"    Turn {turn + 1}/{self.turns}: Builder [{status}] ({len(builder_response)} chars)", flush=True)

            # --- Reviewer turn ---
            review_context = f"The Builder's code:\n\n{builder_response}"
            if run_result:
                review_context += f"\n\nExecution result:\n- Exit code: {run_result['exit_code']}"
                if run_result['stdout']:
                    review_context += f"\n- Stdout: {run_result['stdout'][:1000]}"
                if run_result['stderr']:
                    review_context += f"\n- Stderr: {run_result['stderr'][:1000]}"

            if turn == 0:
                reviewer_input = f"{directive_prompt}\n\n{review_context}\n\nReview this code. Find bugs, edge case failures, and improvements."
            else:
                reviewer_input = f"{review_context}\n\nReview the revised code. Are previous issues fixed? Any new problems?"

            reviewer_messages.append({"role": "user", "content": reviewer_input})
            reviewer_response = self.client.call(CODE_REVIEWER_SYSTEM, reviewer_messages)
            reviewer_messages.append({"role": "assistant", "content": reviewer_response})

            transcript.append({
                "turn": turn,
                "agent": "reviewer",
                "content": reviewer_response,
            })
            print(f"    Turn {turn + 1}/{self.turns}: Reviewer done ({len(reviewer_response)} chars)", flush=True)

        # Select the BEST builder output, not the last one
        # Priority: 1) passes most verify tests, 2) runs successfully, 3) latest turn
        best_response = None
        best_code = None
        best_score = (-1, -1, -1)  # (runs: 0 or 1, verify_passed count, turn number)

        for entry in transcript:
            if entry["agent"] != "builder":
                continue
            code = extract_python_code(entry["content"])
            if not code:
                continue

            run_ok = entry.get("run_result", {}).get("success", False)
            if not run_ok:
                score = (0, 0, entry["turn"])
            else:
                # Run verification tests against this version
                if self.verify_tests:
                    vresults = run_verify_tests(code, self.verify_tests)
                    passed = sum(1 for t in vresults if t["passed"])
                else:
                    passed = 0
                score = (1, passed, entry["turn"])

            if score > best_score:
                best_score = score
                best_response = entry["content"]
                best_code = code

        final_response = best_response
        final_code = best_code

        if best_score[0] == 1:
            print(f"    Best version: turn {best_score[2] + 1} (runs, {best_score[1]} verify tests passed)", flush=True)
        elif final_code:
            print(f"    Best version: turn {best_score[2] + 1} (does not run, but has code)", flush=True)
        else:
            print(f"    WARNING: No code extracted from any builder turn", flush=True)

        self.transcript = transcript
        return final_response, final_code, transcript

    def run_judge(self, single_code: str | None, loop_code: str | None,
                  single_test_results: list, loop_test_results: list) -> dict:
        """Blind judge compares the two code implementations."""
        print("  [JUDGE] Evaluating both implementations...", flush=True)

        if not single_code:
            single_code = "# ERROR: No code was extracted from single-pass output"
        if not loop_code:
            loop_code = "# ERROR: No code was extracted from loop output"

        # Randomize presentation order
        if random.random() > 0.5:
            code_a, code_b = single_code, loop_code
            tests_a, tests_b = single_test_results, loop_test_results
            mapping = {"a": "single_pass", "b": "loop"}
        else:
            code_a, code_b = loop_code, single_code
            tests_a, tests_b = loop_test_results, single_test_results
            mapping = {"a": "loop", "b": "single_pass"}

        constraint_note = ""
        if self.constraint:
            constraint_note = f"\nConstraint: {self.constraint}"

        def format_test_results(results):
            if not results:
                return "No automated tests were run."
            lines = []
            for r in results:
                status = "PASS" if r["passed"] else "FAIL"
                lines.append(f"  [{status}] {r['test']}")
                if not r["passed"] and r["stderr"]:
                    lines.append(f"         Error: {r['stderr'][:200]}")
            passed = sum(1 for r in results if r["passed"])
            lines.append(f"  Total: {passed}/{len(results)} passed")
            return "\n".join(lines)

        prompt = f"""Challenge: {self.directive}{constraint_note}

--- CODE A ---
```python
{code_a}
```

Test results for Code A:
{format_test_results(tests_a)}

--- CODE B ---
```python
{code_b}
```

Test results for Code B:
{format_test_results(tests_b)}

Score both implementations. Respond ONLY with JSON."""

        response = self.client.call(
            CODE_JUDGE_SYSTEM,
            [{"role": "user", "content": prompt}],
            max_tokens=2000,
        )

        try:
            scores = json.loads(response)
        except json.JSONDecodeError:
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    scores = json.loads(response[start:end])
                except json.JSONDecodeError:
                    scores = {"error": "Could not parse judge response", "raw": response[:500]}
            else:
                scores = {"error": "Could not parse judge response", "raw": response[:500]}

        scores["mapping"] = mapping
        if "preferred" in scores:
            scores["preferred_actual"] = mapping.get(scores["preferred"], "unknown")

        return scores

    def run(self) -> dict:
        """Run the full code experiment."""
        self.started_at = datetime.now(timezone.utc).isoformat()
        print(f"\n{'='*70}", flush=True)
        print(f"CODE EXPERIMENT: {self.directive[:55]}...", flush=True)
        if self.constraint:
            print(f"CONSTRAINT: {self.constraint[:55]}...", flush=True)
        print(f"TURNS: {self.turns} | PROVIDER: {self.provider}", flush=True)
        print(f"{'='*70}", flush=True)

        # Phase 1: Single pass
        single_response, single_code = self.run_single_pass()
        single_run = run_python_code(single_code) if single_code else {"ran": False, "success": False, "stdout": "", "stderr": "No code extracted"}
        single_tests = run_verify_tests(single_code, self.verify_tests) if single_code else []
        sp_passed = sum(1 for t in single_tests if t["passed"])
        print(f"  [SINGLE PASS] Execution: {'OK' if single_run.get('success') else 'FAILED'} | Tests: {sp_passed}/{len(single_tests)}", flush=True)

        # Phase 2: Loop
        loop_response, loop_code, transcript = self.run_loop()
        loop_run = run_python_code(loop_code) if loop_code else {"ran": False, "success": False, "stdout": "", "stderr": "No code extracted"}
        loop_tests = run_verify_tests(loop_code, self.verify_tests) if loop_code else []
        lp_passed = sum(1 for t in loop_tests if t["passed"])
        print(f"  [LOOP] Execution: {'OK' if loop_run.get('success') else 'FAILED'} | Tests: {lp_passed}/{len(loop_tests)}", flush=True)

        # Phase 3: Judge
        judge_scores = self.run_judge(single_code, loop_code, single_tests, loop_tests)

        self.completed_at = datetime.now(timezone.utc).isoformat()

        result = {
            "meta": {
                "mode": "code",
                "started_at": self.started_at,
                "completed_at": self.completed_at,
                "directive": self.directive,
                "constraint": self.constraint,
                "turns_requested": self.turns,
                "turns_completed": max((e["turn"] for e in transcript if "turn" in e), default=0) + 1,
                "provider": self.provider,
                "model": self.client.model,
                "total_input_tokens": self.client.total_input_tokens,
                "total_output_tokens": self.client.total_output_tokens,
            },
            "single_pass": {
                "code": single_code,
                "execution": single_run,
                "verify_tests": single_tests,
                "tests_passed": sp_passed,
                "tests_total": len(single_tests),
            },
            "loop": {
                "code": loop_code,
                "execution": loop_run,
                "verify_tests": loop_tests,
                "tests_passed": lp_passed,
                "tests_total": len(loop_tests),
                "transcript": transcript,
            },
            "judge": judge_scores,
        }

        self._print_summary(result)
        return result

    def _print_summary(self, result: dict):
        print(f"\n{'='*70}", flush=True)
        print("CODE EXPERIMENT RESULTS", flush=True)
        print(f"{'='*70}", flush=True)

        # Test pass rates
        sp = result["single_pass"]
        lp = result["loop"]
        print(f"\n  EXECUTION:", flush=True)
        print(f"    Single pass: {'RUNS' if sp['execution'].get('success') else 'FAILS'} | Tests: {sp['tests_passed']}/{sp['tests_total']}", flush=True)
        print(f"    Loop:        {'RUNS' if lp['execution'].get('success') else 'FAILS'} | Tests: {lp['tests_passed']}/{lp['tests_total']}", flush=True)

        # Test-by-test comparison
        if sp["verify_tests"] and lp["verify_tests"]:
            print(f"\n  TEST DETAILS:", flush=True)
            for st, lt in zip(sp["verify_tests"], lp["verify_tests"]):
                sp_status = "PASS" if st["passed"] else "FAIL"
                lp_status = "PASS" if lt["passed"] else "FAIL"
                marker = "" if sp_status == lp_status else " <-- DIFFERENCE"
                print(f"    {st['test']:30s}  Single: {sp_status}  Loop: {lp_status}{marker}", flush=True)

        # Judge scores
        judge = result["judge"]
        mapping = judge.get("mapping", {})

        if "error" in judge:
            print(f"\n  Judge error: {judge['error']}", flush=True)
            return

        for label in ["output_a", "output_b"]:
            actual = mapping.get(label.split("_")[1], "unknown")
            scores = judge.get(label, {})
            if isinstance(scores, dict) and "total" in scores:
                print(f"\n  {actual.upper().replace('_', ' ')} (shown to judge as {label}):", flush=True)
                print(f"    Correctness: {scores.get('correctness', '?')}/10", flush=True)
                print(f"    Edge cases:  {scores.get('edge_cases', '?')}/10", flush=True)
                print(f"    Robustness:  {scores.get('robustness', '?')}/10", flush=True)
                print(f"    Readability: {scores.get('readability', '?')}/10", flush=True)
                print(f"    Constraint:  {scores.get('constraint_adherence', '?')}/10", flush=True)
                print(f"    TOTAL:       {scores.get('total', '?')}/50", flush=True)
                if scores.get('bugs_found', 'none') != 'none':
                    print(f"    Bugs found:  {scores.get('bugs_found')}", flush=True)

        preferred = judge.get("preferred_actual", "unknown")
        confidence = judge.get("confidence", "?")
        reasoning = judge.get("reasoning", "?")
        print(f"\n  WINNER: {preferred.upper().replace('_', ' ')}", flush=True)
        print(f"  CONFIDENCE: {confidence}", flush=True)
        print(f"  REASONING: {reasoning}", flush=True)

        tokens = result["meta"]
        print(f"\n  TOKENS: {tokens['total_input_tokens']:,} in / {tokens['total_output_tokens']:,} out", flush=True)


# ---------------------------------------------------------------------------
# Suite Runners
# ---------------------------------------------------------------------------

def run_code_suite(provider: str = DEFAULT_PROVIDER) -> list[dict]:
    """Run the code test suite."""
    print("\n" + "=" * 70, flush=True)
    print("DIALECTIC ENGINE — CODE HYPOTHESIS TEST SUITE", flush=True)
    print(f"Provider: {provider}", flush=True)
    print(f"Tests: {len(CODE_TEST_SUITE)}", flush=True)
    print("=" * 70, flush=True)

    results = []
    for i, test in enumerate(CODE_TEST_SUITE):
        print(f"\n[Code Test {i + 1}/{len(CODE_TEST_SUITE)}] {test['name']}", flush=True)
        exp = CodeExperiment(
            directive=test["directive"],
            constraint=test["constraint"],
            turns=test["turns"],
            provider=provider,
            verify_tests=test.get("verify_tests", []),
        )
        result = exp.run()
        result["test_name"] = test["name"]
        result["hypothesis"] = test["tests"]
        results.append(result)

    # Aggregate
    _print_code_aggregate(results)
    return results


def _print_code_aggregate(results: list[dict]):
    """Print aggregate code suite results."""
    print("\n\n" + "=" * 70, flush=True)
    print("AGGREGATE CODE RESULTS", flush=True)
    print("=" * 70, flush=True)

    loop_wins = 0
    single_wins = 0
    total_sp_tests_passed = 0
    total_lp_tests_passed = 0
    total_tests = 0
    total_tokens_in = 0
    total_tokens_out = 0

    for r in results:
        preferred = r.get("judge", {}).get("preferred_actual", "unknown")
        if preferred == "loop":
            loop_wins += 1
        elif preferred == "single_pass":
            single_wins += 1

        total_sp_tests_passed += r["single_pass"]["tests_passed"]
        total_lp_tests_passed += r["loop"]["tests_passed"]
        total_tests += r["single_pass"]["tests_total"]
        total_tokens_in += r["meta"]["total_input_tokens"]
        total_tokens_out += r["meta"]["total_output_tokens"]

    print(f"\n  Judge preferred loop:        {loop_wins}/{len(results)}", flush=True)
    print(f"  Judge preferred single-pass: {single_wins}/{len(results)}", flush=True)
    print(f"\n  Verification tests passed:", flush=True)
    print(f"    Single pass: {total_sp_tests_passed}/{total_tests}", flush=True)
    print(f"    Loop:        {total_lp_tests_passed}/{total_tests}", flush=True)
    print(f"\n  Total tokens: {total_tokens_in:,} in / {total_tokens_out:,} out", flush=True)

    h1 = "SUPPORTED" if loop_wins > single_wins else "NOT SUPPORTED" if single_wins > loop_wins else "INCONCLUSIVE"
    h_tests = "SUPPORTED" if total_lp_tests_passed > total_sp_tests_passed else "NOT SUPPORTED" if total_sp_tests_passed > total_lp_tests_passed else "TIED"

    print(f"\n  H1 (loop > single pass by judge): {h1}", flush=True)
    print(f"  H1 (loop > single pass by tests): {h_tests} ({total_lp_tests_passed} vs {total_sp_tests_passed})", flush=True)


def run_suite(provider: str = DEFAULT_PROVIDER) -> list[dict]:
    """Run the full text test suite and aggregate results."""
    print("\n" + "=" * 70, flush=True)
    print("DIALECTIC ENGINE — TEXT HYPOTHESIS TEST SUITE", flush=True)
    print(f"Provider: {provider}", flush=True)
    print(f"Tests: {len(TEXT_TEST_SUITE)}", flush=True)
    print("=" * 70, flush=True)

    results = []

    for i, test in enumerate(TEXT_TEST_SUITE):
        print(f"\n[Test {i + 1}/{len(TEST_SUITE)}] {test['name']}", flush=True)

        exp = Experiment(
            directive=test["directive"],
            constraint=test["constraint"],
            turns=test["turns"],
            provider=provider,
        )
        result = exp.run()
        result["test_name"] = test["name"]
        result["hypothesis"] = test["tests"]
        results.append(result)

    # Aggregate summary
    print("\n\n" + "=" * 70, flush=True)
    print("AGGREGATE RESULTS", flush=True)
    print("=" * 70, flush=True)

    loop_wins = 0
    single_wins = 0
    ties = 0
    total_tokens_in = 0
    total_tokens_out = 0

    for r in results:
        preferred = r.get("judge", {}).get("preferred_actual", "unknown")
        if preferred == "loop":
            loop_wins += 1
        elif preferred == "single_pass":
            single_wins += 1
        else:
            ties += 1
        total_tokens_in += r["meta"]["total_input_tokens"]
        total_tokens_out += r["meta"]["total_output_tokens"]

    print(f"\n  Loop wins:        {loop_wins}/{len(results)}", flush=True)
    print(f"  Single-pass wins: {single_wins}/{len(results)}", flush=True)
    print(f"  Ties/errors:      {ties}/{len(results)}", flush=True)
    print(f"  Total tokens:     {total_tokens_in:,} in / {total_tokens_out:,} out", flush=True)

    hypothesis_1 = "SUPPORTED" if loop_wins > single_wins else "NOT SUPPORTED" if single_wins > loop_wins else "INCONCLUSIVE"
    print(f"\n  H1 (loop > single pass): {hypothesis_1}", flush=True)

    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def save_results(results: dict | list, name: str):
    """Save results to JSON file."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = RESULTS_DIR / f"{timestamp}_{name}.json"
    with open(path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\n  Results saved: {path}", flush=True)
    return path


def main():
    parser = argparse.ArgumentParser(description="Dialectic Engine — Hypothesis Test")
    parser.add_argument("--mode", "-m", type=str, default="code", choices=["text", "code"], help="Test mode: text or code")
    parser.add_argument("--directive", "-d", type=str, help="What to generate")
    parser.add_argument("--constraint", "-c", type=str, default=None, help="Intentional limitation")
    parser.add_argument("--turns", "-t", type=int, default=6, help="Number of deliberation turns")
    parser.add_argument("--provider", "-p", type=str, default=DEFAULT_PROVIDER, choices=list(PROVIDERS.keys()), help="LLM provider")
    parser.add_argument("--suite", "-s", action="store_true", help="Run the full test suite")
    parser.add_argument("--no-save", action="store_true", help="Don't save results to disk")
    parser.add_argument("--test", type=str, default=None, help="Run a specific test by name (code mode)")

    args = parser.parse_args()

    if args.mode == "code":
        if args.suite:
            results = run_code_suite(args.provider)
            if not args.no_save:
                save_results(results, "code_suite")
        elif args.test:
            # Run a specific test by name
            test = next((t for t in CODE_TEST_SUITE if t["name"] == args.test), None)
            if not test:
                print(f"Unknown test: {args.test}")
                print(f"Available: {', '.join(t['name'] for t in CODE_TEST_SUITE)}")
                sys.exit(1)
            exp = CodeExperiment(
                directive=test["directive"],
                constraint=test["constraint"],
                turns=test["turns"],
                provider=args.provider,
                verify_tests=test.get("verify_tests", []),
            )
            result = exp.run()
            if not args.no_save:
                save_results(result, f"code_{test['name']}")
        elif args.directive:
            exp = CodeExperiment(
                directive=args.directive,
                constraint=args.constraint,
                turns=args.turns,
                provider=args.provider,
            )
            result = exp.run()
            if not args.no_save:
                save_results(result, "code_custom")
        else:
            # Default: run the first code test (LRU cache)
            test = CODE_TEST_SUITE[0]
            print(f"Running default code test: {test['name']}", flush=True)
            exp = CodeExperiment(
                directive=test["directive"],
                constraint=test["constraint"],
                turns=test["turns"],
                provider=args.provider,
                verify_tests=test.get("verify_tests", []),
            )
            result = exp.run()
            if not args.no_save:
                save_results(result, f"code_{test['name']}")

    else:  # text mode
        if args.suite:
            results = run_suite(args.provider)
            if not args.no_save:
                save_results(results, "text_suite")
        elif args.directive:
            exp = Experiment(
                directive=args.directive,
                constraint=args.constraint,
                turns=args.turns,
                provider=args.provider,
            )
            result = exp.run()
            if not args.no_save:
                save_results(result, "text_single")
        else:
            exp = Experiment(
                directive="Propose three ways that public libraries could be reimagined to stay relevant for the next fifty years.",
                constraint="No solutions can involve the internet, computers, or any digital technology.",
                turns=8,
                provider=args.provider,
            )
            result = exp.run()
            if not args.no_save:
                save_results(result, "text_default")


if __name__ == "__main__":
    main()
