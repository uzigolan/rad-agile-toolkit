import re
from xml.etree.ElementTree import Element, ParseError, SubElement, tostring

import httpx
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from typing_extensions import TypedDict

from .runtime import AgileAPIError, AgileSettings

SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
BUSINESS = "http://xmlns.oracle.com/AgileObjects/Core/Business/V1"
TABLE = "http://xmlns.oracle.com/AgileObjects/Core/Table/V1"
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


class AgileClient:
    def __init__(self, settings: AgileSettings, http: httpx.Client):
        self.settings = settings
        self.http = http

    def _request(
        self, service: str, namespace: str, operation: str, request_key: str,
        fields: dict[str, str],
    ) -> Element:
        envelope = Element(f"{{{SOAP}}}Envelope")
        header = SubElement(envelope, f"{{{SOAP}}}Header")
        security = SubElement(header, f"{{{WSSE}}}Security")
        token = SubElement(security, f"{{{WSSE}}}UsernameToken")
        SubElement(token, f"{{{WSSE}}}Username").text = self.settings.username
        SubElement(token, f"{{{WSSE}}}Password", Type=PASSWORD_TEXT).text = self.settings.password
        body = SubElement(envelope, f"{{{SOAP}}}Body")
        action = SubElement(body, f"{{{namespace}}}{operation}")
        request = SubElement(action, "request")
        entry = SubElement(request, request_key)
        for key, value in fields.items():
            SubElement(entry, key).text = value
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
        except httpx.RequestError:
            raise AgileAPIError(f"Could not reach the Agile {service} SOAP endpoint.") from None
        if response.status_code in (401, 403):
            raise AgileAPIError(f"Agile denied access to {operation}; check credentials and permissions.")
        if response.is_redirect:
            raise AgileAPIError(f"Agile {operation} returned a redirect (HTTP {response.status_code}); check the SOAP URL.")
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
            codes = [
                node.text for node in result.findall("exceptions/exception/exceptionId")
                if node.text and re.fullmatch(r"WS_\d+", node.text)
            ]
            if operation == "getObject" and "WS_5" in codes:
                raise AgileAPIError("Agile part was not found.")
            suffix = f" ({', '.join(codes)})" if codes else ""
            raise AgileAPIError(f"Agile {operation} did not succeed{suffix}.")
        return result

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
