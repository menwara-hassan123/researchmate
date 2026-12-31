"""
Step 7: Gradio interface for ResearchMate.
Run:  python app.py
"""
import uuid

import gradio as gr

from orchestrator import run_research

STATUS_ICON = {"success": "✅", "partial": "⚠️", "rejected": "⛔", "failed": "❌"}


def new_session_id():
    return "session-" + uuid.uuid4().hex[:8]


# ---------- Formatting helpers (turn the result into Markdown for the UI) ----------
def fmt_status(r):
    icon = STATUS_ICON.get(r.status, "")
    lines = [f"### {icon} {r.status.upper()}: {r.message}"]
    if r.log:
        t = r.log["tokens"]
        lines += [
            f"**Run ID:** `{r.log['run_id']}`  ",
            f"**Duration:** {r.log['total_duration_s']} s  ",
            f"**Tokens:** {t['total_tokens']} total ({t['input_tokens']} input, "
            f"{t['output_tokens']} output, {t['requests']} model requests)  ",
            f"**OpenAI trace:** [open in dashboard]({r.log['openai_trace_url']})",
        ]
    return "\n".join(lines)


def fmt_sources(r):
    if not r.findings:
        return "_No sources._"
    out = []
    for f in r.findings:
        badge = "✅" if f.status == "success" else "❌"
        out.append(f"#### {badge} Task {f.task_id}: {f.topic} (confidence: {f.confidence})")
        if f.status == "failed":
            out.append(f"> Research failed: {f.error}")
        out += [f"- [{s.title}]({s.url})" for s in f.sources] or ["- _no sources_"]
    if r.removed_references:
        out.append("\n**Removed from the report (not found in the web search results):**")
        out += [f"- {u}" for u in r.removed_references]
    return "\n".join(out)


def fmt_plan_and_findings(r):
    if not r.plan:
        return "_No plan._"
    p = r.plan
    out = [f"### Plan", f"**Objective:** {p.objective}", "**Information needed:** " + ", ".join(p.information_needed)]
    out += [f"{t.id}. **{t.topic}**: {t.question}  \n   _Why:_ {t.reason}" for t in p.tasks]
    out.append("\n### Findings")
    for f in r.findings:
        out.append(f"**Task {f.task_id}: {f.topic}** ({f.status}, confidence {f.confidence})  \n{f.summary}")
        out += [f"- {k}" for k in f.key_points]
    return "\n\n".join(out)


def fmt_analysis(r):
    if not r.analysis:
        return "_No analysis._"
    a = r.analysis
    out = []
    for title, items in [("Key insights", a.key_insights), ("Similarities", a.similarities),
                         ("Differences", a.differences), ("Trends", a.trends),
                         ("Gaps or conflicts", a.gaps_or_conflicts),
                         ("⚠️ Unverified claims (not presented as facts)", a.unverified_claims)]:
        out.append(f"### {title}")
        out += [f"- {i}" for i in items] or ["- _none_"]
    return "\n".join(out)


def fmt_email(r):
    if not r.email:
        return "_No email._"
    e = r.email
    state = "✅ Sent" if e.sent else "👁️ Preview only (email sending is not configured)"
    return f"**Status:** {state}  \n**To:** {e.to}  \n**Subject:** {e.subject}\n\n---\n\n{e.body}"


def fmt_history(history):
    if not history:
        return "_No research runs in this session yet._"
    return "\n".join(f"{i}. {STATUS_ICON.get(s, '')} {q}" for i, (q, s) in enumerate(history, 1))


# ---------- Event handlers ----------
async def start_research(question, simulate_failure, session_id, history):
    r = await run_research(question, session_id, simulate_tool_failure=simulate_failure)
    history = history + [(question.strip()[:120] or "(empty)", r.status)]
    return (
        fmt_status(r), r.report_markdown or "_No report._", fmt_sources(r),
        fmt_plan_and_findings(r), fmt_analysis(r), fmt_email(r),
        r.trace_markdown or "_No trace._", r.log or {},
        history, fmt_history(history),
    )


def start_new_session():
    sid = new_session_id()
    empty = "_Start a research run to see results._"
    return (sid, f"**Session:** `{sid}`", [], fmt_history([]), "",
            empty, empty, empty, empty, empty, empty, empty, {})


# ---------- Layout ----------
with gr.Blocks(title="ResearchMate") as demo:
    session_id = gr.State(new_session_id)
    history = gr.State([])

    gr.Markdown("# 🔎 ResearchMate\nMulti-agent deep research assistant: "
                "Planner → Web Researchers (parallel) → Analyst → Writer → Email")

    with gr.Row():
        with gr.Column(scale=3):
            question = gr.Textbox(label="Research question", lines=3,
                                  placeholder="e.g. Compare cloud platforms for deploying AI applications.")
            with gr.Row():
                run_btn = gr.Button("🚀 Start research", variant="primary")
                new_btn = gr.Button("🆕 New session")
            simulate = gr.Checkbox(label="Simulate a web search failure (test error handling)", value=False)
            gr.Examples(
                ["Compare Python, Django, and FastAPI for enterprise applications.",
                 "Research the latest trends in Generative AI.",
                 "Compare cloud platforms for deploying AI applications.",
                 "Investigate how AI agents are changing software development."],
                inputs=question,
            )
        with gr.Column(scale=2):
            session_md = gr.Markdown()
            gr.Markdown("### Session history")
            history_md = gr.Markdown("_No research runs in this session yet._")

    status_md = gr.Markdown()

    with gr.Tabs():
        with gr.Tab("📄 Report"):
            report_md = gr.Markdown()
        with gr.Tab("🔗 Sources"):
            sources_md = gr.Markdown()
        with gr.Tab("🗺️ Plan & findings"):
            plan_md = gr.Markdown()
        with gr.Tab("🧠 Analysis"):
            analysis_md = gr.Markdown()
        with gr.Tab("✉️ Email preview"):
            email_md = gr.Markdown()
        with gr.Tab("🧾 Execution trace & logs"):
            trace_md = gr.Markdown()
            log_json = gr.JSON(label="Full run log (agents, inputs, outputs, tool calls, timings, tokens, SDK spans)")

    outputs = [status_md, report_md, sources_md, plan_md, analysis_md, email_md,
               trace_md, log_json, history, history_md]
    run_btn.click(start_research, inputs=[question, simulate, session_id, history], outputs=outputs)
    new_btn.click(start_new_session,
                  outputs=[session_id, session_md, history, history_md, question,
                           status_md, report_md, sources_md, plan_md, analysis_md, email_md, trace_md, log_json])
    demo.load(lambda sid: f"**Session:** `{sid}`", inputs=session_id, outputs=session_md)

if __name__ == "__main__":
    demo.launch(share=True)