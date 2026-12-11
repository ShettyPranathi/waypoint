"""LangGraph workflow: understand -> plan -> [select -> execute -> observe -> evaluate -> (recover)]* -> verify -> finalize."""
from langgraph.graph import StateGraph, START, END
from .state import AgentState
from .nodes import AgentNodes


def build_graph(n: AgentNodes):
    g = StateGraph(AgentState)
    for name in ("understand", "plan", "select_action", "execute", "observe", "evaluate",
                 "advance", "recover", "verify", "finalize"):
        g.add_node(name, getattr(n, name))
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", n.route_after_understand, {"plan": "plan", "finalize": "finalize"})
    g.add_edge("plan", "select_action")
    g.add_conditional_edges("select_action", n.route_after_select,
                            {"execute": "execute", "advance": "advance", "recover": "recover", "verify": "verify", "finalize": "finalize"})
    g.add_edge("execute", "observe")
    g.add_edge("observe", "evaluate")
    g.add_conditional_edges("evaluate", n.route_after_evaluate,
                            {"recover": "recover", "advance": "advance", "select_action": "select_action"})
    g.add_conditional_edges("advance", n.route_after_advance, {"verify": "verify", "select_action": "select_action"})
    g.add_conditional_edges("recover", n.route_after_recover,
                            {"select_action": "select_action", "plan": "plan", "verify": "verify"})
    g.add_conditional_edges("verify", n.route_after_verify, {"plan": "plan", "finalize": "finalize"})
    g.add_edge("finalize", END)
    return g.compile()
