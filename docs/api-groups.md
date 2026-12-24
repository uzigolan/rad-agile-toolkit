# Agile API groups

| Group | SOAP service | Operation | MCP use |
| --- | --- | --- | --- |
| Parts | `BusinessObject` | `getObject` | Look up a `Part` by number |
| Tables | `Table` | `loadTable` | Read the returned part class's `Manufacturers` table |

Both operations were confirmed in the instance's published WSDLs. The server
uses SOAP 1.1 and WS-Security UsernameToken over verified HTTPS. The deployed
authentication policy and live data mappings still need to be confirmed by an
authenticated lookup. See the [Oracle Agile PLM 9.3.6 Web Services Guide](https://docs.oracle.com/cd/E83928_04/otn/pdf/integration/agabd.pdf).

`agile_part_info` returns an object with `fields` (`Description`, `Footprint`,
`Symbol1`, `Lifecycle Phase`) and `manufacturers` (each with `mfr`, `mpn`, and
`lifecycle`). Manufacturer lifecycle is read from the Manufacturers table
when present. A returned table with zero rows produces `[]`; an absent or
unreadable table is an error. Fields not returned by Agile are empty strings.
The default custom attribute names are `footprint` and `symbol1`. Set
`AGILE_FOOTPRINT_ATTRIBUTE` and `AGILE_SYMBOL1_ATTRIBUTE` to the verified
attribute API names or base IDs for the part class if different.
