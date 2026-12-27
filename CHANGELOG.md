# Changelog

## 0.2.0

Added (all read-only toward Agile):

- `agile_where_used`: direct parents or all levels up to top-level products,
  with description, revision, lifecycle, quantity, find number, RefDes (from
  the parent's BOM), and BOM path. Loops are flagged, duplicate rows removed,
  and depth/item limits are reported through `complete` and `stopped_reason`.
- `agile_bom`: single-level or multi-level BOM with quantity, RefDes,
  revision, and BOM path.
- `agile_search`: by partial number, description, or manufacturer part
  number (`contains` or `starts_with`), with Agile row-cap detection.
- `agile_attachments_list` and `agile_attachments_download`: list files and
  save only selected ones. Without a folder, files go to `AGILE_DOWNLOAD_DIR`
  or `%USERPROFILE%\Downloads\Agile` (created if missing); a named folder
  must be absolute and exist. Existing files are
  never replaced without `overwrite=true`; names are sanitized, the size is
  limited by `AGILE_DOWNLOAD_MAX_MB` (default 300), and files are never opened.
  The HTTP server also offers the download tool; it saves files on the
  server host, not on the client.
- Paging (`offset`, `limit`, `total`, `truncated`, `next_offset`) on all lists.
- Error codes at the start of every tool error: `NOT_FOUND`,
  `PERMISSION_DENIED`, `NOT_SIGNED_IN`, `UNREACHABLE`, `TIMEOUT`,
  `CONFIG_ERROR`, `INVALID_ARGUMENT`, `AGILE_ERROR`.
- New optional settings: `AGILE_DOWNLOAD_DIR`, `AGILE_DOWNLOAD_MAX_MB`, `AGILE_SEARCH_RESULT_CAP`.

Changed:

- `agile_part_info` has the same arguments and result. Its error text now
  starts with the error code, and its request timeout is 60 seconds.
- The `agile-core` skill explains which tool to use and how to report partial
  results and errors.

## 0.1.0

- `agile_part_info`: part fields and manufacturer rows.
- Windows installer, portable Claude Desktop pack, and loopback HTTP server.
