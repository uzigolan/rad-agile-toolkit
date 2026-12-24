import re
from collections.abc import Callable
from xml.etree.ElementTree import Element, ParseError, SubElement, tostring

import httpx
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from typing_extensions import TypedDict

from .runtime import AgileAPIError, AgileSettings

SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
BUSINESS = "http://xmlns.oracle.com/AgileObjects/Core/Business/V1"
TABLE = "http://xmlns.oracle.com/AgileObjects/Core/Table/V1"
SEARCH = "http://xmlns.oracle.com/AgileObjects/Core/Search/V1"
ATTACHMENT = "http://xmlns.oracle.com/AgileObjects/Core/Attachment/V1"
WSSE = (
    "http://docs.oasis-open.org/wss/2004/01/"
    "oasis-200401-wss-wssecurity-secext-1.0.xsd"
)
PASSWORD_TEXT = (
    "http://docs.oasis-open.org/wss/2004/01/"
    "oasis-200401-wss-username-token-profile-1.0#PasswordText"
)
NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


class Manufacturer(TypedDict):
    mfr: str
    mpn: str
    lifecycle: str


class PartInfo(TypedDict):
    fields: dict[str, str]
    manufacturers: list[Manufacturer]


class StructureRow(TypedDict):
    number: str
    description: str
    revision: str
    lifecycle: str | None
    item_type: str
    quantity: int | float | None
    find_number: str
    ref_des: str | None
    level: int
    parent: str


class SearchRow(TypedDict):
    number: str
    description: str
    revision: str
    lifecycle: str
    item_type: str


class AttachmentRow(TypedDict):
    row_id: str
    file_id: str
    name: str
    description: str
    file_type: str
    size_bytes: int | None
    revision: str
    folder_number: str
    modified_date: str
    checked_out: bool


def _value(row: Element, *attributes: str) -> str:
    for attribute in attributes:
        for cell in row:
            if cell.tag.rsplit("}", 1)[-1].casefold() != attribute.casefold() and (
                cell.get("attributeId") != attribute
            ):
                continue
            if cell.get(NIL) in ("true", "1"):
                continue
            value = (
                cell.findtext("selection/value")
                or cell.findtext("selection/objectIdentifier")
                or cell.text
                or ""
            ).strip()
            if value:
                return value
    return ""


def _cell(row: Element, name: str) -> str:
    return _value(row, name)


def _revision(text: str) -> str:
    # BOM rows report "<rev>  <pending change number>"; keep the revision only.
    return text.split()[0] if text.split() else ""


def _number(text: str) -> int | float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return int(value) if value.is_integer() else value


def _int(text: str) -> int | None:
    try:
        return int(text)
    except ValueError:
        return None


_PERMISSION_WORDS = ("privilege", "permission", "not authorized", "unauthorized", "access denied", "no access")


