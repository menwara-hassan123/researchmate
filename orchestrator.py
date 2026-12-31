"""
Step 6: Code-based orchestration of the whole research workflow.

question -> validate -> Planner -> Researchers (in PARALLEL with asyncio.gather)
         -> Analyst (uses Fact Checker as a tool) -> Writer -> source check -> Email Agent

- Sequential execution: each step waits for the previous one.
- Parallel execution: all research tasks run at the same time.
- Structured exchange: agents pass Pydantic objects (as JSON) to each other.
- Sessions: the Planner uses a SQLiteSession, so follow-up questions remember earlier runs.
- Every agent call goes through RunLogger (tracing + logs).
"""
import asyncio
import json
from dataclasses import dataclass, field

from agents import InputGuardrailTripwireTriggered, ModelBehaviorError, SQLiteSession, trace

from config import EMAIL_TO, SESSION_DB
from guardrails import check_report_sources, validate_question
from models import ResearchFinding, ResearchReport
from research_agents import (analyst_agent, email_agent, finding_formatter_agent,
                             planner_agent, researcher_agent, writer_agent)
from tracing_logger import RunLogger

RESEARCH_TIMEOUT_S = 120     # one research task may not take longer than this


@dataclass
class ResearchResult:
    status: str                      # success | partial | rejected | failed
    message: str = ""
    run_id: str = ""
    plan: object = None
    findings: list = field(default_factory=list)
    analysis: object = None
    report: object = None
    report_markdown: str = ""
    email: object = None
    removed_references: list = field(default_factory=list)
    trace_markdown: str = ""
    log: dict = field(default_factory=dict)


def to_json(obj):
    """Pydantic object(s) -> JSON text, to pass structured data to the next agent."""
    if isinstance(obj, list):
        return json.dumps([o.model_dump() for o in obj], indent=2, ensure_ascii=False)
    return obj.model_dump_json(indent=2)


def report_to_markdown(report: ResearchReport) -> str:
    parts = [f"# {report.title}", "## Introduction", report.introduction]
    for s in report.sections:
        parts += [f"## {s.heading}", s.content]
    parts += ["## Conclusion", report.conclusion, "## Limitations", report.limitations, "## References"]
    parts += [f"{i}. [{r.title}]({r.url})" for i, r in enumerate(report.references, 1)] or ["(none)"]
    return "\n\n".join(parts)


async def research_one_task(run, task, simulate_failure=False):
    """Research one task in two steps: web search (notes) -> formatter (ResearchFinding).
    Never raises: a failure becomes a 'failed' finding. Invalid JSON from the formatter is retried once."""
    step = f"2. Research task {task.id}"
    if simulate_failure:
        error = "RuntimeError: Simulated web search failure (testing tool failure handling)"
        run.steps.append({"step": step, "agent": researcher_agent.name, "status": "failed",
                          "error": error, "duration_s": 0, "input": task.question})
        run.log(f"AGENT FAILED | {step} | {error}")
        return _failed_finding(task, error)

    # Step A: web search -> plain-text notes
    try:
        search = await asyncio.wait_for(
            run.run_agent(researcher_agent, f"Task {task.id} ({task.topic}): {task.question}", step),
            timeout=RESEARCH_TIMEOUT_S,
        )
    except Exception as e:                         # timeout, network, web search error...
        return _failed_finding(task, f"{type(e).__name__}: {e}")
    notes = search.final_output

    # Step B: notes -> structured ResearchFinding (retry once on invalid JSON)
    formatter_input = f"Task id: {task.id}\nTopic: {task.topic}\n\nResearch notes:\n{notes}"
    for attempt in (1, 2):
        label = f"2. Format task {task.id}" + (" (retry)" if attempt == 2 else "")
        try:
            result = await run.run_agent(finding_formatter_agent, formatter_input, label)
            return result.final_output
        except ModelBehaviorError as e:
            if attempt == 1:
                run.log(f"RETRY | {label} | invalid output, trying once more")
                continue
            return _failed_finding(task, f"{type(e).__name__}: {e}")
        except Exception as e:
            return _failed_finding(task, f"{type(e).__name__}: {e}")


def _failed_finding(task, error):
    return ResearchFinding(task_id=task.id, topic=task.topic, summary="No results: the research failed.",
                           key_points=[], sources=[], confidence="low", status="failed", error=error)


