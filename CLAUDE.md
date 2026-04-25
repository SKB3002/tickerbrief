# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Database setup (run once)
psql -U postgres -c "CREATE DATABASE financeops;"
psql -U postgres -d financeops -f db/schema.sql
psql -U postgres -d financeops -f db/seed.sql

# Install dependencies
pip install -r requirements.txt

# Run the Streamlit UI
streamlit run api/app.py

# Run evaluation tests
python eval/run_eval.py

# Run a single test case (modify run_eval.py index or filter by name)
python -c "import json; from agents.orchestrator import run_multi_agent_system; tc = json.load(open('eval/test_cases.json'))[0]; print(run_multi_agent_system(tc['query']))"
```

## Architecture

This is a **multi-agent finance operations system** built with Python. Users submit natural-language queries (with optional PDF/CSV uploads) via a Streamlit UI; a pipeline of specialized agents handles the request and produces an auditable decision.

### Agent Pipeline

The pipeline is orchestrated sequentially by `agents/orchestrator.py::run_multi_agent_system()`, which manages the shared `AgentState` dict (defined in `graph/state.py`) and calls each agent in order:

1. **Memory Agent** (`agents/memory_agent.py`) — loads short-term session context and, with user consent, long-term persistent memory from PostgreSQL
2. **Ingestion Agent** (`agents/ingestion_agent.py`) — parses the query to extract intent signals (`needs_live_data`, `mentions_invoice`, `mentions_vendor`)
3. **File Parser** (via `tools/file_tools.py`) — if a document was uploaded, parses PDF (PyPDF2) or CSV (pandas)
4. **Web Agent** (`agents/web_agent.py`) — if `needs_live_data`, fetches from the web via DuckDuckGo (`tools/web_tools.py`)
5. **DB Query Agent** (`agents/db_query_agent.py`) — reads invoice/vendor data from PostgreSQL (`tools/sql_tools.py`)
6. **Validation Agent** (`agents/validation_agent.py`) — cross-checks extracted data against expected sources
7. **Visualization Agent** (`agents/visualization_agent.py`) — generates bar/line charts via matplotlib (`tools/chart_tools.py`) if requested
8. **Risk Agent** (`agents/risk_agent.py`) — scores confidence, sets `escalation_required` flag
9. **DB Control Agent** (`agents/db_control_agent.py`) — if a write is needed, *proposes only* — never executes without explicit user confirmation
10. **Audit Agent** (`agents/audit_agent.py`) — appends an immutable record to the `audit_logs` PostgreSQL table for every action

Every agent receives the full `AgentState`, mutates its relevant fields, and calls `audit_agent.log_event()` before returning state.

### Key Design Constraints

- **No auto-execution of DB writes**: `db_control_agent` proposes writes; the UI/caller must explicitly confirm before `sql_tools.execute_write()` runs.
- **Memory consent gate**: `memory_agent` only persists to `persistent_memory` table when `persist_memory=True` is passed by the user.
- **Escalation flag**: If `risk_agent` sets `escalation_required=True`, the system surfaces this to the user instead of silently continuing.

### Database Schema (PostgreSQL, database: `financeops`)

```
vendors           — vendor_id, name, gst_number, risk_level
invoices          — invoice_id, vendor_id, amount, currency, invoice_date, status
persistent_memory — memory_id, key, value, source
audit_logs        — log_id, run_id, agent_name, action, input_data, output_data, created_at
```

Connection defaults: `host=localhost port=5432 user=postgres password=postgres`. These are currently hardcoded in each agent — no `.env` loading exists yet.

### Entry Points

- **UI**: `api/app.py` — Streamlit app. Calls `financeops_graph.invoke(initial_state)` from `graph/graph.py` (⚠️ this file is missing; the functional path goes through `agents/orchestrator.py` directly).
- **Programmatic**: `agents/orchestrator.py::run_multi_agent_system(query, uploaded_file=None, persist_memory=False)`
- **Evaluation**: `eval/run_eval.py` loads `eval/test_cases.json` (5 scenarios: happy path, live data, missing data, corrupt doc, unauthorized write)

### Known Gap

`graph/graph.py` is imported by `api/app.py` but does not exist. It should define a LangGraph `StateGraph` wiring the nodes from `graph/nodes.py` into a directed graph with edges matching the sequential pipeline in `orchestrator.py`. Until it exists, the Streamlit UI will fail at import; use `orchestrator.py` directly for testing.
