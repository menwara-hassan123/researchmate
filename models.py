
from typing import Literal

from pydantic import BaseModel, Field


# Planner 
class ResearchTask(BaseModel):
    id: int = Field(description="Task number, starting at 1")
    topic: str = Field(description="Short title of the sub-topic")
    question: str = Field(description="The exact question the web researcher should answer")
    reason: str = Field(description="Why this task matters for the main question")


class ResearchPlan(BaseModel):
    research_question: str = Field(description="The user's question, restated clearly")
    objective: str = Field(description="What the final report should achieve")
    information_needed: list[str] = Field(description="Kinds of information to collect")
    tasks: list[ResearchTask] = Field(description="Between 2 and 5 focused research tasks")


# Web researcher
class Source(BaseModel):
    title: str
    url: str


class ResearchFinding(BaseModel):
    task_id: int
    topic: str
    summary: str = Field(description="What was found, in a short paragraph")
    key_points: list[str] = Field(description="Important facts, each one supported by a source")
    sources: list[Source] = Field(description="Real URLs returned by the web search")
    confidence: Literal["high", "medium", "low"] = Field(
        description="How well the sources support the findings")
    status: Literal["success", "failed"] = Field(
        description="'success' normally; 'failed' if nothing reliable was found")
    error: str | None = Field(description="Error message if status is 'failed', otherwise null")


# Analyst 
class Analysis(BaseModel):
    key_insights: list[str]
    similarities: list[str]
    differences: list[str]
    trends: list[str]
    gaps_or_conflicts: list[str] = Field(description="Missing or conflicting information")
    unverified_claims: list[str] = Field(
        description="Claims that no source clearly supports; they must not be stated as facts")


# Writer 
class ReportSection(BaseModel):
    heading: str
    content: str = Field(description="Markdown text of the section")


class ResearchReport(BaseModel):
    title: str
    introduction: str
    sections: list[ReportSection] = Field(description="The main findings, one section per theme")
    conclusion: str
    limitations: str = Field(description="What could not be verified or is uncertain")
    references: list[Source]


#  Email 
class EmailDraft(BaseModel):
    to: str
    subject: str
    body: str
    sent: bool = Field(description="True only if the email tool really sent it")


if __name__ == "__main__":
    plan = ResearchPlan(
        research_question="Compare Django and FastAPI",
        objective="Help a team choose a framework",
        information_needed=["performance", "ecosystem"],
        tasks=[ResearchTask(id=1, topic="Performance", question="How fast is FastAPI vs Django?",
                            reason="Speed matters for APIs")],
    )
    print(plan.model_dump_json(indent=2))