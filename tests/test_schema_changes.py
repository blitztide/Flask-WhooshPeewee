import pytest
from whoosh.analysis import StemmingAnalyzer

from WhooshPeewee import SearchIndex


@pytest.fixture
def user(models):
    return models["User"].create(
        username="Steve",
        email="steve@example.com",
    )


def user_index(models, path, fields, **options):
    return SearchIndex(
        models["User"],
        path,
        fields=fields,
        **options,
    )


def test_new_index_is_not_recreated(models, tmp_path):
    search_index = user_index(models, tmp_path, ["username"])

    assert not search_index.recreated


def test_same_schema_keeps_documents(models, tmp_path, user):
    user_index(models, tmp_path, ["username"]).add(user)

    search_index = user_index(models, tmp_path, ["username"])

    assert not search_index.recreated
    assert len(search_index.search("steve")) == 1


def test_added_field_recreates_index(models, tmp_path, user):
    user_index(models, tmp_path, ["username"]).add(user)

    search_index = user_index(
        models,
        tmp_path,
        ["username", "email"],
    )

    assert search_index.recreated
    assert search_index.open().doc_count() == 0
    assert "email" in search_index.open().schema.names()

    search_index.rebuild()

    assert len(search_index.search("steve@example.com")) == 1


def test_removed_field_recreates_index(models, tmp_path):
    user_index(models, tmp_path, ["username", "email"])

    search_index = user_index(models, tmp_path, ["username"])

    assert search_index.recreated
    assert "email" not in search_index.open().schema.names()


def test_stored_field_change_recreates_index(models, tmp_path):
    user_index(models, tmp_path, ["username"])

    search_index = user_index(
        models,
        tmp_path,
        ["username"],
        stored_fields=["username"],
    )

    assert search_index.recreated


def test_analyzer_change_recreates_index(models, tmp_path, user):
    user_index(models, tmp_path, ["username"]).add(user)

    search_index = user_index(
        models,
        tmp_path,
        ["username"],
        analyzer=StemmingAnalyzer(),
    )

    assert search_index.recreated
    assert search_index.open().doc_count() == 0

    reopened = user_index(
        models,
        tmp_path,
        ["username"],
        analyzer=StemmingAnalyzer(),
    )

    assert not reopened.recreated


def test_boosts_do_not_recreate_index(models, tmp_path, user):
    user_index(models, tmp_path, ["username"]).add(user)

    search_index = user_index(
        models,
        tmp_path,
        ["username"],
        field_boosts={"username": 2.0},
    )

    assert not search_index.recreated
    assert len(search_index.search("steve")) == 1


def test_rebuild_replaces_in_one_commit(models, tmp_path, user):
    User = models["User"]
    search_index = user_index(models, tmp_path, ["username"])
    search_index.add(user)
    generation = search_index.open().latest_generation()

    User.create(username="Alice", email="alice@example.com")
    assert search_index.rebuild() == 2

    assert search_index.open().latest_generation() == generation + 1
    assert len(search_index.search("alice")) == 1


def test_failed_replace_keeps_old_index(models, tmp_path, user):
    search_index = user_index(models, tmp_path, ["username"])
    search_index.add(user)

    with pytest.raises(TypeError):
        search_index.replace_all([user, "not a user"])

    assert len(search_index.search("steve")) == 1


def test_replace_all_drops_old_documents(models, tmp_path, user):
    User = models["User"]
    search_index = user_index(models, tmp_path, ["username"])
    search_index.add(user)
    alice = User.create(username="Alice", email="alice@example.com")

    assert search_index.replace_all([alice]) == 1

    assert search_index.search("steve") == []
    assert len(search_index.search("alice")) == 1


def test_document_for(models, tmp_path, user):
    search_index = user_index(models, tmp_path, ["username", "email"])

    assert search_index.document_for(user) == {
        "pk": str(user.id),
        "username": "Steve",
        "email": "steve@example.com",
        "content": "Steve steve@example.com",
    }


def test_private_names_still_work(models, tmp_path, user):
    """
    Applications written against 0.0.2 call these
    """
    search_index = user_index(models, tmp_path, ["username"])

    assert search_index._document_for_object(user) == search_index.document_for(user)
    assert search_index._schema() == search_index.schema()
    assert search_index._open().doc_count() == 0
