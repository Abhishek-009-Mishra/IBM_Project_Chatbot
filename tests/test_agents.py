import json

import pytest

from app.agents.graph import classify_intent
from app.agents.quiz import parse_questions
from app.agents.revision import parse_cards
from tests.conftest import FakeProvider

QUIZ_JSON = json.dumps({'questions': [
    {'question': f'Q{i}?', 'options': ['a', 'b', 'c', 'd'], 'answer_index': i % 4, 'explanation': 'because'}
    for i in range(5)]})


@pytest.mark.parametrize('q,expected', [
    ('Explain Newton second law', 'doubt_solver'),
    ('quiz me on mitosis', 'quiz'),
    ('give me 10 mcqs on thermodynamics', 'quiz'),
    ('show previous year questions on photosynthesis', 'pyq'),
    ('NEET 2019 questions on cell', 'pyq'),
    ('revise genetics', 'revision'),
    ('make flashcards for cell cycle', 'revision'),
    ('which chapter covers hybridization', 'ncert_search'),
    ('find mitosis in ncert', 'ncert_search'),
    ('revise my weak topics', 'revision'),
    ('quiz me on my weak topics', 'quiz'),
    ('how am i doing', 'progress'),
    ('what are my weak topics', 'progress'),
    ('explain according to NCERT why the sky is blue', 'doubt_solver'),
])
def test_router_intents(q, expected):
    assert classify_intent(q) == expected


def test_explicit_mode_overrides_keywords(indexed_app):
    r = indexed_app.orchestrator.run('quiz me on mitosis', 'u1', 'biology', mode='ncert')
    assert r['intent'] == 'ncert_search' and r['agent'] == 'ncert_search'


def test_doubt_solver_grounds_in_retrieved_pages_and_labels_model(indexed_app):
    p = indexed_app.llm
    r = indexed_app.orchestrator.run('What are the stages of mitosis?', 'u1', 'biology')
    assert r['agent'] == 'doubt_solver' and r['provider'] == 'fake' and r['model'] == 'fake-model-1'
    assert r['sources'] and r['sources'][0]['page'] == 2 and r['sources'][0]['title'] == 'NCERT Biology XI'
    sent = p.calls[-1][-1]['content']
    assert 'Source 1 | NCERT Biology XI, page 2' in sent and 'prophase' in sent


def test_doubt_solver_reports_model_failure_without_fallback(make_app, pdfs):
    app = make_app(FakeProvider(configured=False))
    r = app.orchestrator.run('What is mitosis?', 'u1', 'biology')
    assert r['error'] and 'Model unavailable (fake)' in r['text'] and r['provider'] == 'fake'


def test_doubt_without_index_is_flagged_ungrounded(make_app):
    app = make_app(FakeProvider())
    r = app.orchestrator.run('What is mitosis?', 'u1', None)
    assert 'NOT grounded' in r['text'] and r['sources'] == []


def test_ncert_search_uses_no_llm(indexed_app):
    n = len(indexed_app.llm.calls)
    r = indexed_app.orchestrator.run('find photosynthesis chloroplast in ncert', 'u1', 'biology')
    assert r['agent'] == 'ncert_search' and r['provider'] is None
    assert r['sources'] and all(s['kind'] == 'ncert' for s in r['sources'])
    assert len(indexed_app.llm.calls) == n


def test_pyq_never_invents_when_no_pyq_uploaded(make_app, pdfs):
    from werkzeug.datastructures import FileStorage
    app = make_app(FakeProvider())
    with open(pdfs / 'bio.pdf', 'rb') as f:
        app.rag.library.add_pdf(FileStorage(f, filename='bio.pdf'), 'biology', 'ncert', 'Bio')
    app.rag.rebuild()
    r = app.orchestrator.run('previous year questions on mitosis', 'u1', 'biology')
    assert r['error'] and 'will not make up' in r['text'] and not r['sources']
    assert app.llm.calls == []


