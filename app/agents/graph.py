"""LangGraph orchestration: a central router node dispatching to specialised agents."""

import re
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.base import Services
from app.agents.doubt_solver import DoubtSolverAgent
from app.agents.ncert_search import NCERTSearchAgent
from app.agents.progress import ProgressAgent
from app.agents.pyq import PYQAgent
from app.agents.quiz import QuizAgent
from app.agents.revision import RevisionAgent

# explicit modes selectable from the UI -> agent key
MODE_TO_INTENT = {'doubt': 'doubt_solver', 'ncert': 'ncert_search', 'pyq': 'pyq', 'quiz': 'quiz',
                  'revision': 'revision', 'progress': 'progress'}

_RULES = [
    ('pyq', r"\b(pyqs?|previous[- ]?year|past (year )?(papers?|questions)|neet (19|20)\d\d)\b"),
    ('quiz', r"\b(quiz|mcqs?|test me|practice (questions|test)|mock test)\b"),
    ('revision', r"\b(revise|revision|flash ?cards?|quick notes|cheat ?sheet|key points|summari[sz]e (the )?chapter)\b"),
    ('progress', r"\b(my (progress|performance|score|scores|stats|accuracy)|how am i doing|weak (topics|areas)|study streak)\b"),
    ('ncert_search', r"((which|what) (ncert )?chapter|where (is|in|can i find)|(find|search|locate|show me).{0,40}(ncert|textbook|book|chapter|passage)|ncert (reference|passage|page))"),
]


def classify_intent(query: str) -> str:
    """Deterministic keyword routing. Anything unmatched is a doubt."""
    for intent, pattern in _RULES:
        if re.search(pattern, query, re.I):
            return intent
    return 'doubt_solver'


class AgentState(TypedDict, total=False):
    user_id: str
    query: str
    subject: Optional[str]
    mode: str
    history: List[Dict[str, str]]
    intent: str
    result: Dict[str, Any]


def router_node(state: AgentState) -> Dict:
    mode = (state.get('mode') or 'auto').lower()
    intent = MODE_TO_INTENT.get(mode) or classify_intent(state['query'])
    return {'intent': intent}


def _make_node(agent):
    def node(state: AgentState) -> Dict:
        return {'result': agent.run(state)}
    node.__name__ = f'{agent.name}_node'
    return node


class AgentOrchestrator:
    def __init__(self, services: Services):
        self.services = services
        self.agents = {a.name: a for a in (
            DoubtSolverAgent(services), NCERTSearchAgent(services), PYQAgent(services),
            QuizAgent(services), RevisionAgent(services), ProgressAgent(services))}
        self.graph = self._build()

    def _build(self):
        g = StateGraph(AgentState)
        g.add_node('router', router_node)
        for name, agent in self.agents.items():
            g.add_node(name, _make_node(agent))
            g.add_edge(name, END)
        g.add_edge(START, 'router')
        g.add_conditional_edges('router', lambda s: s['intent'], {n: n for n in self.agents})
        return g.compile()

    def run(self, query: str, user_id: str, subject: Optional[str] = None, mode: str = 'auto',
            history: Optional[List[Dict[str, str]]] = None) -> Dict:
        final = self.graph.invoke({'query': query, 'user_id': user_id, 'subject': subject,
                                   'mode': mode, 'history': history or []})
        result = final['result']
        result['intent'] = final['intent']
        return result