async def run_research(question: str, session_id: str, simulate_tool_failure=False) -> ResearchResult:
    # ---- Guardrail 1: simple validation (no model call) ----
    error = validate_question(question)
    if error:
        return ResearchResult(status="rejected", message=error)
    question = question.strip()

    run = RunLogger(question, session_id)
    session = SQLiteSession(session_id, SESSION_DB)
    out = ResearchResult(status="running", run_id=run.run_id)

    with trace("ResearchMate", trace_id=run.trace_id, group_id=session_id):
        try:
            # ---- 1) PLAN (sequential, with session memory + input guardrail) ----
            try:
                plan_result = await run.run_agent(planner_agent, question, "1. Plan", session=session)
            except InputGuardrailTripwireTriggered as e:
                out.status = "rejected"
                out.message = "Not a research question: " + e.guardrail_result.output.output_info.reason
                run.finish("rejected")
                return _finish(out, run)
            out.plan = plan_result.final_output

            # ---- 2) RESEARCH (parallel) ----
            run.log(f"PARALLEL START | {len(out.plan.tasks)} research tasks with asyncio.gather")
            out.findings = await asyncio.gather(*[
                research_one_task(run, t, simulate_failure=(simulate_tool_failure and i == 0))
                for i, t in enumerate(out.plan.tasks)
            ])
            ok = [f for f in out.findings if f.status == "success"]
            run.log(f"PARALLEL END | {len(ok)}/{len(out.findings)} tasks succeeded")
            if not ok:
                out.status, out.message = "failed", "No search results were available for any task."
                run.finish("failed")
                return _finish(out, run)

            # ---- 3) ANALYSE (sequential) ----
            analysis_input = f"Research question: {question}\n\nFindings (JSON):\n{to_json(out.findings)}"
            out.analysis = (await run.run_agent(analyst_agent, analysis_input, "3. Analyse")).final_output

            # ---- 4) WRITE (sequential) ----
            writer_input = (f"Research plan:\n{to_json(out.plan)}\n\nFindings:\n{to_json(out.findings)}"
                            f"\n\nAnalysis:\n{to_json(out.analysis)}")
            out.report = (await run.run_agent(writer_agent, writer_input, "4. Write report")).final_output

            # ---- Guardrail 3: only keep references that came from the web search ----
            out.removed_references = check_report_sources(out.report, out.findings)
            if out.removed_references:
                run.log(f"SOURCE CHECK | removed unverified references: {out.removed_references}")
            out.report_markdown = report_to_markdown(out.report)
            with open(f"logs/{run.run_id}_report.md", "w", encoding="utf-8") as f:
                f.write(out.report_markdown)

            # ---- 5) EMAIL (a failure here does not fail the whole run) ----
            try:
                email_input = (f"Recipient: {EMAIL_TO or 'recipient@example.com'}\n\n"
                               f"Report:\n{out.report_markdown}")
                out.email = (await run.run_agent(email_agent, email_input, "5. Email")).final_output
            except Exception as e:
                run.log(f"EMAIL step failed, continuing without email: {e}")

            failed = len(out.findings) - len(ok)
            out.status = "partial" if failed else "success"
            out.message = (f"{failed} research task(s) failed; the report notes the gaps." if failed
                           else "Research completed successfully.")
            run.finish(out.status)

        except Exception as e:
            out.status, out.message = "failed", f"The research run failed: {type(e).__name__}: {e}"
            run.finish("failed")

    return _finish(out, run)


def _finish(out, run):
    out.trace_markdown = run.trace_markdown()
    out.log = run.to_dict()
    return out


# Quick test: python orchestrator.py
if __name__ == "__main__":
    async def main():
        r = await run_research("Compare Python, Django, and FastAPI for enterprise applications.",
                               session_id="test-session")
        print("\nSTATUS:", r.status, "-", r.message)
        print("\n" + r.trace_markdown)
        if r.report:
            print("\nREPORT:", r.report.title, f"({len(r.report.sections)} sections, "
                  f"{len(r.report.references)} references)")
        if r.email:
            print("EMAIL:", r.email.subject, "| sent:", r.email.sent)
        print("Duration:", r.log.get("total_duration_s"), "s | tokens:", r.log.get("tokens"))
    asyncio.run(main())