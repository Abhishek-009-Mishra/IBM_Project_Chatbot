"""Agent 5 - Revision: compact notes or flashcards from textbook passages (or from weak topics)."""

import json
import re
from typing import Dict, List, Optional

from app.agents.base import TEXTBOOK_KINDS, AgentError, BaseAgent, extract_topic, strip_markdown
from app.agents.prompts import REVISION_CARDS_SYSTEM, REVISION_NOTES_SYSTEM


def parse_cards(raw: str) -> List[Dict]:
    start, end = raw.find('{'), raw.rfind('}')
    if start == -1 or end <= start:
        raise ValueError('Model did not return JSON.')
    items = json.loads(raw[start:end + 1]).get('cards')
    cards = [{'front': c['front'].strip(), 'back': c['back'].strip()} for c in (items or [])
             if isinstance(c, dict) and isinstance(c.get('front'), str) and isinstance(c.get('back'), str)
             and c['front'].strip() and c['back'].strip()]
    if not cards:
        raise ValueError('No valid flashcards in model output.')
    return cards


class RevisionAgent(BaseAgent):
    name = 'revision'
    description = 'Builds revision notes / flashcards for a topic, or for the student\'s weak topics.'

    def generate(self, user_id: str, subject: Optional[str], topic: str, fmt: str = 'notes') -> Dict:
        fmt = fmt if fmt in ('notes', 'flashcards') else 'notes'
        topic = (topic or '').strip()
        from_weak = False
        if not topic or topic.lower() in ('weak', 'weak topics', 'my weak topics'):
            weak = self.s.progress.weak_topics(user_id)
            if not weak:
                raise AgentError('No weak topics detected yet. Take a few quizzes first (3+ answered '
                                 'questions per topic), or enter a topic to revise.', 404)
            topic, subject, from_weak = weak[0]['topic'], weak[0]['subject'] or subject, True
        retrieval = self.retrieve(topic, subject, TEXTBOOK_KINDS, top_k=8)
        if not retrieval.found:
            raise AgentError(f"No relevant textbook passages found for '{topic}'. Upload the book in the "
                             'Library tab and rebuild the index, or try another topic / subject.', 404)
        system = REVISION_CARDS_SYSTEM if fmt == 'flashcards' else REVISION_NOTES_SYSTEM
        msgs = [{'role': 'system', 'content': system},
                {'role': 'user', 'content': f'CONTEXT:\n{retrieval.as_context_text()}\n\nTopic: {topic}'}]
        resp = self.call_llm(msgs, temperature=0.3, max_tokens=2500)
        out = {'topic': topic, 'subject': subject, 'format': fmt, 'from_weak_topics': from_weak,
               'provider': resp.provider, 'model': resp.model, 'sources': retrieval.as_sources()}
        if fmt == 'flashcards':
            try:
                out['flashcards'] = parse_cards(resp.text)
            except (ValueError, json.JSONDecodeError) as exc:
                raise AgentError(f'The model ({resp.provider}:{resp.model}) returned unusable flashcards: '
                                 f'{exc}. Please try again.', 502, resp.provider)
            out['text'] = f"{len(out['flashcards'])} flashcards for '{topic}'."
        else:
            out['text'] = strip_markdown(resp.text)
        self.s.progress.record_revision(user_id, subject, topic)
        return out

    def run(self, state: Dict) -> Dict:
        query = state['query']
        fmt = 'flashcards' if re.search(r'flash ?cards?', query, re.I) else 'notes'
        topic = 'weak' if re.search(r'\bweak\b', query, re.I) else extract_topic(query)
        subject = state.get('subject')
        try:
            out = self.generate(state['user_id'], subject if subject in self.s.config['SUBJECTS'] else None, topic, fmt)
        except AgentError as exc:
            return self.error_result(exc.message, provider=exc.provider)
        return self.result(out['text'], provider=out['provider'], model=out['model'], sources=out['sources'],
                           data={'type': 'revision', **{k: out[k] for k in ('topic', 'format', 'from_weak_topics')},
                                 **({'flashcards': out['flashcards']} if fmt == 'flashcards' else {})})
