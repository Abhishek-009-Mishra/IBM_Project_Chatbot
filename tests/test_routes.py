import io
import json

from tests.conftest import FakeProvider, make_pdf


def test_app_starts_with_no_credentials_and_reports_it(make_app):
    app = make_app()                                   # LLM_PROVIDER=none, no keys
    c = app.test_client()
    assert c.get('/').status_code == 200
    h = c.get('/api/health').get_json()
    assert h['status'] == 'healthy' and h['model']['provider'] == 'none' and h['model']['configured'] is False
    r = c.post('/api/chat', json={'text': 'What is mitosis?'}).get_json()
    assert r['error'] and 'Model unavailable (none)' in r['text']


def test_chat_persists_history_and_labels_model(indexed_app):
    c = indexed_app.test_client()
    r = c.post('/api/chat', json={'text': 'What are the stages of mitosis?', 'subject': 'biology'}).get_json()
    assert r['provider'] == 'fake' and r['model'] == 'fake-model-1' and r['sources'][0]['page'] == 2
    cid = r['conversation_id']
    r2 = c.post('/api/chat', json={'text': 'And meiosis?', 'subject': 'biology', 'conversation_id': cid}).get_json()
    assert r2['conversation_id'] == cid
    assert len(indexed_app.llm.calls[-1]) >= 4          # system + 2 history + user
    convs = c.get('/api/conversations').get_json()['conversations']
    assert len(convs) == 1 and convs[0]['id'] == cid
    msgs = c.get(f'/api/conversations/{cid}').get_json()['messages']
    assert [m['role'] for m in msgs] == ['user', 'assistant', 'user', 'assistant']
    assert msgs[1]['meta']['provider'] == 'fake' and msgs[1]['meta']['sources']
    assert c.delete(f'/api/conversations/{cid}').status_code == 200
    assert c.get(f'/api/conversations/{cid}').status_code == 404


def test_conversations_are_private_per_session(indexed_app):
    a, b = indexed_app.test_client(), indexed_app.test_client()
    cid = a.post('/api/chat', json={'text': 'hello mitosis'}).get_json()['conversation_id']
    assert b.get(f'/api/conversations/{cid}').status_code == 404
    assert b.get('/api/conversations').get_json()['conversations'] == []


def test_chat_validation(indexed_app):
    c = indexed_app.test_client()
    assert c.post('/api/chat', json={'text': '  '}).status_code == 400
    assert c.post('/api/chat', json={'text': 'x' * 5000}).status_code == 400


def test_legacy_chat_path_with_form_data(indexed_app):
    r = indexed_app.test_client().post('/chat', data={'text': 'What is mitosis?'})
    assert r.status_code == 200 and r.get_json()['text']


def test_upload_rebuild_flow_over_http(make_app, tmp_path):
    app = make_app(FakeProvider())
    c = app.test_client()
    pdf = tmp_path / 'u.pdf'
    make_pdf(pdf, ['Mitosis has prophase metaphase anaphase telophase stages in cell division.'] * 3)
    r = c.post('/api/library/upload', data={'file': (io.BytesIO(pdf.read_bytes()), 'u.pdf'),
                                            'subject': 'biology', 'kind': 'ncert', 'title': 'My Bio'},
               content_type='multipart/form-data')
    assert r.status_code == 201 and r.get_json()['added'][0]['title'] == 'My Bio'
    assert c.post('/api/library/rebuild').status_code == 202
    import time
    for _ in range(100):
        st = c.get('/api/library/status').get_json()
        if st['build']['status'] != 'building':
            break
        time.sleep(0.05)
    assert st['build']['status'] == 'done' and st['index_ready'] and st['num_chunks'] > 0
    lib = c.get('/api/library').get_json()
    assert lib['documents'][0]['indexed'] is True
    ans = c.post('/api/chat', json={'text': 'stages of mitosis', 'subject': 'biology'}).get_json()
    assert ans['sources'][0]['title'] == 'My Bio'
    did = lib['documents'][0]['id']
    assert c.delete(f'/api/library/{did}').status_code == 200
    assert c.get('/api/library').get_json()['documents'] == []


