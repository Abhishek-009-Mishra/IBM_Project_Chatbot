"""Headless-browser smoke test of the UI (needs: pip install playwright && playwright install chromium).

Uses a FAKE LLM and FAKE embedder, so it checks frontend wiring only, not model quality.
Run:  python tests/ui_smoke_fake.py
"""
import json
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright.sync_api import sync_playwright
from werkzeug.datastructures import FileStorage
from werkzeug.serving import make_server

from app import create_app
from app.config import AppConfig
from tests.conftest import BIO, PYQ, FakeProvider, HashingEmbedder, make_pdf

tmp = tempfile.mkdtemp()
attrs = {k: getattr(AppConfig, k) for k in dir(AppConfig) if k.isupper()}
attrs.update(BOOKS_FOLDER=f'{tmp}/books', DATA_FOLDER=f'{tmp}/data', DB_PATH=f'{tmp}/data/t.db',
             VECTOR_DIR=f'{tmp}/data/vec', RETRIEVAL_MIN_SCORE=0.05, SECRET_KEY='t', ADMIN_TOKEN=None)
QUIZ = json.dumps({'questions': [{'question': f'Question {i}?', 'options': ['A1', 'B1', 'C1', 'D1'],
                                  'answer_index': 1, 'explanation': 'Because B.'} for i in range(3)]})


def responder(msgs):
    sysmsg = msgs[0]['content']
    if 'multiple-choice' in sysmsg: return QUIZ
    if 'flashcards' in sysmsg: return json.dumps({'cards': [{'front': 'Front?', 'back': 'Back!'}]})
    return 'Mitosis has prophase, metaphase, anaphase and telophase [S1].'


app = create_app(type('C', (), attrs), llm_provider=FakeProvider(responder), embedder=HashingEmbedder())
make_pdf(f'{tmp}/bio.pdf', BIO); make_pdf(f'{tmp}/pyq.pdf', PYQ)
for fn, kind, title in (('bio.pdf', 'ncert', 'NCERT Biology XI'), ('pyq.pdf', 'pyq', 'NEET 2019')):
    with open(f'{tmp}/{fn}', 'rb') as f:
        app.rag.library.add_pdf(FileStorage(f, filename=fn), 'biology', kind, title)
app.rag.rebuild()
srv = make_server('127.0.0.1', 5077, app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()

errors, ok = [], []
def check(name, cond):
    (ok if cond else errors).append(name); print(('PASS ' if cond else 'FAIL ') + name)

with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page(viewport={'width': 1100, 'height': 900})
    js_errors = []
    page.on('pageerror', lambda e: js_errors.append(str(e)))
    page.on('console', lambda m: m.type == 'error' and 'fonts.g' not in m.text and 'ERR_' not in m.text and js_errors.append(m.text))
    page.goto('http://127.0.0.1:5077/')
    page.wait_for_function("document.getElementById('statusText').textContent.includes('Model')")
    check('status strip shows model + index', 'fake' in page.inner_text('#statusText') and 'Index:' in page.inner_text('#statusText'))

    page.select_option('#subjectSelect', 'biology')
    page.fill('#userInput', 'What are the stages of mitosis?'); page.click('#sendBtn')
    page.wait_for_selector('.msg.bot .badge.model')
    check('bot reply shows model badge', 'fake · fake-model-1' in page.inner_text('.msg.bot .badges'))
    check('citation tab shows book and page', 'NCERT Biology XI · pg 2' in page.inner_text('.source-tab'))
    page.click('.source-tab'); check('excerpt expands', page.is_visible('.excerpt') and 'prophase' in page.inner_text('.excerpt'))

    page.select_option('#modeSelect', 'ncert'); page.fill('#userInput', 'photosynthesis chloroplast'); page.click('#sendBtn')
    page.wait_for_function("document.querySelectorAll('.msg.bot').length===2")
    check('NCERT search shows "no model used"', 'no model used' in page.inner_text('.msg.bot:nth-of-type(4) .badges'))
    page.select_option('#modeSelect', 'auto')

    page.fill('#userInput', 'quiz me on mitosis'); page.click('#sendBtn')
    page.wait_for_selector('text=Start quiz'); page.click('text=Start quiz')
    check('quiz opens from chat', page.is_visible('#view-quiz.active') and page.locator('.q-card').count() == 3)
    for i in range(3): page.check(f'input[name="q{i}"][value="1"]')
    page.click('text=Submit answers'); page.wait_for_selector('.score')
    check('quiz graded 3/3', '3 / 3' in page.inner_text('.score'))

    page.click('.tab[data-view="revision"]'); page.fill('#revTopic', 'mitosis'); page.select_option('#revFormat', 'flashcards')
    page.click('#revGo'); page.wait_for_selector('.card'); page.click('.card')
    check('flashcard flips', 'Back!' in page.inner_text('.card'))

    page.click('.tab[data-view="dashboard"]'); page.wait_for_selector('.stat-grid')
    check('dashboard shows quiz accuracy 100%', '100%' in page.inner_text('#dashOut'))

    page.click('.tab[data-view="library"]'); page.wait_for_selector('table')
    check('library lists both PDFs', 'NCERT Biology XI' in page.inner_text('#libOut') and 'NEET 2019' in page.inner_text('#libOut'))
    page.click('#rebuildBtn'); page.wait_for_function("document.getElementById('libStatus').textContent.includes('Indexed') || document.getElementById('libStatus').textContent.includes('Index ready')", timeout=15000)
    check('rebuild completes from UI', True)

    page.click('#historyBtn'); page.wait_for_selector('.conv')
    check('history lists conversation', page.locator('.conv').count() >= 1)
    page.click('.conv button.open'); page.wait_for_selector('.msg.bot')
    check('history reopens conversation with citations', page.locator('.source-tab').count() >= 1)
    page.click('#clearBtn'); check('new chat restores welcome', page.is_visible('#welcomeScreen'))
    page.set_viewport_size({'width': 390, 'height': 800}); page.click('.tab[data-view="chat"]')
    check('mobile layout has no horizontal overflow', page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'))
    check('no JS errors', not js_errors) or print(js_errors)
    if js_errors: print(js_errors)
    b.close()
print(f'\n{len(ok)} passed, {len(errors)} failed'); sys.exit(1 if errors else 0)
