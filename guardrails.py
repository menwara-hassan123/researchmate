"""
Step 4: Guardrails.

1. validate_question(): fast Python checks (empty, too short, too long). No model call.
2. research_question_guardrail: an SDK input guardrail on the Planner. A small agent decides
   whether the input is a real research question. If not, the run stops immediately.
3. check_report_sources(): after the Writer, remove any reference URL that did not come
   from the web search findings (so no invented sources are shown).
"""
from pydantic import BaseModel

from agents import (Agent, GuardrailFunctionOutput, RunContextWrapper, Runner,
                    TResponseInputItem, input_guardrail)

from config import MAX_QUESTION_CHARS, MIN_QUESTION_CHARS, MODEL


# ---------- 1) Simple checks ----------
def validate_question(question: str) -> str | None:
    """Return an error message if the question is not acceptable, otherwise None."""
    q = (question or "").strip()
    if not q:
        return "Please enter a research question."
    if len(q) < MIN_QUESTION_CHARS:
        return f"The question is too short (minimum {MIN_QUESTION_CHARS} characters)."
    if len(q) > MAX_QUESTION_CHARS:
        return f"The question is too long ({len(q)} characters, maximum {MAX_QUESTION_CHARS})."
    return None


# ---------- 2) SDK input guardrail ----------
class QuestionCheck(BaseModel):
    is_research_question: bool
    reason: str


question_checker_agent = Agent(
    name="Question Checker",
    model=MODEL,
    instructions=(
        "Decide if the input is a genuine research question or topic that can be researched on the web "
        "(for example: compare technologies, explain trends, investigate a subject). "
        "NOT valid: greetings, small talk, random characters, requests to write code or essays unrelated "
        "to research, or harmful/illegal requests. Give a one-sentence reason."
    ),
    output_type=QuestionCheck,
)


@input_guardrail
async def research_question_guardrail(
    ctx: RunContextWrapper, agent: Agent, input: str | list[TResponseInputItem]
) -> GuardrailFunctionOutput:
    result = await Runner.run(question_checker_agent, input, context=ctx.context)
    check = result.final_output
    return GuardrailFunctionOutput(
        output_info=check,
        tripwire_triggered=not check.is_research_question,   # True = stop the run
    )


# ---------- 3) Source check on the final report ----------
def _normalize(url: str) -> str:
    return url.split("?utm_source")[0].rstrip("/").lower()


def check_report_sources(report, findings) -> list[str]:
    """Keep only references whose URL appears in the findings. Returns the removed URLs."""
    found = {_normalize(s.url) for f in findings for s in f.sources}
    removed = [r.url for r in report.references if _normalize(r.url) not in found]
    report.references = [r for r in report.references if _normalize(r.url) in found]
    return removed