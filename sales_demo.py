"""Replay the Chinook sales workflow with scripted decisions and real tool writes.

Run from the repository root with: uv run --project python python sales_demo.py
This standalone test never imports the course's live model configuration.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent
APP = ROOT / "python" / "m5" / "sales_assistant"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def quote(db):
    """Price this particular fixture. Reserve the ten best sellers first."""
    picks = db.execute("""
        SELECT t.TrackId, t.UnitPrice FROM Track t JOIN InvoiceLine l USING (TrackId)
        GROUP BY t.TrackId ORDER BY SUM(l.Quantity) DESC, t.TrackId LIMIT 10
    """).fetchall()
    check(len(picks) == 10, "Expected ten best sellers")
    reserved = {row[0] for row in picks}
    groups = {}
    for genre, count in [("Rock", 40), ("Metal", 25)]:
        tracks = db.execute(
            """
            SELECT t.TrackId, t.UnitPrice FROM Track t JOIN Genre g USING (GenreId)
            WHERE g.Name = ? ORDER BY t.TrackId
        """,
            (genre,),
        )
        selected = [row for row in tracks if row[0] not in reserved][:count]
        check(len(selected) == count, f"Insufficient {genre} tracks")
        reserved.update(row[0] for row in selected)
        groups[genre] = selected
    groups["Best sellers"] = picks
    check(len(reserved) == 75, "A track was counted twice")
    lines = [
        (name, len(rows), sum(Decimal(str(price)) for _, price in rows))
        for name, rows in groups.items()
    ]
    subtotal = sum(amount for _, _, amount in lines)
    total = (subtotal * Decimal("0.90")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return lines, subtotal, total


def report(path, lines, subtotal, total, metrics, checks, draft):
    """Render the observed results using a local, self-contained HTML template."""
    rows = "".join(
        f"<tr><td>{escape(name)}</td><td>{count}</td><td>${value:.2f}</td></tr>"
        for name, count, value in lines
    )
    events = "".join(
        f"<tr><td><code>{escape(tool_name)}</code></td><td>{decision.title()}</td>"
        f"<td>{count} saved</td><td><b>Pass</b></td></tr>"
        for tool_name, decision, count in checks
    )
    template = (ROOT / "sales_report.html").read_text(encoding="utf-8")
    rendered = template.format(
        rows=rows,
        events=events,
        subtotal=subtotal,
        total=total,
        draft=escape(draft["body"]),
        **metrics,
    )
    path.write_text(rendered, encoding="utf-8")
    print(f"Report saved to {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Write a local HTML results page")
    options = parser.parse_args()
    # Use a disposable database and mailbox even in a checkout with existing drafts.
    for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        os.environ[key] = "false"
    from deepagents import create_deep_agent
    from deepagents.backends import FilesystemBackend
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage, ToolMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    class Script(BaseChatModel):
        """One predetermined tool call, then stop. No model request."""

        action: str
        arguments: dict

        @property
        def _llm_type(self):
            return "offline-script"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, **kwargs):
            if isinstance(messages[-1], ToolMessage):
                reply = AIMessage(content="Finished")
            else:
                reply = AIMessage(
                    content="",
                    tool_calls=[
                        {"name": self.action, "args": self.arguments, "id": "call-" + self.action}
                    ],
                )
            return ChatResult(generations=[ChatGeneration(message=reply)])

    sys.path[:0] = [str(APP), str(APP / "mcp")]
    models = ModuleType("models")
    models.model = models.strong_model = Script(action="unused", arguments={})
    sys.modules["models"] = models
    import mail_store
    import mock_mail_server as mail
    from subagents import build_subagents
    from tools import sql

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        sql.DB_PATH = work / "chinook.db"
        shutil.copyfile(APP / "data" / "chinook.db", sql.DB_PATH)
        sql._RO_URI = sql.DB_PATH.as_uri() + "?mode=ro"
        mail_store._STORE_PATH = work / "mail.json"
        backend = FilesystemBackend(root_dir=str(work), virtual_mode=True)
        request = mail.mail_read_message("msg-1")
        check(
            all(
                item in request["body"]
                for item in ("40 Rock tracks", "25 Metal tracks", "10 of your best-selling")
            ),
            "The sample request has changed",
        )
        print("Northern Lights Cafes  /  " + request["subject"])
        with closing(sqlite3.connect(sql._RO_URI, uri=True)) as db:
            lines, subtotal, total = quote(db)
        for label, count, amount in lines:
            print(f"  {label:14} {count:2} tracks   ${amount:.2f}")
        print(f"  Subtotal ${subtotal:.2f}   |   10% off   |   Total ${total:.2f}")
        check(total == Decimal("66.83"), "Unexpected quote total")
        result = json.loads(
            sql.query_chinook.invoke(
                {
                    "sql": """
            SELECT COUNT(DISTINCT c.CustomerId) customers, COUNT(i.InvoiceId) invoices,
                   ROUND(SUM(i.Total), 2) revenue
            FROM Customer c LEFT JOIN Invoice i USING (CustomerId) WHERE c.SupportRepId = 3
        """
                }
            )
        )[0]
        check(
            result == {"customers": 21, "invoices": 146, "revenue": 833.04},
            "Expected a fresh copy of the course database",
        )
        print(
            "  Jane Peacock  /  {customers} customers, {invoices} invoices, ${revenue:.2f}".format(
                **result
            )
        )
        check(
            "error"
            in json.loads(sql.query_chinook.invoke({"sql": "UPDATE Customer SET City = City"})),
            "The read-only tool should reject an UPDATE",
        )
        print("PASS  Read-only SQL blocked an UPDATE")

        def customer_count():
            with closing(sqlite3.connect(sql._RO_URI, uri=True)) as db:
                return db.execute(
                    "SELECT COUNT(*) FROM Customer WHERE Email = ?", (email,)
                ).fetchone()[0]

        def draft_count():
            return len(mail_store.load_store()["drafts"])

        email = "morgan.vale@northern-lights-cafes.example"
        check(email in request["from"], "Unexpected sender")
        actions = [
            (
                "chinook-analyst",
                "add_customer",
                dict(
                    first_name="Morgan",
                    last_name="Vale",
                    email=email,
                    company="Northern Lights Cafes",
                ),
                customer_count,
            ),
            (
                "inbox-manager",
                "mail_create_draft",
                dict(
                    to=email,
                    subject="Re: " + request["subject"],
                    body=f"Hi Morgan, the 75 tracks come to ${total:.2f} after a 10% discount.",
                ),
                draft_count,
            ),
        ]
        checks = []
        for specialist, name, args, count_rows in actions:
            specs = build_subagents(
                backend, enable_search=False, mail_tools=[tool(mail.mail_create_draft)]
            )
            spec = next(item for item in specs if item["name"] == specialist)
            spec["model"] = Script(action=name, arguments=args)
            graph = create_deep_agent(
                model=Script(
                    action="task", arguments={"subagent_type": specialist, "description": name}
                ),
                backend=backend,
                subagents=[spec],
                checkpointer=InMemorySaver(),
            )
            for decision in ("reject", "approve"):
                config = {"configurable": {"thread_id": f"{name}-{decision}"}}
                state = graph.invoke({"messages": [("user", name)]}, config)
                interrupts = state.get("__interrupt__", [])
                check(len(interrupts) == 1, f"Missing {name} approval interrupt")
                info = interrupts[0].value
                check(info["action_requests"][0]["name"] == name, "Unexpected gated tool")
                check(count_rows() == 0, f"{name} wrote before approval")
                resume = Command(resume={"decisions": [{"type": decision}]})
                final = graph.invoke(resume, config)
                check(not final.get("__interrupt__"), "Unexpected second interrupt")
                actual = count_rows()
                check(actual == int(decision == "approve"), f"Wrong write count after {decision}")
                checks.append((name, decision, actual))
                print(f"PASS  {name:18}  paused  ->  {decision:7}  ->  {actual} saved")
        draft = mail_store.load_store()["drafts"][0]
        check(draft["to"] == email and draft["body"] == actions[1][2]["body"], "Unexpected draft")
        print("PASS  Verified recipient and quote in the mock draft. No email sent.")
        if options.report:
            output = APP / "outputs"
            output.mkdir(exist_ok=True)
            report(output / "demo.html", lines, subtotal, total, result, checks, draft)


if __name__ == "__main__":
    main()
