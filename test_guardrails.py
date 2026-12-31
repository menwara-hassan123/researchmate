"""Quick test for step 4: try good and bad research questions."""
import asyncio

from agents import InputGuardrailTripwireTriggered, Runner

from guardrails import validate_question
from research_agents import planner_agent

QUESTIONS = [
    "",                                   # empty
    "AI?",                                # too short
    "x" * 600,                            # too long
    "hello, how are you today?",          # not a research question
    "Research the latest trends in Generative AI.",   # valid
]


async def main():
    for q in QUESTIONS:
        label = (q[:40] + "...") if len(q) > 40 else repr(q)
        error = validate_question(q)
        if error:
            print(f"[BLOCKED by validation] {label} -> {error}")
            continue
        try:
            plan = (await Runner.run(planner_agent, q)).final_output
            print(f"[OK] {label} -> plan with {len(plan.tasks)} tasks")
        except InputGuardrailTripwireTriggered as e:
            reason = e.guardrail_result.output.output_info.reason
            print(f"[BLOCKED by guardrail] {label} -> {reason}")


asyncio.run(main())