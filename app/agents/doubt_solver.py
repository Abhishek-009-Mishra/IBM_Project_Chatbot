"""Agent 1 - NEET Doubt Solver: answers a question grounded in retrieved textbook passages."""

from typing import Dict

from app.agents.base import TEXTBOOK_KINDS, AgentError, BaseAgent, strip_markdown
from app.agents.prompts import DOUBT_SYSTEM


class DoubtSolverAgent(BaseAgent):
    name = 'doubt_solver'
    description = 'Explains concepts and solves doubts using NCERT passages as grounding.'

    def run(self, state: Dict) -> Dict:
        query, subject = state['query'], state.get('subject')
        try:
            retrieval = self.retrieve(query, subject, TEXTBOOK_KINDS)
        except AgentError as exc:
            return self.error_result(exc.message)
        sources = retrieval.as_sources()

        context = retrieval.as_context_text() if retrieval.found else \
            '(No sufficiently relevant passage was found in the loaded books for this question.)'
        messages = [{'role': 'system', 'content': DOUBT_SYSTEM}]
        messages += state.get('history') or []
        messages.append({'role': 'user', 'content': f'CONTEXT:\n{context}\n\nSTUDENT QUESTION:\n{query}'})

        try:
            resp = self.call_llm(messages)
        except AgentError as exc:
            note = ' The passages found are listed below.' if sources else ''
            return self.error_result(exc.message + note, sources=sources, provider=exc.provider)

        text = strip_markdown(resp.text)
        if not self.s.rag.is_ready:
            text = ('Note: no textbook index has been built yet, so this answer is NOT grounded in your '
                    'books. Upload NCERT PDFs in the Library tab and rebuild the index.\n\n' + text)
        self.s.progress.record_doubt(state['user_id'], subject if subject in self.s.config['SUBJECTS'] else None, query)
        return self.with_llm(resp, text, sources=sources)
