import pytest
from whoosh.analysis import StemmingAnalyzer

from WhooshPeewee import SearchIndex


def article_index(models, path, **options):
    return SearchIndex(
        models["Article"],
        path,
        fields=[
            "title",
            "body",
        ],
        **options,
    )


def found(search_index, query):
    return [
        result.pk
        for result in search_index.search(query)
    ]


@pytest.fixture
def escalation(models):
    return models["Article"].create(
        title="Privilege escalation",
        body="Escalating privileges on Linux.",
    )


def test_default_analyzer_does_not_stem(
    models,
    tmp_path,
    escalation,
):
    search_index = article_index(models, tmp_path)
    search_index.add(escalation)

    assert found(search_index, "escalate") == []
    assert found(search_index, "ESCALATION") == [escalation.id]


def test_stemming_analyzer(
    models,
    tmp_path,
    escalation,
):
    search_index = article_index(
        models,
        tmp_path,
        analyzer=StemmingAnalyzer(),
    )
    search_index.add(escalation)

    assert found(search_index, "escalate") == [escalation.id]
    assert found(search_index, "privilege") == [escalation.id]


def test_analyzer_applies_to_every_text_field(models, tmp_path):
    analyzer = StemmingAnalyzer()
    schema = article_index(
        models,
        tmp_path,
        analyzer=analyzer,
    ).schema()

    for name in ("content", "title", "body"):
        assert schema[name].analyzer == analyzer


@pytest.fixture
def boosted_articles(models):
    Article = models["Article"]

    return (
        Article.create(
            title="Linux",
            body="An introduction.",
        ),
        Article.create(
            title="Shells",
            body="Linux shells, Linux tools and Linux tricks.",
        ),
    )


def test_without_boosts_more_mentions_win(
    models,
    tmp_path,
    boosted_articles,
):
    titled, mentioned = boosted_articles
    search_index = article_index(models, tmp_path)
    search_index.add_many(boosted_articles)

    assert found(search_index, "linux") == [
        mentioned.id,
        titled.id,
    ]


def test_field_boosts(
    models,
    tmp_path,
    boosted_articles,
):
    titled, mentioned = boosted_articles
    search_index = article_index(
        models,
        tmp_path,
        field_boosts={"title": 5.0},
    )
    search_index.add_many(boosted_articles)

    assert found(search_index, "linux") == [
        titled.id,
        mentioned.id,
    ]


def test_field_boosts_with_explicit_fields(
    models,
    tmp_path,
    boosted_articles,
):
    titled, _ = boosted_articles
    search_index = article_index(
        models,
        tmp_path,
        field_boosts={"title": 5.0},
    )
    search_index.add_many(boosted_articles)

    assert found_in(search_index, "linux", ["title"]) == [titled.id]


def found_in(search_index, query, fields):
    return [
        result.pk
        for result in search_index.search(
            query,
            fields=fields,
        )
    ]


def test_cannot_boost_unindexed_field(models, tmp_path):
    with pytest.raises(ValueError):
        article_index(
            models,
            tmp_path,
            field_boosts={"summary": 2.0},
        )


def test_register_passes_options(search, models, tmp_path):
    analyzer = StemmingAnalyzer()
    search_index = search.register(
        models["Course"],
        fields=["name", "description"],
        index_name="stemmed_courses",
        analyzer=analyzer,
        field_boosts={"name": 2.0},
    )

    assert search_index.analyzer == analyzer
    assert search_index.field_boosts == {"name": 2.0}
