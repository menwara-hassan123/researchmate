# 🔎 ResearchMate – Multi-Agent Deep Research Assistant

ResearchMate takes a research question, plans the research, searches the web with several agents
**in parallel**, analyses the findings, writes a structured report with sources, and prepares an email.
Built with the **OpenAI Agents SDK** and **Gradio**.

## Architecture
```
Question → validate → Research Planner ──(SQLiteSession + input guardrail)
                          │ ResearchPlan (2-5 tasks)
                          ▼
         ┌── Web Researcher → Finding Formatter ──┐
         ├── Web Researcher → Finding Formatter ──┤   asyncio.gather (parallel)
         └── Web Researcher → Finding Formatter ──┘
                          │ list[ResearchFinding]
                          ▼
                 Research Analyst ── uses Fact Checker agent as a tool (verify_claim)
                          │ Analysis
                          ▼
                   Report Writer → source check guardrail
                          │ ResearchReport
                          ▼
                    Email Agent (send_email @function_tool, preview if not configured)
```

## Agents
| Agent | Responsibility | Output |
|---|---|---|
| Research Planner | Breaks the question into 2-5 research tasks; uses session history for follow-ups | `ResearchPlan` |
| Web Researcher | Searches the web with OpenAI's hosted `WebSearchTool`, writes notes with real URLs | text notes |
| Finding Formatter | Turns the notes into a structured finding (no new facts) | `ResearchFinding` |
| Fact Checker | Verifies one claim with a web search (used **as a tool** by the Analyst) | text |
| Research Analyst | Key insights, similarities, differences, trends, gaps, unverified claims | `Analysis` |
| Report Writer | Introduction, findings, conclusion, limitations, references | `ResearchReport` |
| Email Agent | Prepares the email and calls `send_email` | `EmailDraft` |

## Project structure
| File | Purpose |
|---|---|
| `config.py` | Settings from environment variables |
| `models.py` | Pydantic models for plans, tasks, findings, analysis, report, email |
| `research_agents.py` | Agent definitions |
| `tools.py` | `send_email` function tool |
| `guardrails.py` | Question validation, SDK input guardrail, report source check |
| `tracing_logger.py` | SDK tracing processor + per-run application logs |
| `orchestrator.py` | Code-based workflow: sequential + parallel steps, error handling, sessions |
| `app.py` | Gradio interface |
| `examples/` | Example report, trace (JSON) and log from successful runs |
| `screenshots/` | Screenshots of the app |

## Orchestration
- **Sequential:** Planner → Research → Analyst → Writer → Email, each step uses the previous output.
- **Parallel:** all research tasks run at the same time with `asyncio.gather`.
- **Structured exchange:** agents pass Pydantic objects (as JSON) to each other.
- **Agent as tool:** the Analyst calls the Fact Checker agent through `as_tool()`.
- **Sessions:** the Planner uses `SQLiteSession`, so follow-up questions (e.g. "Now focus only on pricing")
  understand the earlier research. "New session" starts a fresh session ID.

## Tracing and logging
- Every run is wrapped in `trace()` with its own **run ID**, visible in the OpenAI Traces dashboard.
- A custom `TracingProcessor` copies every SDK span (agents, tools, guardrails, model calls) into the run log.
- `RunLogger` records for each agent: name, input, output, tool calls and results, start/end time,
  duration, status, errors and token usage.
- Each run writes `logs/<run_id>.log`, `logs/<run_id>.json` and `logs/<run_id>_report.md`.
- API keys and secrets are never logged.

## Guardrails and error handling
- Empty, too short (< 10) or too long (> 500 characters) questions are rejected without calling a model.
- An SDK **input guardrail** stops anything that is not a research question (e.g. "hello how are you").
- A failed or timed-out research task becomes a `failed` finding; the run continues and is marked **partial**.
  If every task fails, the run stops with "No search results were available".
- Invalid model output (broken JSON) is retried once.
- Unverified claims are listed separately and written as uncertain in the report.
- References that did not come from the web search are removed from the report.
- An email failure does not stop the report.

## Setup
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # add your OPENAI_API_KEY
python app.py
```
Open http://127.0.0.1:7860 (a public `gradio.live` link is also printed).

## Tests performed
| Test | Result |
|---|---|
| "Compare cloud platforms for deploying AI applications." | ✅ success, 5 parallel tasks, 14 traced steps |
| "Research the latest trends in Generative AI." + simulated failure | ⚠️ partial: task 1 failed, report still produced |
| "Now focus only on pricing" (same session) | Planner used the session history |
| Empty question | ⛔ rejected by validation |
| "hello how are you" | ⛔ rejected by the input guardrail |
| New session | history cleared, new session ID |

## Deployment
Hugging Face currently marks the Gradio SDK as "Paid" for new free accounts, so the app is shared
publicly with `demo.launch(share=True)` (a temporary `gradio.live` URL). The code is ready for
Hugging Face Spaces: the API key would go in Space Secrets.