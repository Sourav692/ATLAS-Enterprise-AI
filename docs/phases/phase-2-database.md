# Phase 2: Database layer

## Goal

The Render PostgreSQL database holds the five tables the app reads and writes, and the app can connect to it.

## Files

- `infra/schema.sql`: table and index definitions
- `app/db.py`: connection helper and the `audit()` function
- `scripts/init_db.py`: runs the schema and checks the result

## Tables

| Table             | Holds                                                                                                                                   |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `documents`     | One row per upload: tenant, owner, `allowed_groups`, S3 key, status (`pending`, `processing`, `ready`, `failed`, `retired`) |
| `chat_messages` | Conversation history, used as short-term memory                                                                                         |
| `approvals`     | HITL requests and the reviewer's decision                                                                                               |
| `feedback`      | Thumbs up or down (`-1` to `1`) with a note                                                                                         |
| `audit_events`  | Actor, tenant, action and JSON detail for every sensitive action                                                                        |

## Steps

1. Activate the environment: `source .venv/bin/activate`
2. Create the tables:
   ```bash
   python scripts/init_db.py
   ```

   The schema uses `CREATE TABLE IF NOT EXISTS` and has no `DROP`, so you can rerun it safely.
3. Optional: connect with VS Code SQLTools (see `docs/2. Render_PostgreSQL_VSCode_SQLTools_Setup.md`) and browse the tables.

## Deliverables

| #   | Deliverable                 | How to check it                                                                                                     |
| --- | --------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| 2.1 | Five tables in the database | `init_db.py` prints `SUCCESS: Database ... verified 5 tables.`                                                  |
| 2.2 | Indexes for tenant lookups  | `\di` shows `documents_acl_idx`, `audit_tenant_time`, `approvals_tenant_idx`, `chat_messages_session_idx` |
| 2.3 | App-to-database connection  | Phase 6 `/health/ready` returns status ready                                                                      |

## Watch out for

- `gen_random_uuid()` in the `approvals` table needs PostgreSQL 13 or later. Render provides that.
- If the script hangs, Render may have suspended a free-tier database. Open the dashboard and wake it.
