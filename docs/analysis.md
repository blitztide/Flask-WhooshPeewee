# Analyzers and Boosts

## Analyzers

Whoosh turns text into words with an analyzer, both when it indexes a document and when it parses a query. By default every text field uses Whoosh's `StandardAnalyzer`, which lower-cases words, so search ignores case, and drops common words such as "the" and "and".

Pass `analyzer` to `register` (or `SearchIndex`) to use another one for every text field of that index. A `StemmingAnalyzer` reduces words to their stem, so "escalate" matches "escalation":

```python
from whoosh.analysis import StemmingAnalyzer

search.register(
    Article,
    fields=[
        "title",
        "body",
    ],
    analyzer=StemmingAnalyzer(),
)
```

If you build Whoosh query objects yourself rather than passing a string, run your words through the same analyzer, or they won't match the indexed terms.

## Field Boosts

A string query searches the combined `content` field, which joins all of a record's indexed fields. `field_boosts` makes a match in some fields count for more. Boosted fields are searched along with `content`:

```python
search.register(
    Article,
    fields=[
        "title",
        "body",
    ],
    field_boosts={
        "title": 3.0,
    },
)
```

Here an article with "linux" in its title ranks above one that mentions Linux a few times in its body. Boosts are applied when a query is parsed, so changing them doesn't need a rebuild.

## Changing the Schema

An index is built with the fields and analyzer it was registered with. When you register it with different fields, stored fields or another analyzer, the index on disk can't take the new documents, so it is created again, empty, and the index's `recreated` attribute is `True`. Rebuild it to fill it:

```python
articles = search.register(Article, fields=["title", "body", "summary"])

if articles.recreated:
    articles.rebuild()
```

or run `flask whoosh rebuild`. Creating an index is not safe in two processes at once, so when several workers start together (Gunicorn, for example), register the indexes under a lock, such as `fcntl.flock` on a file in the index root.
