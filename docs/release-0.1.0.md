# Release 0.1.0 Notes

* `analyzer` on `register` and `SearchIndex`: the Whoosh analyzer for every text field, e.g. `StemmingAnalyzer()`. The default is still Whoosh's `StandardAnalyzer`.
* `field_boosts` on `register` and `SearchIndex`: weights for matches in some fields when a string query is parsed. Boosted fields are searched along with `content`.
* An index whose fields, stored fields or analyzer changed is created again, empty, and `SearchIndex.recreated` is `True`. Before, writing to it failed.
* `rebuild()` replaces the index in one commit, so a search never sees it half rebuilt, and a failed rebuild leaves the old index. New `SearchIndex.replace_all(objects)` does this for any records.
* Public `SearchIndex.open()`, `schema()` and `document_for(record)`. The old `_open()`, `_schema()` and `_document_for_object()` still work.
