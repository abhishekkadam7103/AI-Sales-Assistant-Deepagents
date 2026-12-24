# Chinook AI Sales Assistant

**Can a sales rep delegate a quote without giving an AI permission to write customer records or send email?** This project explores that question with a music catalogue, a mock inbox and two human approval steps.

[Run the demo](#run-the-demo) · [Explore the agent](python/m5/sales_assistant/agent.py) · [View my certificate](https://academy.langchain.com/certificates/hevwfzisvp)

**Abhishek Kadam** · GTM engineering · Python, LangChain Deep Agents, LangGraph, SQLite and MCP

## From a customer email to a quote

Northern Lights Cafes [asks for a quote](python/m5/sales_assistant/mcp/seeds/incoming_rfq.json) for 40 Rock tracks, 25 Metal tracks and 10 best sellers. Some best sellers are also Rock or Metal. The demo reserves the top ten first, then fills the other two groups with distinct tracks. That gives the customer **75 unique tracks**.

![Offline quote report for Northern Lights Cafes showing 75 tracks, a $74.25 subtotal and a $66.83 total after a 10% discount](quote.jpg)

The demo uses the catalogue prices in SQLite. It breaks sales ties by track ID and applies the [playbook’s](python/m5/sales_assistant/skills/rfq-quote/SKILL.md) suggested 10% volume discount. It rounds the final amount once, half up to the nearest cent. These are sample prices for a fictional order.

## What I added

This is a guided project from [LangChain Academy’s Introduction to Deep Agents](https://academy.langchain.com/courses/foundation-introduction-to-deepagents). The [original Module 5 project](https://github.com/langchain-ai/lca-deepagents/tree/main/python/m5/sales_assistant) provides the agent, specialists, playbooks, mock mail server, approval rules and Chinook database.

- I [configured the Python models](https://github.com/abhishekkadam7103/AI-Sales-Assistant-Deepagents/pull/1) to use OpenAI’s Responses API for the coordinator and specialists.
- I added a [repeatable Python demo](sales_demo.py) that prices the sample order, checks territory revenue and tests both approval points using disposable data.
- I added an [HTML report](sales_report.html) so reviewers can inspect the quote and the results of each decision without an API key.

## Run the demo

Use [uv](https://docs.astral.sh/uv/) and Python 3.11–3.14. The first run downloads the locked dependencies. Run this in a fresh checkout so the sample database matches the expected figures.

```bash
git clone https://github.com/abhishekkadam7103/AI-Sales-Assistant-Deepagents.git
cd AI-Sales-Assistant-Deepagents
uv run --frozen --project python python sales_demo.py --report
```

Open `python/m5/sales_assistant/outputs/demo.html` in a browser. Omit `--report` for terminal output only. The demo exits with an error if a check fails. It uses a temporary copy of SQLite and a temporary mailbox.

### What happens if the rep says no?

The test runs the course specialists through Deep Agents with scripted tool calls and decisions. It checks the database and mailbox **before resuming** each paused tool and again after the decision. A rejection should leave zero new records. Approval should create exactly one.

![Four passing approval tests for adding a customer and saving a draft. Reject saves zero records and approve saves one for each tool.](approvals.jpg)

The demo also checks that the read-only SQL tool rejects an update and that the saved draft contains the expected recipient and price. It calls the mock mail function locally. The screenshots show the offline test report. Model reasoning, live API responses and the edit decision remain untested.

## How the live assistant works

```mermaid
flowchart TD
    A["Sales rep"] --> B["Sales assistant"]
    B --> C["Inbox manager"]
    B --> D["Chinook analyst"]
    B --> E["Quote reviewer"]
    C --> F["Mock mail via MCP"]
    D --> G["SQLite catalogue"]
    E --> H["Check prices and arithmetic"]
    C -->|Save draft| I{"Human review"}
    D -->|Add customer| I
    I -->|Approve or edit| J["Save the reviewed change"]
    I -->|Reject| K["Skip the write"]
```

The [coordinator](python/m5/sales_assistant/agent.py) selects a playbook and delegates to [specialists](python/m5/sales_assistant/subagents.py). QuickJS handles quote arithmetic. The inbox manager can save a draft after review. The mock server has no send tool.

| Workflow | Try asking the assistant | Output |
| --- | --- | --- |
| [Quote](python/m5/sales_assistant/skills/rfq-quote/SKILL.md) | “Prepare a quote for Northern Lights Cafes from the inbox.” | Reviewed draft and quote ledger |
| [Territory report](python/m5/sales_assistant/skills/territory-report/SKILL.md) | “Show Jane’s revenue, top customers and sales by genre.” | Markdown report and chart |
| [Newsletter](python/m5/sales_assistant/skills/weekly-newsletter/SKILL.md) | “Research our top genres for this week’s newsletter.” | HTML newsletter with optional Tavily research |

<details>
<summary><strong>Run the live assistant with OpenAI</strong></summary>

1. From the repository root, run `cd python` and `uv sync --frozen`. The course recommends WSL on Windows.
2. Follow the [environment setup](python/README.md#setup) to create `python/.env`. Set `OPENAI_API_KEY` for this fork and configure LangSmith as described there. Add `TAVILY_API_KEY` for web research. Keep credentials out of Git.
3. Check both active model names in [models.py](python/models.py) against your account’s access. These settings are shared across Python lessons. Live calls can incur provider charges.
4. In two terminals, each starting at the repository root, run the following commands. Use a fresh checkout for live experiments because approved writes can change the local database and mailbox.

**Terminal 1 · Start the mock mail server**

```bash
cd python/m5/sales_assistant
uv run --frozen python mcp/mock_mail_server.py
```

**Terminal 2 · Start LangGraph after the mail server is listening on port 5002**

```bash
cd python/m5/sales_assistant
uv run --frozen langgraph dev
```

Open the Studio link printed by LangGraph, select the `agent` graph and try a prompt from the table. Review each requested write. Stop both processes with Ctrl+C when done.

</details>

## What I learned

A useful approval test checks the saved data. A pause in the chat alone cannot tell me whether a tool has already changed a record. I also learned to check which products a quote covers. Overlapping categories can cause double counting even when the arithmetic is correct.

---

[Abhishek Kadam on LinkedIn](https://www.linkedin.com/in/abhishek-kadam-59b0bb25b/) · [LangChain Academy certificate · 23 December 2026](https://academy.langchain.com/certificates/hevwfzisvp)

**Original course resources** · [Python](python/) · [TypeScript](typescript/) · [Lesson sources](thinkific/) · [Agent Chat UI](agent-chat-ui/)
