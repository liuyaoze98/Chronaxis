# chronaxis.DecodeResult

Import this object from `chronaxis`. This page lists its direct public members and necessary construction/context protocols. See the [module reference](../../reference/chronaxis.can_decode.md) for internal implementation (Chinese implementation reference).

Return to the [public API index](../api.md). Linked parameter types lead to their definitions. Check required fields, defaults, return values, and exceptions before use.

## Members

- [`DecodeResult`](#api-DecodeResult)

<a id="api-DecodeResult"></a>
## `DecodeResult`

The result of one decoded export, returned by [decode_can_files](decode_can_files.md#api-decode_can_files). You normally read it rather than construct it.

```python
DecodeResult(tables: tuple, signals: 'Path | None', record: pathlib.Path, details: dict, html_report: 'Path | None' = None) -> None
```

### Properties and data fields

| Name | Type | Required | Default | Purpose, choices, and effect |
|---|---|---|---|---|
|`tables`|tuple|Yes|No default|The written value files as absolute paths, sorted by file name: one NAME.csv unless the Excel limits made the table split, or one NAME.mf4.|
|`signals`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|Yes|No default|Absolute path of NAME_signals.csv: one row per signal with its unit, factor, offset, range, value table, value count and file. None when MF4 was written.|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|Yes|No default|Absolute path of the record decode_record_<time>.txt, the text for people.|
|`details`|dict|Yes|No default|The record as a dictionary for programs: inputs, output files with their rows, columns, bytes and time span (groups and records for MF4), the frame counts (read, decoded, not in the DBC, on a channel without a DBC, shorter than the DBC, multiplexer page not in the DBC and so on) and the temporary space used; times in integer nanoseconds.|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|No|None|Absolute path of the HTML report decode_report_<time>.html, with the same time suffix as the record; None when no report was written.|

## Source locations

- [`src/chronaxis/can_decode.py:57`](../../../../src/chronaxis/can_decode.py#L57) — line number in the Chronaxis 0.7.0 source.
