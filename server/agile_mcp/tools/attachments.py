from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .. import downloads, structure
from ..client import AgileClient
from ..runtime import AgileAPIError
from ._common import required, run_agile


def register_attachment_tools(mcp: FastMCP, allow_downloads: bool = True) -> None:
    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_attachments_list(
        part: str,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=1000)] = 200,
    ) -> dict[str, Any]:
        """List the files attached to an Agile item: row_id, name, description, type,
        size, revision (file folder version), folder number and modified date.
        Use row_id or name with agile_attachments_download."""
        part = required(part, "Agile item number")
        rows = run_agile(lambda client: client.attachments(part), timeout=60)
        paged = structure.page(rows, offset, limit)
        paged["attachments"] = paged.pop("items")
        return {"part": part, **paged}

    if not allow_downloads:
        return

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True})
    def agile_attachments_download(
        part: str,
        row_ids: Annotated[list[str] | None, Field(max_length=50)] = None,
        file_names: Annotated[list[str] | None, Field(max_length=50)] = None,
        folder: str | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Download selected attachments of an Agile item to a local folder.

        Leave folder empty to use the default folder (AGILE_DOWNLOAD_DIR, otherwise
        Downloads\\Agile in the user's profile; created if missing). Only pass folder
        when the user names one; it must be an absolute path to an existing folder.
        Select files by row_id or exact name from agile_attachments_list; nothing is
        downloaded without a selection. Existing files are never replaced unless
        overwrite=true: ask the user first when a file reports status "exists".
        Files are only saved, never opened or run. Reads Agile only.
        """
        part = required(part, "Agile item number")
        wanted_rows = {r.strip() for r in row_ids or [] if r.strip()}
        wanted_names = {n.strip().casefold() for n in file_names or [] if n.strip()}
        if not wanted_rows and not wanted_names:
            raise ToolError("INVALID_ARGUMENT: Select at least one attachment by row_ids or file_names.")
        try:
            target_folder = downloads.download_folder(folder)
        except AgileAPIError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None
        return run_agile(lambda client: _download(
            client, part, target_folder, wanted_rows, wanted_names, overwrite,
        ), timeout=300)


def _download(
    client: AgileClient, part: str, folder, wanted_rows: set[str], wanted_names: set[str], overwrite: bool,
) -> dict[str, Any]:
    listing = client.attachments(part)
    selected = [a for a in listing if a["row_id"] in wanted_rows or a["name"].casefold() in wanted_names]
    files: list[dict[str, Any]] = []
    matched = {a["row_id"] for a in selected} | {a["name"].casefold() for a in selected}
    for missing in sorted((wanted_rows | wanted_names) - matched):
        files.append({"selection": missing, "status": "not_found", "message": "No such attachment on this item."})
    max_bytes = client.settings.download_max_mb * 1024 * 1024
    used_names: set[str] = set()
    for attachment in selected:
        name = downloads.safe_filename(attachment["name"], f"attachment-{attachment['row_id']}")
        entry: dict[str, Any] = {
            "row_id": attachment["row_id"], "name": attachment["name"], "saved_as": name,
            "size_bytes": attachment["size_bytes"],
        }
        files.append(entry)
        if name.casefold() in used_names:
            entry.update(status="skipped", message="Another selected attachment has the same file name.")
            continue
        used_names.add(name.casefold())
        if attachment["size_bytes"] is not None and attachment["size_bytes"] > max_bytes:
            entry.update(status="too_large", message=f"Larger than AGILE_DOWNLOAD_MAX_MB={client.settings.download_max_mb}.")
            continue
        try:
            target = downloads.target_path(folder, name)
            if not overwrite and (target.exists() or target.is_symlink()):
                entry.update(status="exists", path=str(target),
                             message="A file with this name exists; ask the user before using overwrite=true.")
                continue
            url = client.attachment_download_url(part, attachment["row_id"])
            entry.update(status="downloaded", **downloads.save(
                client.http, url, target, attachment["size_bytes"], max_bytes, overwrite,
            ))
        except FileExistsError:
            entry.update(status="exists", message="A file with this name appeared during the download; not replaced.")
        except AgileAPIError as exc:
            entry.update(status="error", code=exc.code, message=str(exc))
        except OSError as exc:
            entry.update(status="error", code="LOCAL_FILE_ERROR", message=f"Could not write the file: {exc.strerror}")
    return {
        "part": part,
        "folder": str(folder),
        "downloaded": sum(1 for f in files if f.get("status") == "downloaded"),
        "failed": sum(1 for f in files if f.get("status") in ("error", "not_found", "too_large")),
        "needs_overwrite_confirmation": [f["saved_as"] for f in files if f.get("status") == "exists"],
        "files": files,
    }
