import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree.ElementTree import fromstring

import httpx
from fastmcp import Client
from starlette.testclient import TestClient

from agile_client import AgileError, AgileMCP
from agile_mcp import downloads, structure
from agile_mcp.client import ATTACHMENT, BUSINESS, SEARCH, SOAP, TABLE, WSSE, AgileClient
from agile_mcp.http_server import make_http_app
from agile_mcp.runtime import AgileAPIError, AgileSettings
from agile_mcp.server import mcp
from agile_mcp.tools.attachments import _download

STDIO_TOOLS = [
    "agile_part_info", "agile_where_used", "agile_bom", "agile_search",
    "agile_attachments_list", "agile_attachments_download",
]


def soap_reply(namespace: str, operation: str, body: str) -> httpx.Response:
    return httpx.Response(
        200,
        text=f"""<s:Envelope xmlns:s="{SOAP}">
          <s:Body><a:{operation}Response xmlns:a="{namespace}">
          <response>{body}</response>
          </a:{operation}Response></s:Body></s:Envelope>""",
    )


ITEM = """
    <statusCode>SUCCESS</statusCode><responses><agileObject>
    <objectIdentifier><className>ElectronicPart</className></objectIdentifier>
    <description>Receiver</description><text07 attributeId="12345">SOIC</text07>
    <symbol1>RX</symbol1><lifecyclePhase><selection><value>Production</value></selection></lifecyclePhase>
    </agileObject></responses>
"""


class AgileSOAPTests(unittest.TestCase):
    def client(self, handler):
        http = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(http.close)
        settings = AgileSettings(
            httpx.URL("https://agile.example/CoreService/services"), "test-user", "p<&", "12345",
        )
        return AgileClient(settings, http)

    def test_part_and_manufacturers_use_published_soap_wrappers(self):
        requests = []

        def respond(request):
            requests.append(request.url.path)
            xml = fromstring(request.content)
            self.assertEqual(request.url.scheme, "https")
            self.assertEqual(request.headers["SOAPAction"], '""')
            self.assertEqual(request.headers["Authorization"], httpx.BasicAuth("test-user", "p<&")._auth_header)
            self.assertEqual(
                xml.findtext(f"{{{SOAP}}}Header/{{{WSSE}}}Security/{{{WSSE}}}UsernameToken/{{{WSSE}}}Password"),
                "p<&",
            )
            body = xml.find(f"{{{SOAP}}}Body")
            if request.url.path.endswith("/BusinessObject"):
                entry = body.find(f"{{{BUSINESS}}}getObject/request/requests")
                self.assertEqual(entry.findtext("classIdentifier"), "Parts")
                self.assertEqual(entry.findtext("objectNumber"), "IC<&")
                return soap_reply(BUSINESS, "getObject", ITEM)
            entry = body.find(f"{{{TABLE}}}loadTable/request/tableRequest")
            self.assertEqual(entry.findtext("classIdentifier"), "ElectronicPart")
            self.assertEqual(entry.findtext("objectNumber"), "IC<&")
            self.assertEqual(entry.findtext("tableIdentifier"), "Manufacturers")
            return soap_reply(TABLE, "loadTable", """
                <statusCode>SUCCESS</statusCode><tableContents>
                <tableIdentifier><tableName>Manufacturers</tableName></tableIdentifier>
                <row rowId="1">
                  <mfrName><selection><objectIdentifier>Chip Co</objectIdentifier></selection></mfrName>
                  <manufacturerPartNumber>MP001</manufacturerPartNumber>
                  <manufacturerPartLifecyclePhase><selection><value>Active</value></selection></manufacturerPartLifecyclePhase>
                </row></tableContents>""")

        self.assertEqual(self.client(respond).part_info("IC<&"), {
            "fields": {"Description": "Receiver", "Footprint": "SOIC", "Symbol1": "RX",
                       "Lifecycle Phase": "Production"},
            "manufacturers": [{"mfr": "Chip Co", "mpn": "MP001", "lifecycle": "Active"}],
        })
        self.assertEqual(requests, ["/CoreService/services/BusinessObject", "/CoreService/services/Table"])

    def test_unavailable_table_is_not_reported_as_empty(self):
        def respond(request):
            if request.url.path.endswith("/BusinessObject"):
                return soap_reply(BUSINESS, "getObject", ITEM)
            return soap_reply(TABLE, "loadTable", "<statusCode>SUCCESS</statusCode>")

        with self.assertRaisesRegex(AgileAPIError, "did not return the Manufacturers table"):
            self.client(respond).part_info("IC-1")

    def test_missing_part_stops_before_table_lookup(self):
        def respond(request):
            self.assertTrue(request.url.path.endswith("/BusinessObject"))
            return soap_reply(BUSINESS, "getObject", """
                <statusCode>FAILURE</statusCode><exceptions><exception>
                <exceptionId>WS_5</exceptionId><message>not passed to client</message>
                </exception></exceptions>""")

        with self.assertRaisesRegex(AgileAPIError, "part was not found"):
            self.client(respond).part_info("MISSING")

    def test_login_redirect_is_not_followed(self):
        def respond(request):
            self.assertTrue(request.url.path.endswith("/BusinessObject"))
            return httpx.Response(302, headers={"Location": "http://agile.example/login"})

        with self.assertRaisesRegex(AgileAPIError, "HTTP 302"):
            self.client(respond).part_info("IC-1")

    def test_cleartext_api_url_requires_explicit_opt_in(self):
        env = {
            "AGILE_API_URL": "http://agile.example:8001/CoreService/services/",
            "AGILE_USERNAME": "test-user",
            "AGILE_PASSWORD": "test-pass",
        }
        with patch.dict(os.environ, env):
            os.environ.pop("AGILE_ALLOW_INSECURE_HTTP", None)
            with self.assertRaisesRegex(AgileAPIError, "AGILE_ALLOW_INSECURE_HTTP=true"):
                AgileSettings.from_env()
        with patch.dict(os.environ, {**env, "AGILE_ALLOW_INSECURE_HTTP": "true"}):
            settings = AgileSettings.from_env()
        self.assertEqual(str(settings.api_url), "http://agile.example:8001/CoreService/services")


