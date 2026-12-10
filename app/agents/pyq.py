"""Agent 3 - Previous Year Questions.

Returns ONLY text that exists in uploaded PYQ documents, with its source. It never
generates a question and presents it as a previous-year question.
"""

import re
from typing import Dict

from app.agents.base import AgentError, BaseAgent
from app.agents.prompts import PYQ_EXPLAIN_SYSTEM


class PYQAgent(BaseAgent):
    name = 'pyq'
    description = 'Searches uploaded previous-year question papers; never invents questions.'

    def run(self, state: Dict) -> Dict:
        if not self.s.rag.library.has_kind('pyq'):
            return self.error_result(
                'No previous-year question papers are uploaded, so I cannot show real PYQs. '
                'Upload PYQ PDFs in the Library tab (type: Previous Year Questions) and rebuild the index. '
                'I will not make up PYQs.')
        if not self.s.rag.is_ready:
            return self.error_result('The index has not been built yet. Open the Library tab and click Rebuild index.')
        try:
            retrieval = self.retrieve(state['query'], state.get('subject'), ['pyq'], top_k=5)
        except AgentError as exc:
            return self.error_result(exc.message)
        if not retrieval.found:
            return self.result('No matching question found in the uploaded PYQ papers for this query.')
        sources = retrieval.as_sources(excerpt_chars=700)
        text = (f'Found {len(sources)} matching passage(s) from your uploaded PYQ papers. '
                'They are shown exactly as extracted from the PDF; check the original paper for options and answer key.')

        if re.search(r'\b(explain|solve|solution|answer)\b', state['query'], re.I) and self.s.llm.is_configured():
            top = retrieval.chunks[0]
            msgs = [{'role': 'system', 'content': PYQ_EXPLAIN_SYSTEM},
                    {'role': 'user', 'content': f"PASSAGE ({top['title']}, page {top['page']}):\n{top['text']}"}]
            try:
                resp = self.call_llm(msgs)
                return self.with_llm(resp, text + '\n\n' + resp.text, sources=sources)
            except AgentError as exc:
                text += f'\n\n(Explanation unavailable: {exc.message})'
        return self.result(text, sources=sources)
