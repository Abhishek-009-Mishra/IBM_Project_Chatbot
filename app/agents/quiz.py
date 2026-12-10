"""Agent 4 - Quiz Generator: MCQs generated from retrieved textbook passages.

Questions are labelled AI-generated practice. They are never presented as PYQs.
"""

import json
import re
from typing import Dict, List, Optional

from app.agents.base import TEXTBOOK_KINDS, AgentError, BaseAgent, extract_topic
from app.agents.prompts import QUIZ_SYSTEM

LABEL = ('AI-generated practice questions based on your textbook passages. '
         'They are not NEET previous-year questions.')
DIFFICULTIES = ('easy', 'medium', 'hard', 'neet')


def parse_questions(raw: str) -> List[Dict]:
    """Extract and validate questions from model output. Invalid items are dropped."""
    start, end = raw.find('{'), raw.rfind('}')
    if start == -1 or end <= start:
        raise ValueError('Model did not return JSON.')
    data = json.loads(raw[start:end + 1])
    items = data.get('questions') if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError('JSON has no "questions" list.')
    valid = []
    for it in items:
        if not isinstance(it, dict):
            continue
        q, opts = it.get('question'), it.get('options')
        if not isinstance(q, str) or not q.strip() or not isinstance(opts, list) or len(opts) != 4:
            continue
        if not all(isinstance(o, str) and o.strip() for o in opts):
            continue
        ans = it.get('answer_index', it.get('answer'))
        if isinstance(ans, str) and ans.strip().upper() in 'ABCD' and len(ans.strip()) == 1:
            ans = 'ABCD'.index(ans.strip().upper())
        if isinstance(ans, str) and ans.strip().isdigit():
            ans = int(ans.strip())
        if not isinstance(ans, int) or isinstance(ans, bool) or not 0 <= ans <= 3:
            continue
        valid.append({'question': q.strip(), 'options': [o.strip() for o in opts],
                      'answer_index': ans, 'explanation': str(it.get('explanation', '')).strip()})
    if not valid:
        raise ValueError('No valid questions in model output.')
    return valid


class QuizAgent(BaseAgent):
    name = 'quiz'
    description = 'Generates and grades NEET-style MCQ quizzes from textbook passages.'

    def generate(self, user_id: str, subject: Optional[str], topic: str, n: int = 5,
                 difficulty: str = 'neet') -> Dict:
        topic = (topic or '').strip()
        if not topic:
            raise AgentError('Please provide a topic for the quiz.')
        n = max(1, min(int(n), 15))
        difficulty = difficulty if difficulty in DIFFICULTIES else 'neet'
        retrieval = self.retrieve(topic, subject, TEXTBOOK_KINDS, top_k=8)
        if not retrieval.found:
            raise AgentError(f"No relevant textbook passages found for '{topic}'. Upload the book in the "
                             'Library tab and rebuild the index, or try another topic / subject.', 404)
        msgs = [{'role': 'system', 'content': QUIZ_SYSTEM},
                {'role': 'user', 'content': f'CONTEXT:\n{retrieval.as_context_text()}\n\n'
                                            f'Write {n} multiple-choice questions on "{topic}" at {difficulty} '
                                            'difficulty. Return JSON only.'}]
        resp = self.call_llm(msgs, temperature=0.4, max_tokens=max(1500, 450 * n))
        try:
            questions = parse_questions(resp.text)[:n]
        except (ValueError, json.JSONDecodeError) as exc:
            raise AgentError(f'The model ({resp.provider}:{resp.model}) returned an unusable quiz: {exc}. '
                             'Please try again.', 502, resp.provider)
        payload = {'questions': questions, 'difficulty': difficulty, 'provider': resp.provider,
                   'model': resp.model, 'sources': retrieval.as_sources()}
        quiz_id = self.s.progress.db.save_quiz(user_id, subject, topic, payload)
        return {'quiz_id': quiz_id, 'subject': subject, 'topic': topic, 'difficulty': difficulty,
                'label': LABEL, 'provider': resp.provider, 'model': resp.model,
                'sources': payload['sources'],
                'questions': [{'id': i, 'question': q['question'], 'options': q['options']}
                              for i, q in enumerate(questions)]}

    def submit(self, user_id: str, quiz_id: str, answers: Dict) -> Dict:
        db = self.s.progress.db
        quiz = db.get_quiz(user_id, quiz_id)
        if not quiz:
            raise AgentError('Quiz not found.', 404)
        if db.attempt_exists(user_id, quiz_id):
            raise AgentError('This quiz was already submitted. Generate a new one to practise again.', 409)
        questions = quiz['payload']['questions']
        results, correct = [], 0
        for i, q in enumerate(questions):
            sel = answers.get(str(i), answers.get(i))
            sel = sel if isinstance(sel, int) and not isinstance(sel, bool) and 0 <= sel <= 3 else None
            ok = sel == q['answer_index']
            correct += ok
            results.append({'id': i, 'question': q['question'], 'options': q['options'], 'selected': sel,
                            'correct_index': q['answer_index'], 'is_correct': ok,
                            'explanation': q['explanation']})
        total = len(questions)
        self.s.progress.record_quiz(user_id, quiz_id, quiz['subject'], quiz['topic'], correct, total)
        return {'quiz_id': quiz_id, 'score': correct, 'total': total,
                'percentage': round(100 * correct / total, 1) if total else 0, 'results': results,
                'topic': quiz['topic'], 'subject': quiz['subject'], 'label': LABEL}

    def run(self, state: Dict) -> Dict:
        query = state['query']
        m = re.search(r'\b(\d{1,2})\s*(?:questions?|mcqs?|qs?)\b', query, re.I)
        n = int(m.group(1)) if m else 5
        topic = extract_topic(re.sub(r'\b\d{1,2}\s*(questions?|mcqs?|qs?)\b', ' ', query, flags=re.I))
        subject = state.get('subject')
        if re.search(r'\bweak\b', query, re.I):
            weak = self.s.progress.weak_topics(state['user_id'])
            if not weak:
                return self.error_result('No weak topics detected yet. Take a few quizzes first, or name a topic.')
            topic, subject = weak[0]['topic'], weak[0]['subject'] or subject
        try:
            quiz = self.generate(state['user_id'], subject if subject in self.s.config['SUBJECTS'] else None, topic, n)
        except AgentError as exc:
            return self.error_result(exc.message, provider=exc.provider)
        return self.result(
            f"Created a {len(quiz['questions'])}-question quiz on '{quiz['topic']}'. {LABEL}",
            provider=quiz['provider'], model=quiz['model'], sources=quiz['sources'],
            data={'type': 'quiz', 'quiz': quiz})