def test_pyq_returns_only_uploaded_text_with_source(indexed_app):
    r = indexed_app.orchestrator.run('pyq photosynthesis organelle chloroplast', 'u1', 'biology')
    assert r['agent'] == 'pyq' and r['sources']
    assert all(s['kind'] == 'pyq' and s['title'] == 'NEET 2019 Paper' for s in r['sources'])
    assert 'Chloroplast' in r['sources'][0]['excerpt'] and r['provider'] is None


def test_parse_questions_validates():
    assert len(parse_questions('```json\n' + QUIZ_JSON + '\n```')) == 5
    bad = json.dumps({'questions': [{'question': 'x', 'options': ['a', 'b'], 'answer_index': 0},
                                    {'question': 'y', 'options': list('abcd'), 'answer_index': 9},
                                    {'question': 'z', 'options': list('abcd'), 'answer': 'C'}]})
    out = parse_questions(bad)
    assert len(out) == 1 and out[0]['answer_index'] == 2
    with pytest.raises(ValueError):
        parse_questions('not json at all')


def test_quiz_generate_submit_and_progress(indexed_app):
    indexed_app.llm.responder = lambda m: QUIZ_JSON
    quiz_agent = indexed_app.orchestrator.agents['quiz']
    quiz = quiz_agent.generate('u1', 'biology', 'mitosis stages', 5)
    assert len(quiz['questions']) == 5 and 'answer_index' not in json.dumps(quiz)
    assert quiz['provider'] == 'fake' and 'not NEET previous-year' in quiz['label']
    res = quiz_agent.submit('u1', quiz['quiz_id'], {'0': 0, '1': 1, '2': 0, '3': 0, '4': 0})
    assert res['score'] == 3 and res['total'] == 5
    from app.agents.base import AgentError
    with pytest.raises(AgentError) as e:
        quiz_agent.submit('u1', quiz['quiz_id'], {})
    assert e.value.status == 409
    with pytest.raises(AgentError):
        quiz_agent.submit('someone-else', quiz['quiz_id'], {})
    summary = indexed_app.orchestrator.agents['progress'].summary('u1')
    assert summary['overall']['questions_answered'] == 5 and summary['overall']['accuracy'] == 60.0


def test_quiz_refuses_without_context(indexed_app):
    from app.agents.base import AgentError
    indexed_app.config['RETRIEVAL_MIN_SCORE'] = 0.6   # fake hashing embedder can collide on tiny queries
    with pytest.raises(AgentError) as e:
        indexed_app.orchestrator.agents['quiz'].generate('u1', 'biology', 'zzzqqq xxyyzz', 5)
    assert e.value.status == 404


def test_weak_topics_drive_revision(indexed_app):
    indexed_app.llm.responder = lambda m: QUIZ_JSON
    qa = indexed_app.orchestrator.agents['quiz']
    quiz = qa.generate('u2', 'biology', 'mitosis stages', 5)
    qa.submit('u2', quiz['quiz_id'], {})            # all unanswered -> 0/5
    assert indexed_app.progress.weak_topics('u2')[0]['topic'] == 'mitosis stages'
    indexed_app.llm.responder = lambda m: 'Key concepts\n- Mitosis has 4 stages [S1]'
    r = indexed_app.orchestrator.run('revise my weak topics', 'u2', None)
    assert r['agent'] == 'revision' and r['data']['from_weak_topics'] and 'Key concepts' in r['text']


def test_flashcards(indexed_app):
    indexed_app.llm.responder = lambda m: json.dumps({'cards': [{'front': 'Mitosis?', 'back': 'Equational division'}]})
    out = indexed_app.orchestrator.agents['revision'].generate('u1', 'biology', 'mitosis', 'flashcards')
    assert out['flashcards'][0]['back'] == 'Equational division'
    assert parse_cards('{"cards":[{"front":"a","back":"b"}]}')[0]['front'] == 'a'


def test_progress_agent_text_empty_and_nonempty(indexed_app):
    r = indexed_app.orchestrator.run('how am i doing', 'fresh-user', None)
    assert r['agent'] == 'progress' and 'No activity' in r['text']
    indexed_app.orchestrator.run('What is mitosis?', 'fresh-user', 'biology')
    r = indexed_app.orchestrator.run('my progress', 'fresh-user', None)
    assert 'Doubts asked: 1' in r['text']
