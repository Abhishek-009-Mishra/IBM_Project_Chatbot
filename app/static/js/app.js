(function () {
    "use strict";

    // ───────── helpers ─────────
    const $ = (id) => document.getElementById(id);
    function el(tag, props, ...kids) {
        const n = document.createElement(tag);
        for (const [k, v] of Object.entries(props || {})) {
            if (v === false || v == null) continue;
            if (k === 'class') n.className = v;
            else if (k === 'text') n.textContent = v;
            else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
            else n.setAttribute(k, v === true ? '' : v);
        }
        kids.flat().forEach((c) => { if (c != null && c !== false) n.append(c.nodeType ? c : document.createTextNode(String(c))); });
        return n;
    }

    const state = { subject: 'all', conversationId: null, adminToken: '', poll: null, lastQuiz: null };

    async function api(path, opts) {
        const { method = 'GET', json, form } = opts || {};
        const headers = {};
        if (state.adminToken) headers['X-Admin-Token'] = state.adminToken;
        let body;
        if (json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(json); }
        else if (form) body = form;
        const res = await fetch(path, { method, headers, body });
        let data = null;
        try { data = await res.json(); } catch (e) { /* non-JSON */ }
        if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
        return data;
    }

    const AGENT_LABEL = {
        doubt_solver: 'Doubt solver', ncert_search: 'NCERT search', pyq: 'Previous year Qs',
        quiz: 'Quiz generator', revision: 'Revision', progress: 'Progress tracker',
    };

    function modelBadge(provider, model) {
        if (provider) return el('span', { class: 'badge model', title: 'Model that generated this response', text: `${provider} · ${model}` });
        return el('span', { class: 'badge nomodel', text: 'no model used' });
    }

    function pageText(s) {
        const lbl = s.page_label && String(s.page_label) !== String(s.page) ? ` (printed ${s.page_label})` : '';
        return `${s.title} · pg ${s.page}${lbl}`;
    }

    function sourcesBlock(sources, extraClass) {
        const wrap = el('div', { class: 'sources-wrap' });
        const tabs = el('div', { class: 'sources' });
        const excerpts = el('div', { class: 'excerpts' });
        if (!sources || !sources.length) return wrap;
        sources.forEach((s) => {
            const ex = el('div', { class: 'excerpt', hidden: true }, s.excerpt || '');
            const tab = el('span', {
                class: 'source-tab', role: 'button', tabindex: '0', title: `${s.subject} · ${s.kind} · relevance ${s.score}`,
                onclick: () => { ex.hidden = !ex.hidden; tab.classList.toggle('open', !ex.hidden); },
                onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tab.click(); } },
            }, pageText(s), el('small', {}, ` · ${s.kind}`));
            tabs.append(tab); excerpts.append(ex);
        });
        wrap.append(tabs, excerpts);
        return wrap;
    }

    // ───────── navigation ─────────
    function switchView(name) {
        document.querySelectorAll('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
        document.querySelectorAll('.tab').forEach((t) => {
            const on = t.dataset.view === name;
            t.classList.toggle('active', on); t.setAttribute('aria-selected', on);
        });
        if (name === 'dashboard') loadDashboard();
        if (name === 'library') loadLibrary();
    }
    document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => switchView(t.dataset.view)));
    $('subjectSelect').addEventListener('change', (e) => {
        state.subject = e.target.value;
        $('userInput').placeholder = state.subject === 'all' ? 'Ask a NEET question...' : `Ask a ${state.subject} question...`;
    });

    // ───────── status strip ─────────
    async function refreshStatus() {
        const strip = $('statusStrip'), text = $('statusText');
        try {
            const h = await api('/api/health');
            const m = h.model, ix = h.index;
            const parts = [];
            if (m.configured) parts.push(`Model: ${m.provider} · ${m.model}`);
            else parts.push(`No model configured (provider "${m.provider}"${m.missing.length ? ', missing ' + m.missing.join(', ') : ''})`);
            parts.push(ix.index_ready ? `Index: ${ix.num_chunks} passages from ${ix.documents} document(s)` : 'Index: not built — add PDFs in Library');
            text.textContent = parts.join('   |   ');
            strip.classList.toggle('ready', m.configured && ix.index_ready);
            strip.classList.toggle('warn', !(m.configured && ix.index_ready));
        } catch (e) {
            text.textContent = 'Could not reach the server.';
            strip.classList.add('warn');
        }
    }

    // ───────── chat ─────────
    const chatMessages = $('chatMessages'), userInput = $('userInput'), sendBtn = $('sendBtn');
    const typing = $('typingIndicator'), welcomeHTML = $('welcomeScreen').outerHTML;

    const scrollBottom = () => { chatMessages.scrollTop = chatMessages.scrollHeight; };
    const removeWelcome = () => { const w = $('welcomeScreen'); if (w) w.remove(); };

    function addUser(text) {
        removeWelcome();
        chatMessages.append(el('div', { class: 'msg user' }, el('div', { class: 'msg-bubble', text })));
        scrollBottom();
    }

    function addBot(r) {
        removeWelcome();
        const body = el('div', { class: 'msg-body' });
        body.append(el('div', { class: 'msg-bubble' + (r.error ? ' error' : ''), text: r.text }));

        const badges = el('div', { class: 'badges' });
        badges.append(modelBadge(r.provider, r.model));
        if (r.agent) badges.append(el('span', { class: 'badge', text: AGENT_LABEL[r.agent] || r.agent }));
        body.append(badges);

        if (r.sources && r.sources.length) body.append(sourcesBlock(r.sources));
        else if (r.agent === 'doubt_solver' && !r.error)
            body.append(el('div', { class: 'sources' }, el('span', { class: 'source-tab none', text: 'No textbook passage matched' })));

        const d = r.data;
        if (d && d.type === 'quiz') {
            body.append(el('div', { class: 'inline-actions' },
                el('button', { class: 'btn small primary', onclick: () => { renderQuiz(d.quiz); switchView('quiz'); } }, 'Start quiz')));
        } else if (d && d.type === 'revision' && d.flashcards) {
            body.append(cardsGrid(d.flashcards));
        } else if (d && d.type === 'progress') {
            body.append(el('div', { class: 'inline-actions' },
                el('button', { class: 'btn small', onclick: () => switchView('dashboard') }, 'Open dashboard')));
        }
        chatMessages.append(el('div', { class: 'msg bot' }, body));
        scrollBottom();
    }

    async function sendMessage(text) {
        text = (text || '').trim();
        if (!text) return;
        addUser(text);
        userInput.value = '';
        sendBtn.disabled = true;
        const mode = $('modeSelect').value;
        $('typingText').textContent = mode === 'ncert' || mode === 'pyq' ? 'Searching your books...' : 'Thinking...';
        typing.classList.add('active');
        scrollBottom();
        try {
            const data = await api('/api/chat', { method: 'POST', json: {
                text, subject: state.subject, mode, conversation_id: state.conversationId } });
            state.conversationId = data.conversation_id;
            addBot(data);
        } catch (err) {
            addBot({ text: `Error: ${err.message}`, error: true, sources: [] });
        } finally {
            typing.classList.remove('active');
            sendBtn.disabled = false;
            userInput.focus();
        }
    }

    $('chatForm').addEventListener('submit', (e) => { e.preventDefault(); sendMessage(userInput.value); });
    chatMessages.addEventListener('click', (e) => {
        const chip = e.target.closest('.chip');
        if (chip) sendMessage(chip.dataset.q);
    });

    function newChat() {
        state.conversationId = null;
        chatMessages.innerHTML = welcomeHTML;
        switchView('chat');
        userInput.focus();
    }
    $('clearBtn').addEventListener('click', newChat);

    // ───────── history ─────────
    const panel = $('historyPanel');
    async function openHistory() {
        panel.hidden = false;
        const list = $('historyList');
        list.replaceChildren(el('p', { class: 'muted', text: 'Loading…' }));
        try {
            const { conversations } = await api('/api/conversations');
            list.replaceChildren();
            if (!conversations.length) list.append(el('p', { class: 'muted', text: 'No conversations yet.' }));
            conversations.forEach((c) => {
                list.append(el('div', { class: 'conv' },
                    el('button', { class: 'open', onclick: () => loadConversation(c.id) },
                        c.title, el('small', {}, `${new Date(c.updated_at).toLocaleString()}${c.subject ? ' · ' + c.subject : ''}`)),
                    el('button', { class: 'btn small danger', 'aria-label': 'Delete conversation', onclick: async () => {
                        if (!confirm('Delete this conversation?')) return;
                        try { await api(`/api/conversations/${c.id}`, { method: 'DELETE' }); } catch (e) { alert(e.message); }
                        if (state.conversationId === c.id) newChat();
                        openHistory();
                    } }, 'Delete')));
            });
        } catch (e) { list.replaceChildren(el('p', { class: 'error-box', text: e.message })); }
    }
    async function loadConversation(id) {
        try {
            const data = await api(`/api/conversations/${id}`);
            state.conversationId = id;
            chatMessages.innerHTML = '';
            data.messages.forEach((m) => {
                if (m.role === 'user') addUser(m.content);
                else addBot({ text: m.content, ...(m.meta || {}) });
            });
            panel.hidden = true;
            switchView('chat');
        } catch (e) { alert(e.message); }
    }
    $('historyBtn').addEventListener('click', openHistory);
    $('historyClose').addEventListener('click', () => { panel.hidden = true; });

    // ───────── quiz ─────────
    function renderQuiz(quiz) {
        state.lastQuiz = quiz;
        const out = $('quizOut');
        out.replaceChildren();
        out.append(el('div', { class: 'notice', text: quiz.label }),
            el('div', { class: 'badges' }, modelBadge(quiz.provider, quiz.model),
                el('span', { class: 'badge', text: `${quiz.topic} · ${quiz.difficulty}` })));
        const form = el('form', { autocomplete: 'off' });
        quiz.questions.forEach((q) => {
            form.append(el('div', { class: 'q-card' }, el('h3', {}, `${q.id + 1}. ${q.question}`),
                q.options.map((o, i) => el('label', { class: 'opt' },
                    el('input', { type: 'radio', name: `q${q.id}`, value: String(i) }), el('span', {}, o)))));
        });
        const submit = el('button', { class: 'btn primary', type: 'submit' }, 'Submit answers');
        form.append(submit);
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            const answers = {};
            quiz.questions.forEach((q) => {
                const c = form.querySelector(`input[name="q${q.id}"]:checked`);
                if (c) answers[q.id] = Number(c.value);
            });
            submit.disabled = true;
            try { renderResults(await api(`/api/quiz/${quiz.quiz_id}/submit`, { method: 'POST', json: { answers } })); }
            catch (err) { submit.disabled = false; out.append(el('div', { class: 'error-box', text: err.message })); }
        });
        out.append(form);
        if (quiz.sources && quiz.sources.length) out.append(el('p', { class: 'muted', text: 'Questions were written from these passages:' }), sourcesBlock(quiz.sources));
    }

    function renderResults(res) {
        const out = $('quizOut');
        out.replaceChildren(
            el('div', { class: 'score' }, `${res.score} / ${res.total}`, el('small', {}, `  ${res.percentage}% · ${res.topic}`)),
            el('div', { class: 'notice', text: res.label }));
        res.results.forEach((r) => {
            out.append(el('div', { class: 'q-card' }, el('h3', {}, `${r.id + 1}. ${r.question}`),
                r.options.map((o, i) => el('div', {
                    class: 'opt ' + (i === r.correct_index ? 'right' : (i === r.selected ? 'wrong' : '')) },
                    el('span', {}, `${'ABCD'[i]}. ${o}`), i === r.selected ? el('small', {}, ' (your answer)') : null)),
                r.selected == null ? el('div', { class: 'explain', text: 'Not answered.' }) : null,
                r.explanation ? el('div', { class: 'explain', text: r.explanation }) : null));
        });
        out.append(el('button', { class: 'btn primary', onclick: () => { out.replaceChildren(); $('quizTopic').focus(); } }, 'New quiz'));
    }

    $('quizForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const btn = $('quizGo'), out = $('quizOut');
        btn.disabled = true; btn.textContent = 'Generating…';
        out.replaceChildren(el('p', { class: 'muted', text: 'Reading your books and writing questions…' }));
        try {
            renderQuiz(await api('/api/quiz/generate', { method: 'POST', json: {
                subject: state.subject, topic: $('quizTopic').value, num_questions: Number($('quizCount').value),
                difficulty: $('quizDifficulty').value } }));
        } catch (err) { out.replaceChildren(el('div', { class: 'error-box', text: err.message })); }
        finally { btn.disabled = false; btn.textContent = 'Generate'; }
    });

    // ───────── revision ─────────
    function cardsGrid(cards) {
        return el('div', { class: 'cards' }, cards.map((c) => {
            const card = el('button', { class: 'card', type: 'button', 'aria-label': 'Flip card' },
                el('small', {}, 'tap to flip'), el('span', {}, c.front));
            let flipped = false;
            card.addEventListener('click', () => {
                flipped = !flipped;
                card.classList.toggle('flipped', flipped);
                card.replaceChildren(el('small', {}, flipped ? 'answer' : 'tap to flip'), el('span', {}, flipped ? c.back : c.front));
            });
            return card;
        }));
    }

    async function revise(topic, format) {
        const btn = $('revGo'), out = $('revOut');
        btn.disabled = true; btn.textContent = 'Working…';
        out.replaceChildren(el('p', { class: 'muted', text: 'Reading your books…' }));
        try {
            const r = await api('/api/revision', { method: 'POST', json: { subject: state.subject, topic, format } });
            out.replaceChildren(
                el('div', { class: 'badges' }, modelBadge(r.provider, r.model),
                    el('span', { class: 'badge', text: r.from_weak_topics ? `weak topic: ${r.topic}` : r.topic })),
                r.flashcards ? cardsGrid(r.flashcards) : el('div', { class: 'notes', text: r.text }),
                sourcesBlock(r.sources));
        } catch (err) { out.replaceChildren(el('div', { class: 'error-box', text: err.message })); }
        finally { btn.disabled = false; btn.textContent = 'Revise'; }
    }
    $('revForm').addEventListener('submit', (e) => { e.preventDefault(); revise($('revTopic').value, $('revFormat').value); });

    // ───────── dashboard ─────────
    async function loadDashboard() {
        const out = $('dashOut');
        try {
            const p = await api('/api/progress');
            const o = p.overall, a = p.activity;
            const stat = (v, label) => el('div', { class: 'stat' }, el('b', {}, v), el('span', {}, label));
            out.replaceChildren(
                el('div', { class: 'stat-grid' },
                    stat(o.accuracy == null ? '—' : `${o.accuracy}%`, 'Quiz accuracy'),
                    stat(String(o.quizzes_taken), 'Quizzes taken'),
                    stat(String(a.doubts_asked), 'Doubts asked'),
                    stat(String(a.revisions), 'Revisions'),
                    stat(`${a.study_streak_days}d`, 'Study streak')));
            out.append(el('h3', { class: 'section-title', text: 'Accuracy by subject' }));
            const scored = p.subjects.filter((s) => s.accuracy != null);
            if (!scored.length) out.append(el('p', { class: 'muted', text: 'Take a quiz to see subject accuracy.' }));
            scored.forEach((s) => out.append(el('div', { class: 'bar-row' },
                el('span', {}, s.subject), el('div', { class: 'bar' }, el('i', { class: s.accuracy < 60 ? 'low' : '', style: `width:${s.accuracy}%` })),
                el('span', {}, `${s.accuracy}% (${s.total})`))));
            out.append(el('h3', { class: 'section-title', text: 'Weak topics (below 60%)' }));
            if (!p.weak_topics.length) out.append(el('p', { class: 'muted', text: 'None yet. A topic needs at least 3 answered questions.' }));
            p.weak_topics.forEach((w) => out.append(el('div', { class: 'list-row' },
                el('span', {}, `${w.topic} · ${w.subject || 'general'} · ${w.accuracy}% (${w.correct}/${w.total})`),
                el('button', { class: 'btn small', onclick: () => { $('revTopic').value = w.topic; switchView('revision'); } }, 'Revise'))));
            out.append(el('h3', { class: 'section-title', text: 'Recent quizzes' }));
            if (!p.recent_attempts.length) out.append(el('p', { class: 'muted', text: 'No quizzes yet.' }));
            p.recent_attempts.forEach((r) => out.append(el('div', { class: 'list-row' },
                el('span', {}, `${r.topic} · ${r.subject || 'general'}`),
                el('span', {}, `${r.correct}/${r.total} · ${new Date(r.created_at).toLocaleDateString()}`))));
        } catch (e) { out.replaceChildren(el('div', { class: 'error-box', text: e.message })); }
    }

    // ───────── library ─────────
    async function loadLibrary() {
        try {
            const d = await api('/api/library');
            $('adminRow').hidden = !d.admin_token_required;
            const st = d.status;
            $('libStatus').textContent = st.build.status === 'building' ? st.build.message
                : st.index_ready ? `Index ready: ${st.num_chunks} passages · model ${st.embedding_model}` : 'Index not built yet.';
            if (st.build.status === 'building') pollBuild();
            const out = $('libOut');
            if (!d.documents.length) { out.replaceChildren(el('p', { class: 'muted', text: 'No PDFs yet. Upload NCERT books above.' })); return; }
            out.replaceChildren(el('table', {},
                el('thead', {}, el('tr', {}, ['Title', 'Subject', 'Type', 'Pages', 'Passages', 'Indexed', ''].map((h) => el('th', {}, h)))),
                el('tbody', {}, d.documents.map((x) => el('tr', {},
                    el('td', {}, x.title), el('td', {}, x.subject), el('td', {}, x.kind),
                    el('td', {}, x.pages ?? '—'), el('td', {}, x.chunks ?? '—'), el('td', {}, x.indexed ? 'yes' : 'no'),
                    el('td', {}, el('button', { class: 'btn small danger', onclick: async () => {
                        if (!confirm(`Delete "${x.title}"? Rebuild the index afterwards.`)) return;
                        try { await api(`/api/library/${x.id}`, { method: 'DELETE' }); } catch (e) { alert(e.message); }
                        loadLibrary();
                    } }, 'Delete')))))));
        } catch (e) { $('libOut').replaceChildren(el('div', { class: 'error-box', text: e.message })); }
    }

    function pollBuild() {
        clearInterval(state.poll);
        state.poll = setInterval(async () => {
            try {
                const st = await api('/api/library/status');
                $('libStatus').textContent = st.build.message || '';
                if (st.build.status !== 'building') {
                    clearInterval(state.poll);
                    $('rebuildBtn').disabled = false;
                    if (st.build.status === 'error') $('libStatus').textContent = `Rebuild failed: ${st.build.message}`;
                    else if (st.build.warnings && st.build.warnings.length) $('libStatus').textContent += `  Warnings: ${st.build.warnings.join(' | ')}`;
                    loadLibrary(); refreshStatus();
                }
            } catch (e) { clearInterval(state.poll); }
        }, 1500);
    }

    $('adminToken').addEventListener('input', (e) => { state.adminToken = e.target.value; });
    $('uploadForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const form = new FormData();
        Array.from($('uploadFiles').files).forEach((f) => form.append('file', f));
        form.append('subject', $('uploadSubject').value);
        form.append('kind', $('uploadKind').value);
        form.append('title', $('uploadTitle').value);
        $('libStatus').textContent = 'Uploading…';
        try {
            const r = await api('/api/library/upload', { method: 'POST', form });
            $('libStatus').textContent = r.message + (r.failed.length ? ' Failed: ' + r.failed.map((f) => `${f.file} (${f.error})`).join('; ') : '');
            $('uploadForm').reset();
            loadLibrary();
        } catch (err) { $('libStatus').textContent = `Upload failed: ${err.message}`; }
    });
    $('rebuildBtn').addEventListener('click', async () => {
        $('rebuildBtn').disabled = true;
        $('libStatus').textContent = 'Starting rebuild…';
        try { await api('/api/library/rebuild', { method: 'POST' }); pollBuild(); }
        catch (err) { $('rebuildBtn').disabled = false; $('libStatus').textContent = `Rebuild failed: ${err.message}`; }
    });

    // ───────── init ─────────
    refreshStatus();
    userInput.focus();
})();
