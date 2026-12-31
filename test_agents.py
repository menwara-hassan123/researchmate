"""Quick test for step 3: plan the research, then research the FIRST task only."""
import asyncio

from agents import Runner

from research_agents import planner_agent, researcher_agent


async def main():
    question = "Compare Python, Django, and FastAPI for enterprise applications."

    plan = (await Runner.run(planner_agent, question)).final_output
    print(f"PLAN: {len(plan.tasks)} tasks")
    for t in plan.tasks:
        print(f"  {t.id}. {t.topic}")

    task = plan.tasks[0]
    print(f"\nRESEARCHING task {task.id}: {task.question}")
    finding = (await Runner.run(researcher_agent, f"Task {task.id} ({task.topic}): {task.question}")).final_output
    print("Status:", finding.status, "| Confidence:", finding.confidence)
    print("Summary:", finding.summary)
    print("Sources:")
    for s in finding.sources:
        print("  -", s.title, s.url)


asyncio.run(main())