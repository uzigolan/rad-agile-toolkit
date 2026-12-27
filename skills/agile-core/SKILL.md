---
name: agile-core
description: Read-only Oracle Agile PLM lookups - part details and manufacturers, where-used, BOM, item search, and attachments (list and download selected files).
version: 0.2.0
---

All tools only read Agile. They use the signed-in user's own Agile
privileges. Never ask for credentials in chat or pass them as tool arguments.

## Choose the tool

| The user wants | Tool |
| --- | --- |
| Description, lifecycle, manufacturers/MPNs of a known part number | `agile_part_info` |
| A part number from a partial number, description words, or an MPN | `agile_search` (`field` = `number`, `description` or `mpn`) |
| Which assemblies or products use a part | `agile_where_used` (`levels="direct"`; `"all"` up to top-level products) |
| What is inside an assembly | `agile_bom` (`levels="single"` or `"multi"`) |
| Which files are attached to an item | `agile_attachments_list` |
| Save selected attachments locally | `agile_attachments_download` |

When the user gives an MPN or a vague name, run `agile_search` first and
confirm the Agile number before calling the other tools.

## Results

- Lists are paged: `total`, `returned`, `truncated` and `next_offset`. When
  `truncated` is true, say so and give `total`; fetch more with `offset`.
- `agile_search` returns `total: null` with `agile_limit_reached: true` when
  Agile stopped at its row cap. The real total is unknown; ask the user to
  narrow the text.
- `agile_where_used` and `agile_bom` return `bom_path` (top-down) and flag
  `loop` rows. When `complete` is false, report `stopped_reason` (`max_depth`
  or `max_nodes`) and any `warnings` (branches that could not be read); the
  list is then partial. Raise `max_depth`/`max_items` only if the user asks.
- In where-used, RefDes comes from the parent's current BOM; `ref_des: null`
  means unknown (see `warnings`), `""` means Agile has no RefDes.
- A blank lifecycle means Agile returned no value, not active or obsolete.

## Errors

Tool errors start with a code. Report it; never present a failure as "no
results": `NOT_FOUND`, `PERMISSION_DENIED`, `NOT_SIGNED_IN`, `UNREACHABLE`,
`TIMEOUT`, `CONFIG_ERROR`, `INVALID_ARGUMENT`, `AGILE_ERROR`.

## Downloads

1. List with `agile_attachments_list` and let the user choose files.
2. If the user names a folder, pass it as `folder` (absolute, existing).
   Otherwise leave `folder` empty: files go to the default folder
   (`AGILE_DOWNLOAD_DIR`, else `Downloads\Agile` in the user's profile). Do
   not ask for a folder.
3. Call `agile_attachments_download` with the chosen `row_ids` (or exact
   `file_names`). Files with status `exists` were not replaced: ask the user
   before repeating with `overwrite=true`.
4. Never open or run downloaded files. Report `path`, `bytes` and `sha256`.

Files larger than `AGILE_DOWNLOAD_MAX_MB` (default 300) are refused. With
the remote HTTP server, the folder and saved files are on the server host,
not the user's computer; say so when reporting the result.
