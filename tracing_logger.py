"""
Step 5: Tracing and application-level logging.

Two layers:
1. OpenAI Agents SDK tracing: every research run is wrapped in trace(...) with its own trace_id,
   so the full run appears in the OpenAI Traces dashboard. A custom TracingProcessor also copies
   every SDK span (agent, tool, guardrail, model response) into our own run log.
2. RunLogger: our own log for each run. For every agent call it records: agent name, input, output,
   tool calls and results, start/end time, duration, status, errors, and token usage.
   It writes logs/<run_id>.log (text) and logs/<run_id>.json (full trace).
"""
import json
import logging
import os
import time
from datetime import datetime

from agents import Runner, TracingProcessor, add_trace_processor, gen_trace_id

from config import LOG_DIR

os.makedirs(LOG_DIR, exist_ok=True)
ACTIVE_RUNS = {}          # trace_id -> RunLogger (so the processor knows where to write)


def _short(value, limit=600):
    """Turn any value into text and cut it, so logs stay readable."""
    if hasattr(value, "model_dump"):
        value = value.model_dump()
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + " ...[cut]"


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class RunLogger:
    """Collects everything that happens in ONE research run."""

    def __init__(self, question, session_id):
        self.trace_id = gen_trace_id()                 # also used as the research run ID
        self.run_id = self.trace_id
        self.session_id = session_id
        self.question = question
        self.started_at = _now()
        self._t0 = time.perf_counter()
        self.steps = []          # one entry per agent call
        self.sdk_spans = []      # copied from SDK tracing
        self.status = "running"
        self.total_duration = 0.0
        self.tokens = {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

        # A text log file for this run
        self.logger = logging.getLogger(self.run_id)
        self.logger.setLevel(logging.INFO)
        handler = logging.FileHandler(os.path.join(LOG_DIR, f"{self.run_id}.log"), encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
        self.logger.addHandler(handler)
        self.logger.addHandler(logging.StreamHandler())      # also print to the terminal
        ACTIVE_RUNS[self.trace_id] = self
        self.log(f"RUN START | run_id={self.run_id} | session={session_id} | question={question!r}")

    def log(self, message, level=logging.INFO):
        self.logger.log(level, message)

    async def run_agent(self, agent, agent_input, step_name=None, session=None):
        """Run one agent with Runner.run and record everything about it.
        Raises the error again after logging it, so the orchestrator can decide what to do."""
        step = {
            "step": step_name or agent.name,
            "agent": agent.name,
            "input": _short(agent_input),
            "started_at": _now(),
        }
        self.log(f"AGENT START | {step['step']} | input={step['input'][:200]}")
        t0 = time.perf_counter()
        try:
            result = await Runner.run(agent, agent_input, session=session)
            step["status"] = "success"
            step["output"] = _short(result.final_output, 1500)
            step["tool_calls"] = self._tool_calls(result)
            step["tokens"] = self._usage(result)
            return result
        except Exception as e:
            step["status"] = "failed"
            step["error"] = f"{type(e).__name__}: {e}"
            self.log(f"AGENT FAILED | {step['step']} | {step['error']}", logging.ERROR)
            raise
        finally:
            step["ended_at"] = _now()
            step["duration_s"] = round(time.perf_counter() - t0, 2)
            self.steps.append(step)
            for tc in step.get("tool_calls", []):
                self.log(f"  TOOL | {tc['tool']} | args={tc['arguments'][:150]} | result={tc['result'][:150]}")
            self.log(f"AGENT END | {step['step']} | status={step['status']} | "
                     f"{step['duration_s']}s | tokens={step.get('tokens', {}).get('total_tokens', 0)}")

    def _tool_calls(self, result):
        """Read tool calls (and their results) from the run's items."""
        calls, outputs = [], {}
        for item in result.new_items:
            raw = getattr(item, "raw_item", None)
            if item.type == "tool_call_output_item":
                call_id = raw.get("call_id") if isinstance(raw, dict) else getattr(raw, "call_id", None)
                outputs[call_id] = _short(item.output, 300)
            elif item.type == "tool_call_item":
                name = getattr(raw, "name", None) or getattr(raw, "type", "tool")
                args = getattr(raw, "arguments", None)
                if args is None and getattr(raw, "action", None) is not None:     # hosted web search
                    args = _short(raw.action, 300)
                call_id = getattr(raw, "call_id", None) or getattr(raw, "id", None)
                calls.append({"tool": name, "arguments": str(args or ""), "call_id": call_id})
        for c in calls:
            c["result"] = outputs.get(c.pop("call_id"), "(result used inside the model)")
        return calls

    def _usage(self, result):
        u = result.context_wrapper.usage
        usage = {"requests": u.requests, "input_tokens": u.input_tokens,
                 "output_tokens": u.output_tokens, "total_tokens": u.total_tokens}
        for k in self.tokens:
            self.tokens[k] += usage[k]
        return usage

    def add_sdk_span(self, span):
        data = span.span_data
        entry = {"type": data.type, "name": getattr(data, "name", None) or data.type}
        try:
            start = datetime.fromisoformat(span.started_at)
            end = datetime.fromisoformat(span.ended_at)
            entry["duration_s"] = round((end - start).total_seconds(), 2)
        except Exception:
            entry["duration_s"] = None
        if data.type == "function":
            entry["input"] = _short(data.input, 200)
            entry["output"] = _short(data.output, 200)
        if data.type == "guardrail":
            entry["triggered"] = data.triggered
        if span.error:
            entry["error"] = _short(span.error, 300)
        self.sdk_spans.append(entry)

    def finish(self, status):
        self.status = status
        self.total_duration = round(time.perf_counter() - self._t0, 2)
        self.log(f"RUN END | status={status} | duration={self.total_duration}s | tokens={self.tokens}")
        with open(os.path.join(LOG_DIR, f"{self.run_id}.json"), "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
        ACTIVE_RUNS.pop(self.trace_id, None)
        for h in list(self.logger.handlers):
            h.close()
            self.logger.removeHandler(h)

    def to_dict(self):
        return {
            "run_id": self.run_id, "session_id": self.session_id, "question": self.question,
            "status": self.status, "started_at": self.started_at,
            "total_duration_s": self.total_duration, "tokens": self.tokens,
            "openai_trace_url": f"https://platform.openai.com/traces/trace?trace_id={self.trace_id}",
            "steps": self.steps, "sdk_spans": self.sdk_spans,
        }

    def trace_markdown(self):
        """A readable table of the run, for the UI."""
        lines = ["| # | Step | Agent | Status | Duration | Tokens | Tool calls |",
                 "|---|---|---|---|---|---|---|"]
        for i, s in enumerate(self.steps, 1):
            icon = "✅" if s["status"] == "success" else "❌"
            tools = ", ".join(t["tool"] for t in s.get("tool_calls", [])) or "-"
            lines.append(f"| {i} | {s['step']} | {s['agent']} | {icon} {s['status']} | "
                         f"{s['duration_s']}s | {s.get('tokens', {}).get('total_tokens', 0)} | {tools} |")
        return "\n".join(lines)


class AppTraceProcessor(TracingProcessor):
    """Receives every span from the SDK's tracing and copies it into the matching RunLogger."""

    def on_trace_start(self, trace): pass
    def on_trace_end(self, trace): pass
    def on_span_start(self, span): pass

    def on_span_end(self, span):
        run = ACTIVE_RUNS.get(span.trace_id)
        if run:
            run.add_sdk_span(span)

    def shutdown(self): pass
    def force_flush(self): pass


# Keep the default OpenAI dashboard exporter AND add ours
add_trace_processor(AppTraceProcessor())