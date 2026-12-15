from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence, Type

from peewee import Model
from whoosh import index
from whoosh.analysis import Analyzer
from whoosh.fields import ID, TEXT, Schema
from whoosh.qparser import MultifieldParser
from whoosh.query import Query, Every

from .results import SearchResult


class SearchIndex:
    """
    A Whoosh index associated with a single Peewee model.

    Example:

        articles = SearchIndex(
            Article,
            "./indexes/articles",
            fields=["title", "body"],
        )

    The index is completely independent from Peewee's query system.

    `analyzer` is the Whoosh analyzer for every text field, Whoosh's
    StandardAnalyzer when it is None. A StemmingAnalyzer, for example,
    lets "escalate" match "escalation".

    `field_boosts` weights matches in some fields above others, e.g.
    {"title": 2.0}, when a string query is parsed. A boosted field is
    searched along with the combined `content` field.

    When the index on disk was built with different fields or analyzer,
    it is created again, empty, and `recreated` is True: an index with
    the old schema can't take the new documents. Rebuild it to fill it.
    Creating an index is not safe in two processes at once, so an
    application with several workers should construct its indexes under
    a lock.
    """

    def __init__(
        self,
        model: Type[Model],
        index_dir: str | Path,
        fields: Sequence[str],
        *,
        index_name: str | None = None,
        stored_fields: Sequence[str] | None = None,
        analyzer: Analyzer | None = None,
        field_boosts: Mapping[str, float] | None = None,
    ):
        if not issubclass(model, Model):
            raise TypeError(
                "model must be a Peewee Model"
            )

        if not fields:
            raise ValueError(
                "At least one searchable field is required"
            )

        self.model = model
        self.index_dir = Path(index_dir)
        self.fields = tuple(fields)
        self.index_name = index_name or model.__name__.lower()
        self.stored_fields = tuple(
            stored_fields or ()
        )
        self.analyzer = analyzer
        self.field_boosts = dict(
            field_boosts or {}
        )
        self.recreated = False

        self.index_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._validate_fields()
        self._ensure_index()

    # ------------------------------------------------------------------
    # Index setup
    # ------------------------------------------------------------------

    def _validate_fields(self) -> None:
        """
        Validate that all configured fields exist on the Peewee model.
        """

        for field_name in self.fields:
            if not hasattr(self.model, field_name):
                raise ValueError(
                    f"{self.model.__name__} has no field "
                    f"'{field_name}'"
                )

        for field_name in self.field_boosts:
            if (
                field_name != "content"
                and field_name not in self.fields
            ):
                raise ValueError(
                    "Cannot boost a field that is not "
                    f"indexed: '{field_name}'"
                )

    def schema(self) -> Schema:
        """
        Build the Whoosh schema for the configured fields.
        """

        schema_fields = {
            "pk": ID(
                stored=True,
                unique=True,
            ),
            "content": TEXT(
                stored=False,
                analyzer=self.analyzer,
            ),
        }

        for field_name in self.fields:
            schema_fields[field_name] = TEXT(
                stored=field_name in self.stored_fields,
                analyzer=self.analyzer,
            )

        return Schema(**schema_fields)

    def _schema(self) -> Schema:
        # Kept for applications written against 0.0.2
        return self.schema()

    def _ensure_index(self) -> None:
        """
        Create the Whoosh index if it does not exist, or again if it
        was built with a different schema.
        """

        schema = self.schema()

        if index.exists_in(
            str(self.index_dir)
        ):
            if self._schema_matches(
                self.open().schema,
                schema,
            ):
                return

            self.recreated = True

        index.create_in(
            str(self.index_dir),
            schema,
        )

    @staticmethod
    def _schema_matches(
        existing: Schema,
        expected: Schema,
    ) -> bool:
        """
        Whether an index's schema has the expected fields and analyzers.

        Whoosh's own schema comparison ignores the analyzers.
        """

        if set(existing.names()) != set(
            expected.names()
        ):
            return False

        for name in expected.names():
            old = existing[name]
            new = expected[name]

            if old != new:
                return False

            if getattr(
                old,
                "analyzer",
                None,
            ) != getattr(
                new,
                "analyzer",
                None,
            ):
                return False

        return True

    def open(self):
        """
        Open the Whoosh index.
        """

        return index.open_dir(
            str(self.index_dir)
        )

    def _open(self):
        # Kept for applications written against 0.0.2
        return self.open()

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def _value_for_field(
        self,
        obj: Model,
        field_name: str,
    ) -> str:
        """
        Convert a model field to a searchable string.
        """

        value = getattr(
            obj,
            field_name,
            "",
        )

        if value is None:
            return ""

        return str(value)

    def document_for(
        self,
        obj: Model,
    ) -> dict[str, Any]:
        """
        Convert a Peewee model instance into the Whoosh document that
        is indexed for it.
        """

        primary_key = self.model._meta.primary_key

        if primary_key is None:
            raise ValueError(
                f"{self.model.__name__} does not have "
                "a primary key"
            )

        pk = getattr(
            obj,
            primary_key.name,
        )

        if pk is None:
            raise ValueError(
                "Cannot index a model instance without "
                "a primary key"
            )

        document = {
            "pk": str(pk),
        }

        content = []

        for field_name in self.fields:
            value = self._value_for_field(
                obj,
                field_name,
            )

            document[field_name] = value

            if value:
                content.append(value)

        document["content"] = " ".join(content)

        return document

    def _document_for_object(
        self,
        obj: Model,
    ) -> dict[str, Any]:
        # Kept for applications written against 0.0.2
        return self.document_for(obj)

    def _check_type(
        self,
        obj: Model,
    ) -> None:
        if not isinstance(
            obj,
            self.model,
        ):
            raise TypeError(
                f"Expected {self.model.__name__}, "
                f"got {type(obj).__name__}"
            )

    # ------------------------------------------------------------------
    # Primary key conversion
    # ------------------------------------------------------------------

    def _convert_primary_key(
        self,
        value: str,
    ) -> Any:
        """
        Convert a Whoosh string primary key back into the Peewee
        primary key's Python representation.
        """

        primary_key = self.model._meta.primary_key

        try:
            return primary_key.python_value(value)
        except (
            AttributeError,
            TypeError,
            ValueError,
        ):
            return value

    # ------------------------------------------------------------------
    # Indexing
    # ------------------------------------------------------------------

    def add(
        self,
        obj: Model,
    ) -> None:
        """
        Add or replace a model instance in the index.
        """

        self._check_type(obj)

        document = self.document_for(
            obj
        )

        ix = self.open()

        with ix.writer() as writer:
            writer.update_document(
                **document
            )

    def add_many(
        self,
        objects: Iterable[Model],
    ) -> int:
        """
        Add or replace multiple model instances.

        Returns the number of indexed objects.
        """

        ix = self.open()
        count = 0

        with ix.writer() as writer:
            for obj in objects:
                self._check_type(obj)

                writer.update_document(
                    **self.document_for(obj)
                )

                count += 1

        return count

    def delete(
        self,
        obj_or_pk: Any,
    ) -> None:
        """
        Delete an object from the index.

        Accepts either a Peewee model instance or a primary key.
        """

        if isinstance(
            obj_or_pk,
            self.model,
        ):
            primary_key = self.model._meta.primary_key

            pk = getattr(
                obj_or_pk,
                primary_key.name,
            )
        else:
            pk = obj_or_pk

        ix = self.open()

        with ix.writer() as writer:
            writer.delete_by_term(
                "pk",
                str(pk),
            )

    def clear(self) -> None:
        """
        Remove every document from the index.
        """

        ix = self.open()

        with ix.writer() as writer:
            writer.delete_by_query(
                Every(),
            )

    def replace_all(
        self,
        objects: Iterable[Model],
    ) -> int:
        """
        Replace the whole index with the given model instances.

        The old documents are removed and the new ones added in one
        commit, so a search never sees the index half rebuilt. If an
        object fails, nothing is changed.

        Returns the number of indexed objects.
        """

        ix = self.open()
        count = 0

        with ix.writer() as writer:
            writer.delete_by_query(
                Every(),
            )

            for obj in objects:
                self._check_type(obj)

                writer.add_document(
                    **self.document_for(obj)
                )

                count += 1

        return count

    def rebuild(
        self,
        query=None,
    ) -> int:
        """
        Rebuild the complete index from the Peewee model.

        An optional Peewee query can be supplied to restrict which
        objects are indexed.

        Example:

            articles.rebuild(
                Article
                .select()
                .where(
                    Article.published == True
                )
            )
        """

        if query is None:
            query = self.model.select()

        return self.replace_all(query)

    # ------------------------------------------------------------------
    # Searching
    # ------------------------------------------------------------------

    def _build_query(
        self,
        searcher,
        query: str | Query,
        fields: Sequence[str] | None = None,
    ):
        """
        Convert a string query into a Whoosh query object.
        """

        if isinstance(
            query,
            Query,
        ):
            return query

        if fields is None:
            fields = (
                "content",
                *(
                    name
                    for name in self.field_boosts
                    if name != "content"
                ),
            )

        parser = MultifieldParser(
            tuple(fields),
            schema=searcher.schema,
            fieldboosts=self.field_boosts,
        )

        return parser.parse(query)

    def search(
        self,
        query: str | Query,
        *,
        limit: int = 20,
        fields: Sequence[str] | None = None,
        offset: int = 0,
    ) -> list[SearchResult]:
        """
        Search this model's Whoosh index.
        """

        ix = self.open()

        with ix.searcher() as searcher:
            parsed_query = self._build_query(
                searcher,
                query,
                fields,
            )

            hits = searcher.search(
                parsed_query,
                limit=limit + offset,
            )

            results = []

            for hit in hits[offset:]:
                pk = self._convert_primary_key(
                    hit["pk"]
                )

                results.append(
                    SearchResult(
                        model=self.model,
                        pk=pk,
                        score=hit.score,
                        stored_fields=dict(hit),
                        index_name=self.index_name,
                    )
                )

            return results

    def search_objects(
        self,
        query: str | Query,
        *,
        limit: int = 20,
        fields: Sequence[str] | None = None,
    ) -> list[Model]:
        """
        Search and return the corresponding Peewee objects.
        """

        results = self.search(
            query,
            limit=limit,
            fields=fields,
        )

        objects = []

        for result in results:
            obj = result.get_object()

            if obj is not None:
                objects.append(obj)

        return objects
