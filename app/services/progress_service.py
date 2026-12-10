"""Progress computations over quiz attempts and study activity."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List

from app.services.db import Database

WEAK_ACCURACY = 0.6      # below this a topic counts as weak
MIN_QUESTIONS = 3        # ...once at least this many questions were answered on it


def _day(ts: str):
    return datetime.fromisoformat(ts).astimezone(timezone.utc).date()


class ProgressStore:
    def __init__(self, db: Database):
        self.db = db

    def record_doubt(self, user_id: str, subject, query: str) -> None:
        self.db.record_activity(user_id, 'doubt', subject, query)

    def record_revision(self, user_id: str, subject, topic: str) -> None:
        self.db.record_activity(user_id, 'revision', subject, topic)

    def record_quiz(self, user_id: str, quiz_id: str, subject, topic: str, correct: int, total: int) -> None:
        self.db.record_attempt(user_id, quiz_id, subject, topic, correct, total)
        self.db.record_activity(user_id, 'quiz', subject, topic)

    def weak_topics(self, user_id: str) -> List[Dict]:
        topics: Dict = defaultdict(lambda: [0, 0])
        meta = {}
        for a in self.db.attempts(user_id):
            key = (a['subject'], (a['topic'] or '').strip().lower())
            topics[key][0] += a['correct']
            topics[key][1] += a['total']
            meta[key] = a['topic']
        out = []
        for key, (correct, total) in topics.items():
            if total >= MIN_QUESTIONS and correct / total < WEAK_ACCURACY:
                out.append({'subject': key[0], 'topic': meta[key], 'correct': correct,
                            'total': total, 'accuracy': round(100 * correct / total, 1)})
        return sorted(out, key=lambda t: t['accuracy'])

    def summary(self, user_id: str) -> Dict:
        attempts = self.db.attempts(user_id)
        activity = self.db.activity_rows(user_id)

        by_subject: Dict = defaultdict(lambda: {'correct': 0, 'total': 0, 'quizzes': 0})
        by_topic: Dict = defaultdict(lambda: {'correct': 0, 'total': 0})
        for a in attempts:
            s = by_subject[a['subject'] or 'general']
            s['correct'] += a['correct']; s['total'] += a['total']; s['quizzes'] += 1
            t = by_topic[((a['subject'] or 'general'), a['topic'])]
            t['correct'] += a['correct']; t['total'] += a['total']

        def pct(d):
            return round(100 * d['correct'] / d['total'], 1) if d['total'] else None

        subjects = [{'subject': k, **v, 'accuracy': pct(v)} for k, v in sorted(by_subject.items())]
        topics = [{'subject': k[0], 'topic': k[1], **v, 'accuracy': pct(v)} for k, v in by_topic.items()]
        topics.sort(key=lambda t: (t['accuracy'] if t['accuracy'] is not None else 101))

        total_q = sum(a['total'] for a in attempts)
        total_c = sum(a['correct'] for a in attempts)

        days = {_day(r['created_at']) for r in activity} | {_day(a['created_at']) for a in attempts}
        streak, today = 0, datetime.now(timezone.utc).date()
        cursor = today if today in days else today - timedelta(days=1)
        while cursor in days:
            streak += 1
            cursor -= timedelta(days=1)

        counts = defaultdict(int)
        for r in activity:
            counts[r['kind']] += 1

        return {
            'overall': {'quizzes_taken': len(attempts), 'questions_answered': total_q,
                        'correct': total_c, 'accuracy': round(100 * total_c / total_q, 1) if total_q else None},
            'subjects': subjects,
            'topics': topics[:15],
            'weak_topics': self.weak_topics(user_id),
            'activity': {'doubts_asked': counts['doubt'], 'revisions': counts['revision'],
                         'quizzes': counts['quiz'], 'study_streak_days': streak},
            'recent_attempts': attempts[:8],
        }

    def summary_text(self, user_id: str) -> str:
        s = self.summary(user_id)
        o, a = s['overall'], s['activity']
        if not o['quizzes_taken'] and not a['doubts_asked'] and not a['revisions']:
            return ('No activity recorded yet. Ask a doubt, take a quiz or revise a topic and your '
                    'progress will appear here and on the Dashboard tab.')
        lines = [f"Doubts asked: {a['doubts_asked']}   Revisions: {a['revisions']}   "
                 f"Quizzes taken: {o['quizzes_taken']}   Study streak: {a['study_streak_days']} day(s)"]
        if o['accuracy'] is not None:
            lines.append(f"Overall quiz accuracy: {o['accuracy']}% ({o['correct']}/{o['questions_answered']})")
        for sub in s['subjects']:
            if sub['accuracy'] is not None:
                lines.append(f"- {sub['subject'].title()}: {sub['accuracy']}% over {sub['total']} questions")
        if s['weak_topics']:
            lines.append('Topics to revise (below 60% accuracy):')
            lines += [f"- {w['topic']} ({w['subject']}): {w['accuracy']}%" for w in s['weak_topics'][:5]]
        else:
            lines.append('No weak topics detected yet (needs at least 3 answered questions per topic).')
        return '\n'.join(lines)
