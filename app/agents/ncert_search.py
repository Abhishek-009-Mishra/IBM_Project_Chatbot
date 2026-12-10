"""Agent 2 - NCERT Search: returns the matching textbook passages with book and page. No LLM."""

from typing import Dict

from app.agents.base import AgentError, BaseAgent


class NCERTSearchAgent(BaseAgent):
    name = 'ncert_search'
    description = 'Finds where a topic is covered in the uploaded NCERT books (book, page, excerpt).'

    def run(self, state: Dict) -> Dict:
        if not self.s.rag.library.has_kind('ncert'):
            return self.error_result('No NCERT PDFs are in the library yet. Upload them in the Library tab '
                                     '(type: NCERT) and rebuild the index.')
        if not self.s.rag.is_ready:
            return self.error_result('The NCERT index has not been built yet. Open the Library tab and click Rebuild index.')
        try:
            retrieval = self.retrieve(state['query'], state.get('subject'), ['ncert'], top_k=8)
        except AgentError as exc:
            return self.error_result(exc.message)
        sources = retrieval.as_sources(excerpt_chars=500)
        if not sources:
            return self.result('No matching NCERT passage found for this query. Try different keywords '
                               'or switch the subject filter to All.')
        return self.result(f'Found {len(sources)} relevant NCERT passage(s). Tap a citation to read the excerpt.',
                           sources=sources)
