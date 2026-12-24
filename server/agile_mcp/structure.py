from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from .client import AgileClient, StructureRow
from .runtime import AgileAPIError

T = TypeVar("T")


def page(items: list[Any], offset: int, limit: int) -> dict[str, Any]:
    selected = items[offset:offset + limit]
    return {
        "total": len(items),
        "offset": offset,
        "returned": len(selected),
        "truncated": offset + len(selected) < len(items),
        "next_offset": offset + len(selected) if offset + len(selected) < len(items) else None,
        "items": selected,
    }


def _warning(number: str, stage: str, exc: AgileAPIError) -> dict[str, str]:
    return {"number": number, "stage": stage, "code": exc.code, "message": str(exc)}


def where_used(
    client: AgileClient, part: str, all_levels: bool, max_depth: int, max_nodes: int,
    workers: int = 6,
) -> dict[str, Any]:
    parents: list[dict[str, Any]] = []
    loops: list[list[str]] = []
    warnings: list[dict[str, str]] = []
    parent_count: dict[str, int] = {}
    bom_cache: dict[str, list[StructureRow] | AgileAPIError] = {}
    seen_rows: set[tuple[str, str, str, str]] = set()
    queued = {part}
    duplicates = 0
    stopped: str | None = None
    # Each entry: node to expand, path from that node down to the queried part.
    frontier: list[tuple[str, list[str]]] = [(part, [part])]
    depth = 0

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while frontier:
            if len(parent_count) + len(frontier) > max_nodes:
                stopped = "max_nodes"
                frontier = frontier[:max(0, max_nodes - len(parent_count))]
                if not frontier:
                    break
            results = list(pool.map(lambda item: _try(client.where_used_rows, item[0]), frontier))
            level_rows: list[tuple[str, list[str], StructureRow]] = []
            for (node, path), rows in zip(frontier, results):
                if isinstance(rows, AgileAPIError):
                    if node == part:
                        raise rows
                    warnings.append(_warning(node, "where_used", rows))
                    continue
                parent_count[node] = len(rows)
                level_rows.extend((node, path, row) for row in rows)
            missing = sorted({row["number"] for _, _, row in level_rows} - bom_cache.keys())
            for number, rows in zip(missing, pool.map(lambda n: _try(client.bom_rows, n), missing)):
                bom_cache[number] = rows
                if isinstance(rows, AgileAPIError):
                    warnings.append(_warning(number, "ref_des", rows))

            next_frontier: list[tuple[str, list[str]]] = []
            for node, path, row in level_rows:
                key = (node, row["number"], row["revision"], row["find_number"])
                if key in seen_rows:
                    duplicates += 1
                    continue
                seen_rows.add(key)
                bom_path = [row["number"], *path]
                entry: dict[str, Any] = {
                    "level": depth + 1,
                    "number": row["number"],
                    "description": row["description"],
                    "revision": row["revision"],
                    "lifecycle": row["lifecycle"],
                    "item_type": row["item_type"],
                    "quantity": row["quantity"],
                    "find_number": row["find_number"],
                    "ref_des": _ref_des(bom_cache[row["number"]], row["number"], node, row["find_number"], warnings),
                    "child": node,
                    "bom_path": bom_path,
                    "bom_path_text": " > ".join(bom_path),
                    "loop": row["number"] in path,
                    "is_top_level": None,
                }
                parents.append(entry)
                if entry["loop"]:
                    loops.append(bom_path)
                    continue
                if not all_levels or row["number"] in queued:
                    continue
                if depth + 1 >= max_depth:
                    stopped = stopped or "max_depth"
                    continue
                queued.add(row["number"])
                next_frontier.append((row["number"], bom_path))
            frontier = next_frontier
            depth += 1

    for entry in parents:
        if entry["number"] in parent_count:
            entry["is_top_level"] = parent_count[entry["number"]] == 0
    top_level = sorted({e["number"] for e in parents if e["is_top_level"]}) if all_levels else None
    return {
        "parents": parents,
        "top_level_products": top_level,
        "loops": loops,
        "duplicates_removed": duplicates,
        "complete": stopped is None and not warnings,
        "stopped_reason": stopped,
        "warnings": warnings,
    }


def _try(action: Callable[[str], T], number: str) -> T | AgileAPIError:
    try:
        return action(number)
    except AgileAPIError as exc:
        return exc


def _ref_des(
    rows: list[StructureRow] | AgileAPIError, parent: str, child: str, find_number: str,
    warnings: list[dict[str, str]],
) -> str | None:
    if isinstance(rows, AgileAPIError):
        return None
    matches = [r for r in rows if r["number"] == child]
    exact = [r for r in matches if r["find_number"] == find_number]
    if not (exact or matches):
        warnings.append({
            "number": parent, "stage": "ref_des", "code": "NOT_FOUND",
            "message": f"{child} is not on the current BOM of {parent}; RefDes unknown.",
        })
        return None
    return ",".join(r["ref_des"] or "" for r in (exact or matches) if r["ref_des"]) or ""


def bom(client: AgileClient, part: str, all_levels: bool, max_depth: int) -> dict[str, Any]:
    rows = client.bom_rows(part, max_depth if all_levels else 1)
    lines: list[dict[str, Any]] = []
    loops: list[list[str]] = []
    stack: list[str] = []
    seen: set[tuple[str, ...]] = set()
    duplicates = 0
    for row in rows:
        level = row["level"]
        del stack[level - 1:]
        bom_path = [part, *stack, row["number"]]
        stack.append(row["number"])
        key = (*bom_path, row["find_number"], row["ref_des"] or "")
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        loop = row["number"] in bom_path[:-1]
        if loop:
            loops.append(bom_path)
        lines.append({
            "level": level,
            "number": row["number"],
            "description": row["description"],
            "revision": row["revision"],
            "item_type": row["item_type"],
            "quantity": row["quantity"],
            "find_number": row["find_number"],
            "ref_des": row["ref_des"],
            "parent": row["parent"],
            "bom_path": bom_path,
            "bom_path_text": " > ".join(bom_path),
            "loop": loop,
        })
    deepest = max((line["level"] for line in lines), default=0)
    return {
        "lines": lines,
        "loops": loops,
        "duplicates_removed": duplicates,
        "max_level_returned": deepest,
        "may_have_deeper_levels": all_levels and deepest >= max_depth,
    }
