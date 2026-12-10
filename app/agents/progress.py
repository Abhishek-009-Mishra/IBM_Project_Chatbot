"""Agent 6 - Student Progress Tracker: deterministic analytics, no LLM involved."""

from typing import Dict

from app.agents.base import BaseAgent


class ProgressAgent(BaseAgent):
    name = 'progress'
    description = 'Reports quiz accuracy, weak topics and study streaks from recorded activity.'

    def summary(self, user_id: str) -> Dict:
        return self.s.progress.summary(user_id)

    def run(self, state: Dict) -> Dict:
        uid = state['user_id']
        return self.result(self.s.progress.summary_text(uid),
                           data={'type': 'progress', 'summary': self.s.progress.summary(uid)})