def test_upload_rejects_bad_input(make_app):
    c = make_app().test_client()
    post = lambda **kw: c.post('/api/library/upload', content_type='multipart/form-data', **kw)
    assert post(data={'subject': 'biology', 'kind': 'ncert'}).status_code == 400
    r = post(data={'file': (io.BytesIO(b'not a pdf'), 'x.pdf'), 'subject': 'biology', 'kind': 'ncert'})
    assert r.status_code == 400 and 'not a valid PDF' in r.get_json()['error']
    r = post(data={'file': (io.BytesIO(b'%PDF-1.4'), 'x.pdf'), 'subject': 'maths', 'kind': 'ncert'})
    assert r.status_code == 400
    r = post(data={'file': (io.BytesIO(b'%PDF-1.4'), '../../evil.pdf'), 'subject': 'biology', 'kind': 'ncert'})
    assert r.status_code == 201 and r.get_json()['added'][0]['filename'] == 'evil.pdf'


def test_admin_token_protects_library_mutations(make_app):
    c = make_app(ADMIN_TOKEN='s3cret').test_client()
    assert c.post('/api/library/rebuild').status_code == 401
    assert c.post('/api/library/rebuild', headers={'X-Admin-Token': 'wrong'}).status_code == 401
    r = c.post('/api/library/rebuild', headers={'X-Admin-Token': 's3cret'})
    assert r.status_code == 400                         # authorised; library is empty
    assert c.get('/api/library').get_json()['admin_token_required'] is True


def test_quiz_http_flow_and_dashboard(indexed_app):
    q = {'questions': [{'question': f'Q{i}', 'options': list('abcd'), 'answer_index': 0, 'explanation': 'e'}
                       for i in range(3)]}
    indexed_app.llm.responder = lambda m: json.dumps(q)
    c = indexed_app.test_client()
    quiz = c.post('/api/quiz/generate', json={'subject': 'biology', 'topic': 'mitosis', 'num_questions': 3}).get_json()
    assert len(quiz['questions']) == 3 and quiz['provider'] == 'fake'
    res = c.post(f"/api/quiz/{quiz['quiz_id']}/submit", json={'answers': {'0': 0, '1': 0, '2': 3}}).get_json()
    assert res['score'] == 2 and res['results'][2]['correct_index'] == 0
    assert c.post(f"/api/quiz/{quiz['quiz_id']}/submit", json={'answers': {}}).status_code == 409
    prog = c.get('/api/progress').get_json()
    assert prog['overall']['quizzes_taken'] == 1 and prog['subjects'][0]['subject'] == 'biology'
    assert c.post('/api/quiz/generate', json={'topic': ''}).status_code == 400
    assert c.post('/api/quiz/generate', json={'topic': 'x', 'num_questions': 'abc'}).status_code == 400


def test_quiz_via_chat_returns_inline_quiz(indexed_app):
    q = {'questions': [{'question': 'Q', 'options': list('abcd'), 'answer_index': 1, 'explanation': 'e'}]}
    indexed_app.llm.responder = lambda m: json.dumps(q)
    r = indexed_app.test_client().post('/api/chat', json={'text': 'quiz me on mitosis', 'subject': 'biology'}).get_json()
    assert r['agent'] == 'quiz' and r['data']['type'] == 'quiz' and r['data']['quiz']['quiz_id']


def test_quiz_model_garbage_is_reported_not_faked(indexed_app):
    indexed_app.llm.responder = lambda m: 'Sorry, here are some questions: 1) ...'
    r = indexed_app.test_client().post('/api/quiz/generate', json={'subject': 'biology', 'topic': 'mitosis'})
    assert r.status_code == 502 and 'unusable quiz' in r.get_json()['error']


def test_revision_endpoint(indexed_app):
    indexed_app.llm.responder = lambda m: 'Key concepts\n- Photosynthesis [S1]'
    r = indexed_app.test_client().post('/api/revision', json={'subject': 'biology', 'topic': 'photosynthesis'}).get_json()
    assert r['provider'] == 'fake' and 'Key concepts' in r['text'] and r['sources']
