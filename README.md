# Bytechat

A single-user coding chat for local development. React calls FastAPI over HTTP.
FastAPI reads and writes Supabase PostgreSQL through the official Python SDK
and sends each conversation to Qwen2.5-Coder 3B through Ollama.

Inference runs locally. Messages, including code you paste, go to your configured
Supabase project. The API has no login or per-user isolation. Anyone who can
reach it can read, edit and delete chats. Keep it on loopback. CORS only
limits browser access and does not authenticate clients.

## 1. Set up Supabase

Create a project, enable the Data API for the public schema and open SQL Editor.
Run this block once in a fresh project. It creates two tables and a trigger.
The server role gets explicit [Data API grants](https://supabase.com/docs/guides/api/securing-your-api).
RLS is enabled with no browser policies. PostgreSQL stores timestamptz instants
in UTC and displays them using the connection time zone.

```sql
begin;

create table public.chat_sessions (
  id uuid primary key default gen_random_uuid(),
  title text not null default 'New chat' check (length(trim(title)) between 1 and 120),
  model_name text not null,
  status text not null default 'active',
  started_at timestamptz not null default now(),
  last_activity_at timestamptz not null default now(),
  ended_at timestamptz,
  metadata jsonb not null default '{}'::jsonb
);

create table public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.chat_sessions(id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'system')),
  content text not null check (length(trim(content)) > 0),
  model_name text,
  created_at timestamptz not null default now(),
  metadata jsonb not null default '{}'::jsonb
);

create index sessions_activity on public.chat_sessions(last_activity_at desc, id);
create index messages_history on public.chat_messages(session_id, created_at, id);

create function public.touch_chat_session() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  update public.chat_sessions
  set last_activity_at = greatest(last_activity_at, new.created_at),
      title = case when title = 'New chat' and new.role = 'user'
                    and not exists (
                      select 1 from public.chat_messages
                      where session_id = new.session_id and role = 'user' and id <> new.id
                    )
                   then left(regexp_replace(trim(new.content), '\s+', ' ', 'g'), 60)
                   else title end
  where id = new.session_id;
  return new;
end;
$$;

create trigger message_activity after insert on public.chat_messages
for each row execute function public.touch_chat_session();

alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;
revoke all on public.chat_sessions, public.chat_messages from public, anon, authenticated;
grant select, insert, update, delete on public.chat_sessions, public.chat_messages to service_role;
commit;
```

The trigger updates activity in the same transaction as each insert. It
uses up to 60 characters of the first user prompt as the default chat title.
Deleting a session permanently removes its messages.

## 2. Install Ollama and download the model

Install [Ollama for Windows](https://ollama.com/download/windows) or choose
your OS on the download page. Launch Ollama. If the background service is
not running, run `ollama serve` in a separate terminal.

```powershell
ollama pull qwen2.5-coder:3b
ollama list
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

Check for the exact [3B model tag](https://ollama.com/library/qwen2.5-coder:3b).
The API checks availability at startup and never downloads a model itself.

## 3. Configure and run locally

Run PowerShell from the repository root with Python 3.12+ and a recent Node 22
or newer installed. Create the local configuration once.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Edit the ignored `backend/.env` before starting the API.

| Variable | Value or purpose |
| --- | --- |
| APP_NAME | API title, defaults to AI Chat Application |
| APP_ENV | Environment label, defaults to development, reserved for deployment use |
| SUPABASE_URL | Project URL from Supabase Connect, without /rest/v1 |
| SUPABASE_KEY | Backend-only secret or service-role key from API Keys |
| OLLAMA_BASE_URL | **Set to http://127.0.0.1:11434 for local use.** The example uses http://ollama:11434 for service DNS. |
| OLLAMA_MODEL | qwen2.5-coder:3b |
| FRONTEND_ORIGIN | Exact browser origin, normally http://localhost:5173, no trailing slash |
| VITE_API_URL | Optional frontend variable, defaults to http://localhost:8000. Set in the frontend shell or frontend/.env.local. |

Never put the Supabase key in a VITE variable, frontend file, image or Git.
Environment variables already set in the shell take precedence over the backend file.

Start the API from the root. The package path keeps the local
`backend/supabase.py` separate from the installed `supabase` SDK.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal from the root run the UI.

```powershell
Set-Location frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

Open [Bytechat](http://localhost:5173) and [interactive API docs](http://localhost:8000/docs).
If the ports are occupied, use API port 8017 and UI port 5187 instead.
Set FRONTEND_ORIGIN to http://localhost:5187 and VITE_API_URL to
http://127.0.0.1:8017 before starting the corresponding processes.

## How chat works

- Each FastAPI lifespan creates a fresh session UUID after initializing Supabase
  and checking Ollama. Use one worker. Reloads and extra workers each create
  their own startup session. Missing credentials or a failed insert stop startup.
  Ollama outages leave saved conversations accessible.
- The browser opens the startup session and loads its messages and the
  activity-sorted sidebar. If you delete that session, current returns 404
  until restart. The UI falls back to the most recent remaining session.
- Enter sends, Shift+Enter adds a line. The server reads the selected session's
  ordered history for every send, saves the prompt, calls Ollama /api/chat
  with role and content pairs, then saves a successful reply. Failed generation
  leaves the prompt available. A second send creates a new user message.
- After an edit or deletion, the next request rebuilds context from the revised
  database history. Later replies remain as originally generated. Delete stale
  replies manually if they should no longer influence the conversation.
- Use one send at a time per session. The UI disables duplicate sends while
  waiting. Independent clients can still submit overlapping requests.

### File guide

| File | Responsibility |
| --- | --- |
| backend/main.py | Lifespan, CORS, validation, routes and HTTP errors |
| backend/supabase.py | Environment loading and reusable SDK client lifecycle |
| backend/functions.py | Session and message CRUD, ordered pagination and database errors |
| backend/ollama.py | Model discovery, health, generation and timeouts |
| frontend/src/main.jsx | React entry point |
| frontend/src/App.jsx | Selected session, server synchronization, errors and connection polling |
| frontend/src/services/api.js | HTTP requests and error parsing |
| frontend/src/components/Sidebar.jsx | History, session controls and connection indicators |
| frontend/src/components/ChatWindow.jsx | Prompt examples, scrolling and pending replies |
| frontend/src/components/Message.jsx | Timestamped message, editing and deletion |
| frontend/src/components/ChatInput.jsx | Draft, keyboard controls and submission |
| frontend/src/index.css and App.css | Shared styling and responsive layout |

## API

IDs are UUIDs. Send JSON bodies. Lists are arrays and successful reads return 200.

| Method and path | Body or result |
| --- | --- |
| GET / | Application greeting |
| GET /health | Backend liveness, independent of model health |
| POST /sessions | Optional `{"title":"Debugging"}`, returns session with 201 |
| GET /sessions | Sessions by descending activity |
| GET /sessions/current | This process's startup session |
| GET /sessions/{session_id} | Session details |
| PATCH /sessions/{session_id} | `{"title":"New title"}`, 1 to 120 characters |
| DELETE /sessions/{session_id} | Deletes session and messages, 204 |
| POST /sessions/{session_id}/chat | `{"message":"Explain volumes"}` returns session_id, user_message, assistant_message and model |
| GET /sessions/{session_id}/messages | Oldest first |
| PATCH /messages/{message_id} | `{"content":"Edited text"}` returns the updated record |
| DELETE /messages/{message_id} | Deletes one message, 204 |
| GET /model/health | model, reachable and installed flags, including offline state |
| GET /model/list | Installed model names |
| GET /model/current | Configured model name in the model field |

Errors include a detail field. Expect 422 for invalid input, 404 for missing
records, 502 for invalid or rejected model responses, 503 for a database or
connection failure and 504 for an Ollama timeout.

## Tests outside Docker

From the root, install pytest separately from the runtime dependencies.

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q test_chat.py
Set-Location frontend
npm run lint
npm run build
```

The root test file uses FastAPI TestClient, a mocked Supabase HTTP transport
and mocked Ollama requests. No credentials or downloaded model are required.
To check live persistence after setup, send a message, restart the API, open
the previous chat and verify both messages remain. Delete that test chat
and confirm its rows disappear from both tables in Supabase.

## Manual Docker exercise

The existing files still describe the starter app. **Make the following changes
yourself before building.** In particular, the existing backend copies the
entire context and its ignore file does not exclude .env.

1. **backend/dockerfile** - Keep the Python base and dependency installation.
   With /app as the working directory, copy only the four Python files into
   /app/backend/ and launch `uvicorn backend.main:app --host 0.0.0.0 --port 8000`.
   The current flat main:app command cannot resolve relative imports.
   Add .env and .env.* to backend/.dockerignore to exclude secrets from
   the build context. Inject secrets only at runtime.
2. **backend/compose.yaml** - Keep the api service, require its backend .env
   and set OLLAMA_BASE_URL to http://ollama:11434. Add an ollama service using
   [ollama/ollama](https://docs.ollama.com/docker) on the same backend network.
   Declare a named volume such as ollama_data and mount it at /root/.ollama.
   The API resolves ollama by service name. No host Ollama port is needed.
   Bind the API's published port to 127.0.0.1. Wait for Ollama readiness
   or check model health after startup. A container has a separate model store.
3. **frontend/dockerfile** - Keep the Node image and Vite host binding for
   development. Use npm ci after copying both package files, then copy the
   frontend sources. Ensure port 5173 matches Compose. For a production build,
   supply VITE_API_URL before npm run build and serve dist with a static server.
4. **frontend/compose.yaml** - Publish 5173 on loopback. Pass the browser-facing
   API URL, normally http://localhost:8000, to Vite. Match FRONTEND_ORIGIN on
   the API. The browser communicates through published ports. The two existing
   networks may stay separate. For a future server-side Vite proxy, join the
   frontend and api services to the same [external network](https://docs.docker.com/compose/how-tos/networking/)
   and target http://api:8000 from that proxy.

After your edits, these are example commands for you to run from the root.
Choose a stable Compose project name for each stack so the volume is reused.

```powershell
docker compose -f backend/compose.yaml up -d ollama
docker compose -f backend/compose.yaml exec ollama ollama pull qwen2.5-coder:3b
docker compose -f backend/compose.yaml up -d --build --force-recreate api
docker compose -f frontend/compose.yaml up -d --build --force-recreate frontend
docker compose -f backend/compose.yaml logs --tail 100 api ollama
docker compose -f frontend/compose.yaml logs --tail 100 frontend
```

The build flag refreshes images and force-recreate replaces the selected
containers. Add -f after logs to follow output. Keep the named volume and
avoid down -v or pruning it. Chats remain in the configured Supabase project
across rebuilds. Back up the database separately from the model volume.