class AgileClient:
    def __init__(self, settings: AgileSettings, http: httpx.Client):
        self.settings = settings
        self.http = http

    def _call(
        self, service: str, namespace: str, operation: str, build: Callable[[Element], None],
    ) -> Element:
        envelope = Element(f"{{{SOAP}}}Envelope")
        header = SubElement(envelope, f"{{{SOAP}}}Header")
        security = SubElement(header, f"{{{WSSE}}}Security")
        token = SubElement(security, f"{{{WSSE}}}UsernameToken")
        SubElement(token, f"{{{WSSE}}}Username").text = self.settings.username
        SubElement(token, f"{{{WSSE}}}Password", Type=PASSWORD_TEXT).text = self.settings.password
        body = SubElement(envelope, f"{{{SOAP}}}Body")
        action = SubElement(body, f"{{{namespace}}}{operation}")
        build(SubElement(action, "request"))
        url = self.settings.api_url.copy_with(path=f"{self.settings.api_url.path}/{service}")
        try:
            response = self.http.post(
                url,
                content=tostring(envelope, encoding="utf-8", xml_declaration=True),
                headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": '""'},
                # Agile 9.3 web services authenticate with HTTP Basic, not only WS-Security.
                auth=httpx.BasicAuth(self.settings.username, self.settings.password),
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            raise AgileAPIError(f"Agile {operation} timed out.", "TIMEOUT") from None
        except httpx.RequestError:
            raise AgileAPIError(f"Could not reach the Agile {service} SOAP endpoint.", "UNREACHABLE") from None
        if response.status_code == 401:
            raise AgileAPIError(
                f"Agile rejected the sign-in for {operation}; check AGILE_USERNAME and AGILE_PASSWORD.",
                "NOT_SIGNED_IN",
            )
        if response.status_code == 403:
            raise AgileAPIError(f"Agile denied access to {operation} for this user.", "PERMISSION_DENIED")
        if response.is_redirect:
            raise AgileAPIError(
                f"Agile {operation} returned a redirect (HTTP {response.status_code}); check the SOAP URL.",
                "NOT_SIGNED_IN",
            )
        if response.status_code in (502, 503, 504):
            raise AgileAPIError(f"Agile {operation} is unavailable (HTTP {response.status_code}).", "UNREACHABLE")
        try:
            doc = fromstring(response.content, forbid_dtd=True)
        except (ParseError, DefusedXmlException):
            raise AgileAPIError(
                f"Agile {operation} returned invalid SOAP XML (HTTP {response.status_code})."
            ) from None
        if doc.find(f"{{{SOAP}}}Body/{{{SOAP}}}Fault") is not None:
            raise AgileAPIError(f"Agile {operation} returned a SOAP fault (HTTP {response.status_code}).")
        if not response.is_success:
            raise AgileAPIError(f"Agile {operation} returned HTTP {response.status_code}.")
        result = doc.find(f"{{{SOAP}}}Body/{{{namespace}}}{operation}Response/response")
        if result is None:
            raise AgileAPIError(f"Agile {operation} returned an unexpected SOAP response.")
        if result.findtext("statusCode") != "SUCCESS":
            raise self._failure(operation, result)
        return result

    @staticmethod
    def _failure(operation: str, result: Element) -> AgileAPIError:
        codes = [
            node.text for node in result.iter("exceptionId")
            if node.text and re.fullmatch(r"(WS_)?\d+", node.text)
        ]
        # Agile messages can echo server details, so they only classify the error.
        messages = " ".join(node.text or "" for node in result.iter("message")).casefold()
        suffix = f" ({', '.join(codes)})" if codes else ""
        if "WS_5" in codes or "not found" in messages:
            if operation == "getObject":
                return AgileAPIError("Agile part was not found.", "NOT_FOUND")
            return AgileAPIError(f"Agile item was not found{suffix}.", "NOT_FOUND")
        if any(word in messages for word in _PERMISSION_WORDS):
            return AgileAPIError(
                f"Agile {operation} was refused: this user lacks the needed Agile privilege{suffix}.",
                "PERMISSION_DENIED",
            )
        return AgileAPIError(f"Agile {operation} did not succeed{suffix}.")

    def _request(
        self, service: str, namespace: str, operation: str, request_key: str,
        fields: dict[str, str],
    ) -> Element:
        def build(request: Element) -> None:
            entry = SubElement(request, request_key)
            for key, value in fields.items():
                SubElement(entry, key).text = value

        return self._call(service, namespace, operation, build)

    def load_table(self, number: str, table: str, level: int | None = None) -> list[Element]:
        fields = {"classIdentifier": "Items", "objectNumber": number, "tableIdentifier": table}
        if level is not None:
            fields["level"] = str(level)
        response = self._request("Table", TABLE, "loadTable", "tableRequest", fields)
        contents = response.find("tableContents")
        if contents is None:
            raise AgileAPIError(f"Agile loadTable did not return the {table} table.")
        return contents.findall("row")

    def where_used_rows(self, number: str) -> list[StructureRow]:
        return [{
            "number": _cell(row, "itemNumber"),
            "description": _cell(row, "description"),
            "revision": _revision(_cell(row, "itemRev")),
            "lifecycle": _cell(row, "itemLifecyclePhase"),
            "item_type": _cell(row, "itemType") or row.findtext("objectReferentId/className") or "",
            "quantity": _number(_cell(row, "qty")),
            "find_number": _cell(row, "findNum"),
            "ref_des": None,
            "level": 1,
            "parent": number,
        } for row in self.load_table(number, "WhereUsed")]

    def bom_rows(self, number: str, depth: int = 1) -> list[StructureRow]:
        rows = self.load_table(number, "BOM", 0 if depth <= 1 else depth)
        return [{
            "number": _cell(row, "itemNumber"),
            "description": _cell(row, "itemDescription"),
            "revision": _revision(_cell(row, "itemRev")),
            "lifecycle": None,
            "item_type": row.findtext("objectReferentId/className") or "",
            "quantity": _number(_cell(row, "qty")),
            "find_number": _cell(row, "findNum"),
            "ref_des": _cell(row, "refDes"),
            "level": _int(row.findtext("additionalRowInfo/level") or "") or 1,
            "parent": row.findtext("additionalRowInfo/parent/objectName") or number,
        } for row in rows]

    def search(self, criteria: str, value: str) -> list[SearchRow]:
        def build(request: Element) -> None:
            SubElement(request, "classIdentifier").text = "Items"
            SubElement(request, "criteria").text = criteria
            SubElement(SubElement(request, "params"), "parameter").text = value
            SubElement(request, "caseSensitive").text = "false"

        response = self._call("Search", SEARCH, "advancedSearch", build)
        table = response.find("table")
        if table is None:
            raise AgileAPIError("Agile advancedSearch did not return a result table.")
        return [{
            "number": _cell(row, "number"),
            "description": _cell(row, "description"),
            "revision": _cell(row, "rev"),
            "lifecycle": _cell(row, "lifecyclePhase"),
            "item_type": _cell(row, "itemType") or row.findtext("objectReferentId/className") or "",
        } for row in table.findall("row")]

    def attachments(self, number: str) -> list[AttachmentRow]:
        result: list[AttachmentRow] = []
        for row in self.load_table(number, "Attachments"):
            filename = next((cell for cell in row if cell.tag.rsplit("}", 1)[-1] == "filename"), None)
            result.append({
                "row_id": row.get("rowId") or "",
                "file_id": (filename.findtext("selection/id") or "").strip() if filename is not None else "",
                "name": _cell(row, "filename"),
                "description": _cell(row, "fileDescription"),
                "file_type": _cell(row, "fileType"),
                "size_bytes": _int(_cell(row, "fileSize")),
                "revision": _cell(row, "folderVersion"),
                "folder_number": _cell(row, "folderNumber"),
                "modified_date": _cell(row, "modifiedDate"),
                "checked_out": _cell(row, "isCheckedOut").casefold() == "true",
            })
        return result

    def attachment_download_url(self, number: str, row_id: str) -> httpx.URL:
        def build(request: Element) -> None:
            entry = SubElement(request, "requests")
            SubElement(entry, "classIdentifier").text = "Items"
            SubElement(entry, "objectNumber").text = number
            SubElement(entry, "allFiles").text = "false"
            SubElement(entry, "downloadUrl").text = "true"
            SubElement(SubElement(entry, "attachments"), "rowId").text = row_id

        response = self._call("Attachment", ATTACHMENT, "getFileAttachment", build)
        text = (response.findtext("responses/attachment/fileDownloadURL") or "").strip()
        if not text:
            raise AgileAPIError("Agile getFileAttachment did not return a download link.")
        try:
            url = httpx.URL(text)
        except httpx.InvalidURL:
            raise AgileAPIError("Agile getFileAttachment returned an invalid download link.") from None
        api = self.settings.api_url
        # The link is a reusable ticket: never log it, and only follow it to the Agile host.
        if url.host != api.host or url.userinfo or url.scheme not in {"https", api.scheme}:
            raise AgileAPIError("Agile returned a download link outside the configured Agile host.")
        return url

    def part_info(self, part: str) -> PartInfo:
        obj_response = self._request(
            "BusinessObject", BUSINESS, "getObject", "requests",
            {"classIdentifier": "Parts", "objectNumber": part},
        )
        item = obj_response.find("responses/agileObject")
        if item is None or item.get(NIL) in ("true", "1"):
            raise AgileAPIError("Agile getObject did not return a part.")
        class_name = item.findtext("objectIdentifier/className")
        if not class_name:
            raise AgileAPIError("Agile getObject did not return the part's class.")
        table_response = self._request(
            "Table", TABLE, "loadTable", "tableRequest",
            {"classIdentifier": class_name, "objectNumber": part, "tableIdentifier": "Manufacturers"},
        )
        table = table_response.find("tableContents")
        if table is None or table.find("tableIdentifier") is None:
            raise AgileAPIError("Agile loadTable did not return the Manufacturers table.")
        manufacturers: list[Manufacturer] = []
        for row in table.findall("row"):
            mfr = _value(row, "manufacturerName", "mfrName", "manufacturer")
            mpn = _value(row, "manufacturerPartNumber", "mfrPartNumber")
            if not mfr and not mpn:
                raise AgileAPIError("Agile returned a Manufacturers row without a recognizable name or part number.")
            manufacturers.append({
                "mfr": mfr,
                "mpn": mpn,
                "lifecycle": _value(row, "manufacturerPartLifecyclePhase", "mfrPartLifecyclePhase", "lifecyclePhase"),
            })
        return {
            "fields": {
                "Description": _value(item, "description", "1002"),
                "Footprint": _value(item, self.settings.footprint_attribute),
                "Symbol1": _value(item, self.settings.symbol1_attribute),
                "Lifecycle Phase": _value(item, "lifecyclePhase", "1084"),
            },
            "manufacturers": manufacturers,
        }
