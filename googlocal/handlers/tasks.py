"""Google Tasks.

A single `Tasks.json` holding task lists, each with its tasks nested inside.
Unlike Keep, tasks carry stable ids, so these key properly.

Rows are tagged with `_table` because one file feeds two tables; the loader routes
on that.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import orjson

from ..model import ParseContext, Res


def parse_tasks(path: Path, ctx: ParseContext) -> Iterator[Res[dict[str, Any]]]:
    try:
        doc = orjson.loads(path.read_bytes())
    except Exception as e:
        yield e
        return

    for i, lst in enumerate(doc.get("items") or []):
        try:
            list_id = lst["id"]
        except KeyError as e:
            yield ValueError(f"task list {i} has no id: {e}")
            continue

        yield {
            "_table": "task_list",
            "list_id": list_id,
            "title": lst.get("title"),
            "updated_at": lst.get("updated"),
            "_row": i,
        }

        for j, t in enumerate(lst.get("items") or []):
            try:
                yield {
                    "_table": "task",
                    "task_id": t["id"],
                    "list_id": list_id,
                    "title": t.get("title") or None,
                    "notes": t.get("notes") or None,
                    "status": t.get("status"),
                    "task_type": t.get("task_type"),
                    "parent_task_id": t.get("parent"),
                    "due_at": t.get("due"),
                    "completed_at": t.get("completed"),
                    "updated_at": t.get("updated"),
                    # `links` is often the only record of what a task was about.
                    "created_at": t.get("created"),
                    "links": t.get("links") or None,
                    # Assigned tasks. These name other people, and are not in
                    # the search index.
                    "assignee_email": t.get("assignee_email"),
                    "assigned_by_email": t.get("assigned_by_email"),
                    "creator_email": t.get("creator_email"),
                    "_row": j,
                }
            except Exception as e:
                yield e