class StdioTests(unittest.TestCase):
    def test_startup_reports_the_active_config_path_only_on_stderr(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory).resolve() / "local config.env"
            config.write_text("AGILE_PASSWORD=secret-placeholder\n", encoding="utf-8")
            output = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "agile_mcp.server"],
                env=dict(os.environ, AGILE_MCP_ENV_FILE=config.name),
                cwd=directory,
                input="",
                capture_output=True,
                encoding="utf-8",
                timeout=20,
                check=True,
            )
        self.assertIn(f"Agile MCP configuration file: {config}", output.stderr)
        self.assertNotIn("secret-placeholder", output.stderr)
        self.assertEqual(output.stdout, "")

    def test_legacy_client_discovers_tool_and_rejects_cleartext_endpoint(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "AGILE_API_URL": "http://agile.example/CoreService/services",
            "AGILE_MCP_ENV_FILE": str(Path(directory) / "unused.env"),
        }), AgileMCP(root, python=sys.executable) as mcp:
            self.assertEqual([tool["name"] for tool in mcp.tools()], STDIO_TOOLS)
            with self.assertRaisesRegex(AgileError, "approved HTTPS"):
                mcp.call("agile_part_info", part="IC-1", download="none", where_used=False)
            with self.assertRaises(AgileError):
                mcp.call("agile_part_info", part="IC-1", where_used=True)


