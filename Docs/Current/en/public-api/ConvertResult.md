# chronaxis.ConvertResult

Import this object from `chronaxis`. This page lists its direct public members and necessary construction/context protocols. See the [module reference](../../reference/chronaxis.can_convert.md) for internal implementation (Chinese implementation reference).

Return to the [public API index](../api.md). Linked parameter types lead to their definitions. Check required fields, defaults, return values, and exceptions before use.

## Members

- [`ConvertResult`](#api-ConvertResult)

<a id="api-ConvertResult"></a>
## `ConvertResult`

The result of one conversion, returned by [convert_can_files](convert_can_files.md#api-convert_can_files). You normally read it rather than construct it.

```python
ConvertResult(files: tuple[pathlib.Path, ...], record: pathlib.Path, file_merge: str, notes: tuple[str, ...], details: dict, html_report: 'Path | None' = None) -> None
```

### Properties and data fields

| Name | Type | Required | Default | Purpose, choices, and effect |
|---|---|---|---|---|
|`files`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), ...]|Yes|No default|Frame files written into the result folder (absolute paths), by range and source file order; the conversion record is not included.|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|Yes|No default|Absolute path of the text conversion record `conversion_record_<time suffix>.txt` (written for people).|
|`file_merge`|str|Yes|No default|How the files were joined in time: `strict_validation`, `merge_by_time` or `move_to_follow` (`merge_by_time` when not given).|
|`notes`|tuple[str, ...]|Yes|No default|Notes and warnings: ASC volume alignment, why files were read in order when `file_merge` was not given, how far `move_to_follow` moved each file (these are the same as `file_merge_notes` of `chronaxis run`), notes about overlapping files by channel, and channel mappings that were not used; empty when there is nothing to note.|
|`details`|dict|Yes|No default|The content of the conversion record for programs, with times as integer nanoseconds: `kind`, `created`, `device_label`, `inputs`, `files` (source files), `output`, `format`, `split`, `file_merge`, `file_merge_notes`, `ranges`, optional `filter`, optional `channel_map` (items `file` and `map`) and `time_shift` (items `file` and `shift_ns`), and `outputs` (per output file: `file`, `range`, `sources`, `frames`, `first_ns`, `last_ns`, `date_line_ns`, `time_basis`). The text record is formatted from it; `--json` prints it as `details`.|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|No|None|Absolute path of the HTML report conversion_report_<time>.html, with the same time suffix as the conversion record; None when no report was written.|

## Source locations

- [`src/chronaxis/can_convert.py:67`](../../../../src/chronaxis/can_convert.py#L67) — line number in the Chronaxis 0.7.0 source.
