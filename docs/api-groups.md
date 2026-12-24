# Agile API groups

All calls are SOAP 1.1 to `AGILE_API_URL/<Service>` with HTTP Basic plus a
WS-Security UsernameToken, redirects disabled. Only read operations are used:
no create, update, delete, check-out, or workflow calls. Operations were
confirmed against the Agile 9.3.6 instance's published WSDLs and live reads.
See the [Oracle Agile PLM 9.3.6 Web Services Guide](https://docs.oracle.com/cd/E83928_04/otn/pdf/integration/agabd.pdf).

| Tool | SOAP service | Operation | Request |
| --- | --- | --- | --- |
| `agile_part_info` | `BusinessObject`, `Table` | `getObject`, `loadTable` | Class `Parts`, then the returned class's `Manufacturers` table |
| `agile_where_used` | `Table` | `loadTable` | Class `Items`, table `WhereUsed` per item (walked level by level), plus `BOM` (level 0) of each parent for RefDes |
| `agile_bom` | `Table` | `loadTable` | Class `Items`, table `BOM`, `level` 0 (single) or N (multi, server-side) |
| `agile_search` | `Search` | `advancedSearch` | Class `Items`, criteria `<attribute> contains %0` or `starts with %0` with the text as parameter `%0` |
| `agile_attachments_list` | `Table` | `loadTable` | Class `Items`, table `Attachments` |
| `agile_attachments_download` | `Attachment` | `getFileAttachment` | `downloadUrl=true` for one `rowId`, then a streamed GET of the returned file-manager link |

## Mappings

- `agile_part_info` returns `fields` (`Description`, `Footprint`, `Symbol1`,
  `Lifecycle Phase`) and `manufacturers` (`mfr`, `mpn`, `lifecycle`). A
  returned table with zero rows gives `[]`; an absent table is an error.
  Fields not returned by Agile are empty strings. Set
  `AGILE_FOOTPRINT_ATTRIBUTE` and `AGILE_SYMBOL1_ATTRIBUTE` to the verified
  attribute API names or base IDs if they are not `footprint` and `symbol1`.
- WhereUsed rows: `itemNumber`, `description`, `itemRev`, `qty`, `findNum`,
  `itemLifecyclePhase`, `itemType`. `WhereUsed` does not accept `level`
  (Agile error 60086), so multi-level where-used is walked by the server
  with up to 6 concurrent reads, a visited set, and depth/item limits.
- BOM rows: `itemNumber`, `itemDescription`, `itemRev` (revision followed by
  any pending change number; only the revision is returned), `qty`, `findNum`,
  `refDes`, and `additionalRowInfo` (`level`, `parent`).
- Search criteria attributes: `[Title Block.Number]`,
  `[Title Block.Description]`, `[Manufacturers.Mfr. Part Number]`. Agile
  returns no total; a result of `AGILE_SEARCH_RESULT_CAP` rows (default 1999,
  the cap observed on this instance) is reported as `agile_limit_reached`.
- Attachments rows: `filename` (selection value; the selection id is the file
  id), `fileDescription`, `fileType`, `fileSize`, `folderVersion` (reported as
  `revision`), `folderNumber`, `modifiedDate`, `isCheckedOut`.
- The download link is a reusable ticket that needs no credentials. It is
  never logged or returned, and it is only followed when it points to the
  configured Agile host with the same or HTTPS scheme.

## Error codes

| Code | Cause |
| --- | --- |
| `NOT_FOUND` | Agile `WS_5` or an "object not found" failure |
| `PERMISSION_DENIED` | HTTP 403 or an Agile failure about missing privileges |
| `NOT_SIGNED_IN` | Missing credentials, HTTP 401, or a login redirect |
| `UNREACHABLE` | Connection failure or HTTP 502/503/504 |
| `TIMEOUT` | No answer within the request timeout |
| `CONFIG_ERROR` | Invalid `AGILE_API_URL` or numeric setting |
| `INVALID_ARGUMENT` | Bad tool input, download folder, or a file over the size limit |
| `AGILE_ERROR` | Any other Agile failure (Agile exception ids are included) |

Agile's own failure messages are used only to classify errors and are not
passed to the client.
