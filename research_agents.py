"""
Step 3: The agents. Each one has ONE clear job and returns a Pydantic model.

Planner  -> ResearchPlan
Researcher (web search) -> ResearchFinding     (one per task, run in parallel later)
Analyst (+ Fact Checker as a tool) -> Analysis
Writer   -> ResearchReport
Email    -> EmailDraft   (uses the send_email function tool)
"""
from agents import Agent, WebSearchTool
from guardrails import research_question_guardrail
from config import MODEL
from models import Analysis, EmailDraft, ResearchFinding, ResearchPlan, ResearchReport
from tools import send_email


# 1) Research Planner
planner_agent = Agent(
    name="Research Planner",
    model=MODEL,
    instructions=(
        "You plan research. Read the user's research question and break it into 2 to 5 focused, "
        "non-overlapping research tasks that together answer it. Each task must have a clear question "
        "that a web researcher can search for. List the kinds of information that must be collected."
    ),
    output_type=ResearchPlan,
    input_guardrails=[research_question_guardrail],   # stops non-research input
)
# 2) Web Researcher (uses OpenAI's hosted web search)
#    It returns plain-text notes. A second small agent turns the notes into a ResearchFinding.
#    Doing search + strict JSON in one step sometimes produced invalid JSON, so we split it.
researcher_agent = Agent(
    name="Web Researcher",
    model=MODEL,
    instructions=(
        "You research ONE task using the web search tool. Search the web, then write research notes "
        "in plain text with this layout:\n"
        "SUMMARY: one short paragraph\n"
        "KEY POINTS: 3-6 bullet points, each supported by a source you actually found\n"
        "SOURCES: one line per source as 'title | url' (real URLs from the search only, max 6)\n"
        "CONFIDENCE: high, medium or low (low if sources are few, old, or disagree)\n"
        "Never invent URLs or facts. If the search returns nothing useful, write only: NO RESULTS: <reason>"
    ),
    tools=[WebSearchTool()],
)

# Turns the researcher's notes into a structured ResearchFinding (no tools, no new facts)
finding_formatter_agent = Agent(
    name="Finding Formatter",
    model=MODEL,
    instructions=(
        "Convert the research notes you receive into a ResearchFinding. Copy facts and URLs exactly; "
        "do not add anything new. Use the task id and topic given in the input. "
        "If the notes start with 'NO RESULTS', set status='failed', put the reason in 'error', and leave "
        "key_points and sources empty. Otherwise status='success' and error=null."
    ),
    output_type=ResearchFinding,
)

# Extra agent, used as a TOOL by the analyst (agent-as-tool orchestration)
fact_checker_agent = Agent(
    name="Fact Checker",
    model=MODEL,
    instructions=(
        "You verify ONE claim with a web search. Answer in 2-3 sentences: say whether the claim is "
        "supported, contradicted, or unclear, and give the source URL(s)."
    ),
    tools=[WebSearchTool()],
)

# 3) Research Analyst
analyst_agent = Agent(
    name="Research Analyst",
    model=MODEL,
    instructions=(
        "You analyse research findings collected by other agents. Identify key insights, similarities, "
        "differences, and trends. List missing or conflicting information in gaps_or_conflicts. "
        "Put any claim that is not clearly supported by a source into unverified_claims. "
        "If two findings conflict on an important point, you may call verify_claim (at most 2 times). "
        "Findings with status 'failed' mean that task could not be researched: mention it as a gap."
    ),
    tools=[
        fact_checker_agent.as_tool(
            tool_name="verify_claim",
            tool_description="Check one specific claim with a fresh web search and return the verdict.",
        )
    ],
    output_type=Analysis,
)

# 4) Report Writer
writer_agent = Agent(
    name="Report Writer",
    model=MODEL,
        instructions=(
        "You plan research. Read the user's research question and break it into 2 to 5 focused, "
        "non-overlapping research tasks that together answer it. Each task must have a clear question "
        "that a web researcher can search for. List the kinds of information that must be collected. "
        "If the conversation history contains earlier research, use it to understand follow-up "
        "questions (e.g. 'now focus on pricing' refers to the previous topic)."
    ),
    output_type=ResearchReport,
)

# 5) Email Agent
email_agent = Agent(
    name="Email Agent",
    model=MODEL,
    instructions=(
        "You prepare an email that delivers a research report. Write a short subject and a body with a "
        "3-5 sentence summary, followed by the full report text. Then call send_email exactly once. "
        "If the tool says the email is NOT configured, set sent=false (it is only a preview). "
        "Set sent=true only if the tool confirms it was sent."
    ),
    tools=[send_email],
    output_type=EmailDraft,
)