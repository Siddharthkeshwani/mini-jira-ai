# FastAPI and React starter

The `backend/` package owns request validation, database access, application logic, and model provider calls. The React code in `frontend/src/` renders the interface and uses relative `/api` URLs. Vite forwards these requests to FastAPI during development.

## Run locally

Use Python 3.11 or later and Node.js 20.19+ on Node 20, or Node.js 22.12 or later.

From the project root in PowerShell, create the backend environment and start FastAPI.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

On macOS or Linux, use `python3` to create the environment and `.venv/bin/python` to run the subsequent commands.

In a second terminal, start the frontend.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Use `npm` on macOS or Linux. Open `http://localhost:5173` for the project board or `http://127.0.0.1:8000/docs` for the FastAPI documentation.

## Connect PostgreSQL

Apply `backend/schema.sql` in the Supabase SQL Editor. Copy `.env.example` to `.env` in the project root, set `DATABASE_URL` to the PostgreSQL connection string from Supabase, and restart FastAPI. Use the direct connection or the session pooler for a persistent backend. [Supabase connection guide](https://supabase.com/docs/guides/database/connecting-to-postgres)

| Collection path | Item path |
| --- | --- |
| `/api/projects` | `/api/projects/{project_id}` |
| `/api/tickets` | `/api/tickets/{ticket_id}` |
| `/api/tickets/{parent_id}/subtasks` | `/api/tickets/{parent_id}/subtasks/{subtask_id}` |
| `/api/tickets/{ticket_id}/comments` | `/api/tickets/{ticket_id}/comments/{comment_id}` |

Collections support `GET` and `POST`. Items support `GET`, `PATCH`, and `DELETE`. Subtasks inherit their parent's project. To reparent or detach a subtask, update `parent_id` on its ticket item URL.

`GET /api/tickets` accepts `limit` (default 50, maximum 100), `offset` (default 0), and optional `project_id`, `status`, and `parent_id` filters. It returns `items`, `limit`, `offset`, and `has_more`, with newest tickets first.

## Authenticate API requests

Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in `.env` and restart FastAPI. The publishable key can be a legacy anon key. Sign in to the board with an existing Supabase email/password account. The browser sends these requests to FastAPI, which exchanges credentials with Supabase and keeps the refresh token in an HttpOnly cookie.

For direct API calls, send the signed-in user's Supabase access token in `Authorization: Bearer <access_token>` for all ticket, subtask, and comment routes and for `DELETE /api/projects/{project_id}`. FastAPI uses Supabase's public signing keys for ES256 and RS256 tokens. Set `SUPABASE_JWT_SECRET` only if your project still issues legacy HS256 user tokens. [Supabase signing keys](https://supabase.com/docs/guides/auth/signing-keys)

A project owner is the user whose ID matches `projects.created_by`. To grant admin access, set the signed `user_role` claim to `admin` through a Supabase Custom Access Token Hook, or set the user's server-managed `app_metadata.role` to `admin`. When both are present, `user_role` takes precedence. [Supabase custom claims](https://supabase.com/docs/guides/api/custom-claims-and-role-based-access-control-rbac)

## Use the board

Select a project or create one, then add a ticket from the board header or from a lane. Open a ticket to change its status, add or complete subtasks, and post comments. Open a subtask by its title to see its own subtasks and comments.

## Draft tickets with AI

For an existing database, apply `backend/migrations/001_ticket_priority.sql`. Fresh databases get the priority column from `backend/schema.sql`.

Apply `backend/migrations/002_ai_draft_limits.sql` to existing databases for the shared limit of 20 drafts per signed-in user in a rolling hour. Each request counts once, including requests that need up to two provider retries. Each attempt has a 10-second timeout. If drafting fails, the form stays editable for manual ticket creation.

Set `GROQ_API_KEY` in the backend environment and restart FastAPI. `GROQ_MODEL` defaults to `llama-3.3-70b-versatile`, which requires eligible Enterprise access. Set `GROQ_MODEL` to a model your account can use, such as `openai/gpt-oss-120b`, if needed. [Groq model availability](https://console.groq.com/docs/deprecations)

In **New ticket**, enter one line under **Rough note** and select **AI Draft**. Review or edit the title, description, priority, and subtasks, then select **Create ticket** to save them together. The authenticated `POST /api/ai/draft-ticket` endpoint accepts `{"note":"…"}` and returns `title`, `description`, `priority`, and `subtasks`. Priority is `low`, `medium`, or `high`, and `subtasks` is an array of three to five strings.

`POST /aps/as/draft-ticket` serves the same authenticated operation and shares its per-user limit.

## Request logs and AI evals

FastAPI writes one JSON record per HTTP request with `request_id`, `latency_ms`, and `status`. Responses sent by the app include `X-Request-ID`. Use Uvicorn's `--no-access-log` option for JSON-only access records.

Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to enable AI tracing. Use `LANGFUSE_BASE_URL` for your Langfuse region or self-hosted instance. Each provider attempt records its model, attempt number, outcome, and request ID. Prompt text, ticket content, and credentials stay out of the traces.

Install `backend/requirements-dev.txt` and run `python -m pytest backend/tests/test_evals.py`. The ten cases run against a mock provider by default. Set `RUN_GROQ_EVALS=1` with `GROQ_API_KEY` and a supported `GROQ_MODEL` to send the same test notes to Groq and evaluate live output.

## Enable text generation

Copy `.env.example` to `.env` in the project root. Set `LLM_BASE_URL` to the base URL of an OpenAI-compatible Chat Completions provider, typically ending in `/v1`, and set `LLM_MODEL` to one of its supported text models. Fill `LLM_API_KEY` if the provider requires a bearer token. Restart FastAPI after editing the file. The health endpoint and frontend work with the example left blank.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Reports API status, database connectivity, and whether a model is configured. |
| `POST /api/generate` | Accepts `{ "prompt": "…" }` and returns `{ "text": "…" }`. |

The backend reads `.env` or process environment variables. Git ignores `.env` and environment-specific variants. Keep provider credentials in the backend environment.

## Deploy on Vercel

Use the repository root as the Vercel project root and set the backend environment variables in Vercel. The root `requirements.txt` lists the backend Python dependencies directly for Vercel. Keep it in sync with `backend/requirements.txt`. Vercel Services sends `/api` and `/api/*` to `api/index.py` with their original paths. The Vite service serves built assets directly and falls back to `index.html` on client-side routes. [Vercel Services routing](https://vercel.com/docs/services/routing)

## Serve the frontend build

Run `npm.cmd run build` from `frontend/` (`npm run build` on macOS or Linux). Start FastAPI from the project root using the command above without `--reload`. FastAPI serves the built frontend and `/api` together on `http://127.0.0.1:8000`.
