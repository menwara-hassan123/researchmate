"""Quick test for step 5: run the planner + one researcher with full tracing and logging."""
import asyncio

from agents import trace

from research_agents import planner_agent, researcher_agent
from tracing_logger import RunLogger


async def main():
    question = "Compare cloud platforms for deploying AI applications."
    run = RunLogger(question, session_id="test-session")

    with trace("ResearchMate test", trace_id=run.trace_id, group_id=run.session_id):
        try:
            plan = (await run.run_agent(planner_agent, question, "1. Plan")).final_output
            task = plan.tasks[0]
            await run.run_agent(researcher_agent, f"Task {task.id} ({task.topic}): {task.question}",
                                f"2. Research task {task.id}")
            run.finish("success")
        except Exception:
            run.finish("failed")

    print("\n" + run.trace_markdown())
    print("\nTotal:", run.total_duration, "s | tokens:", run.tokens)
    print("SDK spans captured:", len(run.sdk_spans))
    print("Log files: logs/" + run.run_id + ".log and .json")
    print("OpenAI trace:", run.to_dict()["openai_trace_url"])


asyncio.run(main())