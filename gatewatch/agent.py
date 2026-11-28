"""Small, inspectable LangGraph analyst. All answers are grounded in SQLite tools."""
import re
from typing import TypedDict

from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph


class Request(TypedDict, total=False):
    question: str
    stream: str
    route: str
    answer: str


def make_agent(index):
    def summary(stream: str) -> str:
        """Summarize the selected patrol."""
        rows = index.db.execute(
            "SELECT count(*),min(seq),max(seq),count(DISTINCT zone) FROM frames WHERE stream=?", (stream,)
        ).fetchone()
        n, first, last, zones = rows
        if not n:
            return "No frames indexed for this patrol."
        alerts = index.alerts(stream)
        events = ", ".join(f"{a['rule']} at #{a['seq']}" for a in alerts[:5])
        extra = f" including {events}" if events else ""
        return f"Patrol {stream} covered {zones} zone(s) in {n} frames (#{first}-#{last}) and raised {len(alerts)} alert(s){extra}."

    def inventory(stream: str) -> str:
        """List observed object classes with evidence."""
        rows = index.db.execute(
            "SELECT label,count(*) AS n,min(seq) AS first FROM objects WHERE stream=? GROUP BY label ORDER BY label",
            (stream,)).fetchall()
        return "\n".join(f"{r['label']}: {r['n']} frame(s), first at #{r['first']}." for r in rows) or "No indexed object observations."

    def recommend(stream: str) -> str:
        """Return rule-specific recommendations with their evidence references."""
        return "\n".join(f"#{a['start_seq']} to #{a['seq']} | {a['detail']} {a['action']}"
                         for a in index.alerts(stream)) or "No alert-driven action for this patrol."

    def visits(stream: str) -> str:
        """Count observed vehicle arrivals grouped by local day and description."""
        rows = index.db.execute(
            "SELECT day,zone,signature,count(*) AS n,group_concat(seq) AS ids FROM "
            "(SELECT * FROM visits WHERE stream=? ORDER BY seq) GROUP BY day,zone,signature",
            (stream,)).fetchall()
        return "\n".join(f"{r['day']} | {r['zone']} | {r['signature']}: {r['n']} appearance(s), frames {r['ids']}."
                         for r in rows) or "No verified clear-to-vehicle transitions."

    actions = {fn.__name__: StructuredTool.from_function(fn) for fn in (summary, inventory, recommend, visits)}
    intents = {
        "summary": ("summary", "summarize", "what happened"),
        "inventory": ("what objects", "list objects", "object inventory"),
        "recommend": ("recommendations", "what should i do", "show alerts", "why did it alert"),
        "visits": ("vehicle visits", "how many truck visits", "did the truck return"),
    }

    def route(state):
        question = re.sub(r"[?.!]+$", "", state["question"].strip().lower())
        match = next((key for key, phrases in intents.items() if question in phrases), "help")
        return {"route": match}

    def execute(state):
        action = actions.get(state["route"])
        if action is None:
            return {"answer": "Try: What happened? | What objects? | Did the truck return? | What should I do?"}
        return {"answer": action.invoke({"stream": state["stream"]})}

    graph = StateGraph(Request)
    graph.add_node("interpret", route)
    graph.add_node("read_index", execute)
    graph.add_edge(START, "interpret")
    graph.add_edge("interpret", "read_index")
    graph.add_edge("read_index", END)
    return graph.compile()
