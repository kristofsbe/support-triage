from app.kb.ingest import Article, chunk_article, load_articles, parse_article
from app.kb.search import rrf_merge, to_or_tsquery
from tests.fakes import MemoryKbSearch


def test_parse_article() -> None:
    a = parse_article("---\nid: KB-NL-999\nlang: nl\ntitle: Test\ntags: [a, b]\n---\nBody text")
    assert a.id == "KB-NL-999" and a.tags == ["a", "b"] and a.body == "Body text"


def test_chunking_keeps_all_text_and_prefixes_title() -> None:
    paras = [" ".join(f"w{i}_{j}" for j in range(40)) for i in range(6)]
    a = Article(id="X", lang="en", title="Title", tags=["t"], body="\n\n".join(paras))
    chunks = chunk_article(a, target_words=90)
    assert len(chunks) == 3
    assert all(c.text.startswith("Title\nt") for c in chunks)
    joined = " ".join(c.text for c in chunks)
    assert all(p.split()[0] in joined and p.split()[-1] in joined for p in paras)
    assert [c.index for c in chunks] == [0, 1, 2]


def test_rrf_merge() -> None:
    merged = rrf_merge([("a", 0.9), ("b", 0.8)], [("b", 3.0), ("c", 1.0)])
    assert merged[0][0] == "b"  # in both lists
    assert {m[0] for m in merged} == {"a", "b", "c"}
    assert merged[0][2] == 2 and merged[0][3] == 1


def test_tsquery_is_safe() -> None:
    assert to_or_tsquery("E47 & 'drop table' | x") == "e47 | drop | table"


def test_corpus_loads() -> None:
    arts = load_articles()
    assert len(arts) == 30
    assert len({a.id for a in arts}) == 30


async def test_lexical_search_finds_error_codes(kb: MemoryKbSearch) -> None:
    hits = await kb.search("foutcode E47 warmtepomp", limit=3)
    assert hits and hits[0].article_id in {"KB-NL-003", "KB-EN-001"}
    hits = await kb.search("F28 allumage", limit=3)
    assert hits[0].article_id == "KB-FR-001"