class HttpTransportTests(unittest.TestCase):
    def test_remote_endpoint_requires_bearer_token_before_tool_discovery(self):
        token = "fixture-token-for-tests-only-123456"
        headers = {"Accept": "application/json, text/event-stream"}
        request = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
        with TestClient(make_http_app(token), base_url="http://127.0.0.1:8000") as client:
            for value in ("", "Bearer wrong", f"Basic {token}"):
                with self.subTest(value=value):
                    auth = {"Authorization": value} if value else {}
                    response = client.post("/mcp", headers={**headers, **auth}, json=request)
                    self.assertEqual(response.status_code, 401)
            response = client.post(
                "/mcp", headers={**headers, "Authorization": f"Bearer {token}"}, json=request,
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([tool["name"] for tool in response.json()["result"]["tools"]], STDIO_TOOLS)

    def test_remote_endpoint_fails_closed_without_a_token(self):
        with self.assertRaisesRegex(ValueError, "AGILE_MCP_HTTP_TOKEN"):
            make_http_app("")


class ToolResultTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_tool_returns_structured_part_info(self):
        expected = {
            "fields": {"Description": "Receiver", "Footprint": "", "Symbol1": "", "Lifecycle Phase": ""},
            "manufacturers": [],
        }
        with patch.dict(os.environ, {
            "AGILE_API_URL": "https://agile.example/CoreService/services",
            "AGILE_USERNAME": "test-user",
            "AGILE_PASSWORD": "test-password",
        }), patch.object(AgileClient, "part_info", return_value=expected) as lookup:
            async with Client(mcp) as client:
                result = await client.call_tool("agile_part_info", {"part": " IC-1 "})
        lookup.assert_called_once_with("IC-1")
        self.assertEqual(result.structured_content, expected)

    async def test_tool_errors_carry_a_stable_code_instead_of_empty_results(self):
        with patch.dict(os.environ, {"AGILE_API_URL": "https://agile.example/CoreService/services"}):
            os.environ.pop("AGILE_USERNAME", None)
            os.environ.pop("AGILE_PASSWORD", None)
            async with Client(mcp) as client:
                result = await client.call_tool("agile_where_used", {"part": "IC-1"}, raise_on_error=False)
        self.assertTrue(result.is_error)
        self.assertTrue(result.content[0].text.startswith("NOT_SIGNED_IN: "))

    async def test_search_is_parameterized_and_flags_the_agile_row_cap(self):
        seen = []

        def respond(request):
            entry = fromstring(request.content).find(f"{{{SOAP}}}Body/{{{SEARCH}}}advancedSearch/request")
            seen.append((entry.findtext("classIdentifier"), entry.findtext("criteria"),
                         entry.findtext("params/parameter"), entry.findtext("caseSensitive")))
            rows = "".join(
                f'<row rowId="{i}"><number>N{i}</number><description>D</description>'
                f'<lifecyclePhase><selection><value>Production</value></selection></lifecyclePhase>'
                f'<rev><selection><value>A</value></selection></rev></row>' for i in range(3)
            )
            return soap_reply(SEARCH, "advancedSearch", f"<statusCode>SUCCESS</statusCode><table>{rows}</table>")

        with mock_agile(respond, AGILE_SEARCH_RESULT_CAP="3"):
            async with Client(mcp) as client:
                result = await client.call_tool(
                    "agile_search", {"text": "a<&]%1", "field": "mpn", "match": "starts_with", "limit": 2},
                )
        self.assertEqual(seen, [("Items", "[Manufacturers.Mfr. Part Number] starts with %0", "a<&]%1", "false")])
        data = result.structured_content
        self.assertEqual([item["number"] for item in data["items"]], ["N0", "N1"])
        self.assertEqual((data["truncated"], data["next_offset"]), (True, 2))
        self.assertEqual((data["total"], data["agile_limit_reached"], data["rows_from_agile"]), (None, True, 3))


class mock_agile:
    """Routes every httpx.Client created by the tools to a mock transport."""

    def __init__(self, handler, **env):
        self.env = {
            "AGILE_API_URL": "https://agile.example/CoreService/services",
            "AGILE_USERNAME": "test-user", "AGILE_PASSWORD": "test-password", **env,
        }
        real = httpx.Client
        self.client = patch(
            "agile_mcp.tools._common.httpx.Client",
            side_effect=lambda **kwargs: real(transport=httpx.MockTransport(handler)),
        )
        self.environ = patch.dict(os.environ, self.env)

    def __enter__(self):
        self.environ.__enter__()
        self.client.__enter__()

    def __exit__(self, *exc):
        self.client.__exit__(*exc)
        self.environ.__exit__(*exc)


def table_reply(rows: str) -> httpx.Response:
    return soap_reply(TABLE, "loadTable", f"<statusCode>SUCCESS</statusCode><tableContents>{rows}</tableContents>")


def where_used_row(number: str, find: str = "10", qty: str = "1") -> str:
    return (
        f'<row rowId="1"><itemNumber>{number}</itemNumber><description>{number} assy</description>'
        f'<itemRev>B</itemRev><qty>{qty}</qty><findNum>{find}</findNum>'
        f'<itemLifecyclePhase><selection><value>Production</value></selection></itemLifecyclePhase>'
        f'<itemType><selection><value>Assembly</value></selection></itemType></row>'
    )


def bom_row(number: str, ref_des: str = "", find: str = "10", level: str = "", parent: str = "") -> str:
    info = (f"<additionalRowInfo><level>{level}</level><parent><objectName>{parent}</objectName></parent>"
            "</additionalRowInfo>") if level else ""
    return (
        f'<row rowId="1">{info}<itemNumber>{number}</itemNumber><itemDescription>{number} d</itemDescription>'
        f'<itemRev>0.0.2        M100</itemRev><qty>2</qty><findNum>{find}</findNum><refDes>{ref_des}</refDes></row>'
    )


def failure(namespace: str, operation: str, code: str, message: str) -> httpx.Response:
    return soap_reply(namespace, operation, f"""<statusCode>FAILURE</statusCode><exceptions><exception>
        <exceptionId>{code}</exceptionId><message>{message}</message></exception></exceptions>""")


def make_client(handler, **settings) -> AgileClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return AgileClient(AgileSettings(
        httpx.URL("https://agile.example/CoreService/services"), "test-user", "test-password", **settings,
    ), http)


def table_request(request) -> tuple[str, str, str | None]:
    entry = fromstring(request.content).find(f"{{{SOAP}}}Body/{{{TABLE}}}loadTable/request/tableRequest")
    return entry.findtext("objectNumber"), entry.findtext("tableIdentifier"), entry.findtext("level")


class StructureTests(unittest.TestCase):
    WHERE_USED = {
        "PART": [where_used_row("A"), where_used_row("A"), where_used_row("B", find="5")],
        "A": [where_used_row("TOP"), where_used_row("PART")],
        "B": [where_used_row("TOP")],
        "TOP": [],
    }
    BOMS = {
        "A": bom_row("PART", "U1,U2") + bom_row("PART", "U7", find="99"),
        "B": bom_row("PART", "U9", find="5"),
        "TOP": bom_row("A") + bom_row("B"),
        "PART": bom_row("A", "X1"),
    }

    def respond(self, request, denied=()):
        number, table, _ = table_request(request)
        if table == "WhereUsed" and number in denied:
            return failure(TABLE, "loadTable", "60000", "User does not have the read privilege")
        if table == "WhereUsed":
            return table_reply("".join(self.WHERE_USED[number]))
        return table_reply(self.BOMS[number])

    def test_all_levels_walk_handles_loops_duplicates_and_ref_des(self):
        result = structure.where_used(make_client(self.respond), "PART", True, 10, 100)
        rows = [(p["level"], p["bom_path_text"], p["ref_des"], p["loop"], p["is_top_level"]) for p in result["parents"]]
        self.assertEqual(rows, [
            (1, "A > PART", "U1,U2", False, False),
            (1, "B > PART", "U9", False, False),
            (2, "TOP > A > PART", "", False, True),
            (2, "PART > A > PART", "X1", True, False),
            (2, "TOP > B > PART", "", False, True),
        ])
        self.assertEqual(result["top_level_products"], ["TOP"])
        self.assertEqual(result["loops"], [["PART", "A", "PART"]])
        self.assertEqual(result["duplicates_removed"], 1)
        self.assertTrue(result["complete"])
        first = result["parents"][0]
        self.assertEqual((first["revision"], first["lifecycle"], first["quantity"]), ("B", "Production", 1))

    def test_unreadable_branch_is_reported_not_silently_dropped(self):
        result = structure.where_used(make_client(lambda r: self.respond(r, denied={"B"})), "PART", True, 10, 100)
        self.assertFalse(result["complete"])
        self.assertEqual([(w["number"], w["code"]) for w in result["warnings"]], [("B", "PERMISSION_DENIED")])
        with self.assertRaises(AgileAPIError) as caught:
            structure.where_used(make_client(lambda r: self.respond(r, denied={"PART"})), "PART", False, 10, 100)
        self.assertEqual(caught.exception.code, "PERMISSION_DENIED")

    def test_walk_limits_are_reported(self):
        result = structure.where_used(make_client(self.respond), "PART", True, 1, 100)
        self.assertEqual((result["stopped_reason"], result["complete"]), ("max_depth", False))
        self.assertEqual({p["level"] for p in result["parents"]}, {1})
        self.assertIsNone(structure.where_used(make_client(self.respond), "PART", False, 10, 100)["top_level_products"])

    def test_multi_level_bom_builds_paths_and_requests_server_side_levels(self):
        levels = []

        def respond(request):
            number, table, level = table_request(request)
            levels.append((number, table, level))
            return table_reply(
                bom_row("X", "J1", level="1", parent="ROOT")
                + bom_row("Y", "", level="2", parent="X")
                + bom_row("Z", "R1", find="20", level="1", parent="ROOT")
                + bom_row("Z", "R1", find="20", level="1", parent="ROOT")
            )

        result = structure.bom(make_client(respond), "ROOT", True, 3)
        self.assertEqual(levels, [("ROOT", "BOM", "3")])
        self.assertEqual([(l["level"], l["bom_path_text"], l["revision"], l["ref_des"]) for l in result["lines"]], [
            (1, "ROOT > X", "0.0.2", "J1"), (2, "ROOT > X > Y", "0.0.2", ""), (1, "ROOT > Z", "0.0.2", "R1"),
        ])
        self.assertEqual(result["duplicates_removed"], 1)
        structure.bom(make_client(respond), "ROOT", False, 3)
        self.assertEqual(levels[-1], ("ROOT", "BOM", "0"))

    def test_paging_reports_truncation(self):
        self.assertEqual(structure.page(list(range(5)), 2, 2), {
            "total": 5, "offset": 2, "returned": 2, "truncated": True, "next_offset": 4, "items": [2, 3],
        })
        self.assertFalse(structure.page(list(range(5)), 4, 2)["truncated"])


class ErrorTaxonomyTests(unittest.TestCase):
    def test_transport_and_agile_failures_map_to_distinct_codes(self):
        def raise_(exc):
            def handler(request):
                raise exc
            return handler

        cases = {
            "NOT_SIGNED_IN": lambda r: httpx.Response(401),
            "PERMISSION_DENIED": lambda r: failure(TABLE, "loadTable", "60000", "No read privilege for this object"),
            "NOT_FOUND": lambda r: failure(TABLE, "loadTable", "WS_5", "Unknown Number"),
            "TIMEOUT": raise_(httpx.ReadTimeout("slow")),
            "UNREACHABLE": raise_(httpx.ConnectError("down")),
            "AGILE_ERROR": lambda r: failure(TABLE, "loadTable", "60086", "Unsupported"),
        }
        for code, handler in cases.items():
            with self.subTest(code=code), self.assertRaises(AgileAPIError) as caught:
                make_client(handler).attachments("IC-1")
            self.assertEqual(caught.exception.code, code)


class DownloadTests(unittest.TestCase):
    LISTING = (
        '<row rowId="r1"><filename><selection><id>11</id><value>../evil:name.pdf</value></selection></filename>'
        '<fileSize>5</fileSize><folderVersion><selection><value>2</value></selection></folderVersion></row>'
        '<row rowId="r2"><filename><selection><value>CON.txt</value></selection></filename><fileSize>3</fileSize></row>'
        '<row rowId="r3"><filename><selection><value>big.bin</value></selection></filename>'
        '<fileSize>2097152</fileSize></row>'
    )

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()
        self.gets = []
        self.link = "https://agile.example:8080/Filemgr/DownloadServlet?fileID=1"
        self.body = {"r1": b"hello", "r2": b"abc"}

    def respond(self, request):
        if request.method == "GET":
            self.gets.append(str(request.url))
            return httpx.Response(200, content=self.body[request.url.params["row"]],
                                  headers={"Content-Type": "application/octet-stream"})
        if request.url.path.endswith("/Table"):
            return table_reply(self.LISTING)
        entry = fromstring(request.content).find(
            f"{{{SOAP}}}Body/{{{ATTACHMENT}}}getFileAttachment/request/requests")
        row = entry.findtext("attachments/rowId")
        self.assertEqual((entry.findtext("downloadUrl"), entry.findtext("allFiles")), ("true", "false"))
        return soap_reply(ATTACHMENT, "getFileAttachment", f"""<statusCode>SUCCESS</statusCode><responses>
            <attachment><rowId>{row}</rowId><fileDownloadURL>{self.link}&amp;row={row}</fileDownloadURL></attachment>
            </responses>""")

    def download(self, overwrite=False, rows=("r1", "r2", "r3")):
        return _download(make_client(self.respond, download_max_mb=1), "IC-1", self.folder, set(rows), set(), overwrite)

    def test_downloads_only_selected_files_with_safe_names_and_never_overwrites(self):
        result = self.download()
        status = {f["row_id"]: (f["status"], f["saved_as"]) for f in result["files"]}
        self.assertEqual(status, {
            "r1": ("downloaded", "evil_name.pdf"), "r2": ("downloaded", "_CON.txt"), "r3": ("too_large", "big.bin"),
        })
        self.assertEqual((self.folder / "evil_name.pdf").read_bytes(), b"hello")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["_CON.txt", "evil_name.pdf"])
        self.assertEqual(len(self.gets), 2)

        (self.folder / "evil_name.pdf").write_bytes(b"mine!")
        again = self.download(rows=("r1",))
        self.assertEqual(again["files"][0]["status"], "exists")
        self.assertEqual(again["needs_overwrite_confirmation"], ["evil_name.pdf"])
        self.assertEqual((self.folder / "evil_name.pdf").read_bytes(), b"mine!")
        self.assertEqual(len(self.gets), 2)

        self.assertEqual(self.download(overwrite=True, rows=("r1",))["files"][0]["status"], "downloaded")
        self.assertEqual((self.folder / "evil_name.pdf").read_bytes(), b"hello")

    def test_links_off_the_agile_host_and_oversized_streams_are_refused(self):
        self.link = "https://files.elsewhere.example/Filemgr/DownloadServlet?fileID=1"
        self.assertEqual(self.download(rows=("r1",))["files"][0]["status"], "error")
        self.assertEqual(self.gets, [])

        self.link = "https://agile.example:8080/Filemgr/DownloadServlet?fileID=1"
        self.body["r1"] = b"x" * (1024 * 1024 + 1)
        result = self.download(rows=("r1",))["files"][0]
        self.assertEqual((result["status"], result["code"]), ("error", "INVALID_ARGUMENT"))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_download_folder_must_be_an_existing_absolute_directory(self):
        for folder in ("relative\\dir", str(self.folder / "missing")):
            with self.subTest(folder=folder), self.assertRaises(AgileAPIError) as caught:
                downloads.download_folder(folder)
            self.assertEqual(caught.exception.code, "INVALID_ARGUMENT")
        self.assertEqual(downloads.download_folder(str(self.folder)), self.folder)

    def test_omitted_folder_uses_and_creates_the_default_folder(self):
        default = self.folder / "Agile downloads"
        with patch.dict(os.environ, {"AGILE_DOWNLOAD_DIR": str(default)}):
            self.assertEqual(downloads.download_folder(None), default)
            self.assertEqual(downloads.download_folder("  "), default)
        self.assertTrue(default.is_dir())
        with patch.dict(os.environ, {"AGILE_DOWNLOAD_DIR": "relative"}), self.assertRaises(AgileAPIError):
            downloads.download_folder(None)
        with patch.dict(os.environ, {"AGILE_DOWNLOAD_DIR": ""}), patch.object(Path, "home", return_value=self.folder):
            self.assertEqual(downloads.download_folder(None), self.folder / "Downloads" / "Agile")
