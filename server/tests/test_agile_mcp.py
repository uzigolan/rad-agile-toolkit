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
from agile_mcp.client import BUSINESS, SOAP, TABLE, WSSE, AgileClient
from agile_mcp.http_server import make_http_app
from agile_mcp.runtime import AgileAPIError, AgileSettings
from agile_mcp.server import mcp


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
            self.assertEqual([tool["name"] for tool in mcp.tools()], ["agile_part_info"])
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
        self.assertEqual([tool["name"] for tool in response.json()["result"]["tools"]], ["agile_part_info"])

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
