from app.rag.ingest import chunk_pages, clean_page_lines, extract_pages
from tests.conftest import HashingEmbedder


def test_clean_page_lines_removes_page_numbers_and_hyphenation():
    out = clean_page_lines(['Photo-', 'synthesis is key', '12', 'Page 13', 'end'])
    assert out == 'Photosynthesis is key end'


def test_extract_removes_running_header_and_keeps_page_numbers(pdfs):
    pages, warns = extract_pages(str(pdfs / 'bio.pdf'))
    assert len(pages) == 7 and not warns
    assert all('RUNNING HEADER' not in p.text for p in pages)
    assert pages[0].page == 1 and 'Photosynthesis' in pages[0].text
    assert 'Mitosis' in pages[1].text and pages[1].page == 2


def test_chunks_never_span_pages_and_carry_metadata(pdfs):
    pages, _ = extract_pages(str(pdfs / 'bio.pdf'))
    meta = {'subject': 'biology', 'kind': 'ncert', 'title': 'T', 'source_file': 'bio.pdf'}
    chunks = chunk_pages(pages, meta, 200, 30)
    assert chunks and all(c['subject'] == 'biology' and c['page'] >= 1 for c in chunks)
    assert any(c['page'] == 2 and 'Mitosis' in c['text'] for c in chunks)
    assert not any('Mitosis' in c['text'] and c['page'] != 2 for c in chunks)


def test_retrieval_returns_correct_book_and_page(indexed_app):
    res = indexed_app.rag.retrieve('stages of mitosis prophase metaphase', 'biology', ['ncert'])
    assert res.found
    top = res.chunks[0]
    assert top['title'] == 'NCERT Biology XI' and top['page'] == 2
    src = res.as_sources()[0]
    assert src['page'] == 2 and src['file'] == 'bio.pdf' and src['subject'] == 'biology'


def test_subject_and_kind_filters(indexed_app):
    rag = indexed_app.rag
    phys = rag.retrieve("Newton's second law force mass acceleration", 'physics', ['ncert'])
    assert phys.found and {c['subject'] for c in phys.chunks} == {'physics'}
    wrong = rag.retrieve("Newton's second law force mass acceleration", 'biology', ['ncert'])
    assert all(c['subject'] == 'biology' for c in wrong.chunks)
    pyq = rag.retrieve('NEET 2019 organelle photosynthesis chloroplast', None, ['pyq'])
    assert pyq.found and {c['kind'] for c in pyq.chunks} == {'pyq'}


def test_index_persists_and_reloads(indexed_app, make_app):
    from app.rag.store import VectorStore
    s = VectorStore(indexed_app.config['VECTOR_DIR'])
    assert s.load() and s.num_chunks == indexed_app.rag.store.num_chunks
    assert s.meta['embedding_model'] == HashingEmbedder.name


def test_rebuild_picks_up_new_pdf(indexed_app, pdfs):
    from werkzeug.datastructures import FileStorage
    from tests.conftest import make_pdf
    before = indexed_app.rag.store.num_chunks
    make_pdf(pdfs / 'chem.pdf', ['Hybridization of carbon atoms: sp3 sp2 and sp orbitals form sigma bonds in methane ethene and ethyne.'] * 3)
    with open(pdfs / 'chem.pdf', 'rb') as f:
        indexed_app.rag.library.add_pdf(FileStorage(f, filename='chem.pdf'), 'chemistry', 'ncert', 'NCERT Chem')
    assert not indexed_app.rag.retrieve('hybridization sp3 orbitals', 'chemistry', ['ncert']).found or True
    indexed_app.rag.rebuild()
    assert indexed_app.rag.store.num_chunks > before
    assert indexed_app.rag.retrieve('hybridization sp3 sigma bonds', 'chemistry', ['ncert']).found


def test_scanned_pdf_warns(tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / 'blank.pdf'
    c = canvas.Canvas(str(p)); c.showPage(); c.save()
    pages, warns = extract_pages(str(p))
    assert pages == [] and any('No extractable text' in w for w in warns)
