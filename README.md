# SENIMDI CONSULTING AI Assistant

A compact MVP for customer intake and manager lead handling. The customer page provides a Russian/Kazakh rule-based chat, FAQ answers from an editable JSON knowledge base, and a one-question-at-a-time application flow. Optional OpenAI responses are grounded in that knowledge base. Completed applications are stored in SQLite. A separate manager dashboard supports password-gated search, filtering, details, status changes, and basic lead counts.

## Requirements

- Python 3.11 or newer (the project was initialized with Python 3.13.7).
- Windows PowerShell, macOS Terminal, or a Linux shell.

## Install and run locally

From the project root:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `MANAGER_PASSWORD` to a unique password. OpenAI is optional. Start the app:

```powershell
uvicorn app.main:app --reload
```

Open the customer chatbot at <http://127.0.0.1:8000/> and the manager dashboard at <http://127.0.0.1:8000/dashboard>. The database is created automatically at `data/senimdi.db`. API documentation is available at <http://127.0.0.1:8000/docs>.

For macOS/Linux, create and activate the environment using `python3 -m venv .venv` and `source .venv/bin/activate`; copy `.env.example` to `.env` with `cp .env.example .env`.

## OpenAI setup

Set `OPENAI_API_KEY` in `.env` to your key and optionally change `OPENAI_MODEL` (default `gpt-4o-mini`). Never commit `.env`. Without a key, or if the OpenAI request fails, the chatbot continues using rules, FAQ answers, application intake, and a manager handoff for unknown questions. AI answers use only the contents of `data/knowledge_base.json` and are instructed not to invent terms or promise approval.

## Manager access

Set a non-empty `MANAGER_PASSWORD` in `.env`, restart the server, then visit `/dashboard`. Lead listing, detail, status update, and dashboard-stat APIs require the manager password in `X-Manager-Password`; the dashboard sends it only from the browser session. Lead creation remains public by design for chatbot intake. If the password is unset, manager APIs return 401.

This MVP is intended for a trusted local demonstration. Before public deployment, add HTTPS and a hardened authentication/session arrangement, rate limiting, operational logging, and appropriate privacy notices and retention controls.

## Knowledge and business claims

Edit `data/knowledge_base.json` to change approved answers without changing Python code. The advertised financing without turnover (up to 25 million KZT), Damu amount (up to 20 million KZT), rates (8% urban / 7% rural), and requirements (more than one year operating, good credit history, eligible activity and OKED) are preliminary marketing claims based on Instagram material. They are marked as requiring business-owner confirmation. The chatbot labels them preliminary and asks customers to confirm current terms with a manager. Confirm these claims before any public launch.

Lead priority is internal administrative triage only, not official bank scoring or a creditworthiness decision. The intake never asks for IIN, bank card information, passwords, or sensitive documents.

## Tests

```powershell
pytest -q
```

The automated tests cover application submission and persistence, status updates, invalid input, protected manager endpoints, and chatbot fallback when no OpenAI key is configured.

## Render demonstration deployment

The application entry point is `app.main:app`. In Render, create one **Web Service** from the repository with:

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/health`
- **Instances/workers:** keep one service instance and the default single Uvicorn worker. The reminder scheduler runs inside the app process and must not run in multiple workers or instances.

Attach a Persistent Disk to the service in Render and set its mount path to `/var/data`. Add `DATABASE_PATH=/var/data/senimdi.db` in the service environment. The app creates the parent directory if needed. Do not copy the local `data/senimdi.db` to the public service; its database is created on the mounted disk at startup. Keep the disk attached to the same single service instance.

Set `MANAGER_PASSWORD` to a new, strong demo password in Render's environment settings. Optionally add `OPENAI_API_KEY`, `OPENAI_MODEL`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID`. Leave optional integrations unset if they are not needed for the presentation. Do not put secrets in `render.yaml`, source control, or this README. `DATABASE_URL`, if set, takes precedence over `DATABASE_PATH` for backwards compatibility; leave it unset when using the SQLite disk path.

The Render service uses Uvicorn without reload or debug mode. Before making the site public, review the manager's shared-password authentication, add appropriate HTTPS/privacy controls, and remember that lead submission is public by design. A Render Persistent Disk requires a paid service and makes the service single-instance; SQLite is suitable here for a single-instance demonstration, not horizontal scaling.

## Fictional demo data

To create an isolated local demo database, run:

```powershell
python -m app.seed_demo --database-path .\data\senimdi-demo.db
```

The command only accepts a file named `senimdi-demo.db`, refuses the configured database and known live paths, uses fictional demo identities, and is idempotent. It creates sample clients, leads, chat history, internal notes, and tasks. It is never run automatically at app startup. To use this data locally, set `DATABASE_PATH` to the demo file before starting the server; do not run the seed command against Render or a working database.

## Telegram notifications

1. In Telegram, open **@BotFather**, send `/newbot`, follow its prompts, and copy the bot token it gives you.
2. Add it to `.env` as `TELEGRAM_BOT_TOKEN=...`. Keep the token private and do not commit `.env`.
3. Open a chat with the new bot and send `/start`.
4. Obtain the manager's numeric chat ID using a trusted Telegram bot/API tool, or get it from a controlled `getUpdates` request after `/start`. For a group, add the bot, send a group message, and use the group's chat ID (often a negative number).
5. Add `TELEGRAM_CHAT_ID=...` to `.env` and restart FastAPI.
6. Submit a test application and confirm that the notification arrives.

Both Telegram variables are optional. If either is empty, the app skips notification and continues normally. Sends happen only in the lead creation service after the database commit; dashboard reads and status changes do not send new notifications. API/network failures are logged without the token and do not affect the saved application. Each lead is sent once in its creation flow. Successful sends are marked in SQLite; failed or uncertain sends are not automatically retried to avoid duplicates.

## Manager lead cards

The manager dashboard opens a lead card when a row is selected. It shows lead details, the chat transcript captured during application intake, a `tel:` quick-call link, status and assigned-manager controls, and timestamped internal notes. Lead detail, assignment/status changes, and notes require the existing manager password. Existing SQLite data is preserved; startup applies only additive columns/tables for the assignment, transcript, and notes.

## Client directory

The manager sidebar includes **Клиенты** with search by name or phone. Client profiles aggregate lead count and first/last contact dates and show each linked application, status, amount, and the conversation/note history. `/api/clients` and `/api/clients/{id}` require the existing `X-Manager-Password` authorization.

New applications are linked by a normalized phone number. Kazakhstan mobile notation (`+7 7xx…`, `8 7xx…`, and `7xx…`) is normalized consistently. If a number is missing/too short or the same normalized number has conflicting names, records are kept in separate profiles rather than automatically merged. At startup, the additive SQLite migration creates the client table, adds nullable `leads.client_id`, and links historical applications where the phone/name group is unambiguous. Existing lead records are retained.

## Manager tasks and reminders

The manager CRM has a **Задачи** section with total, due-today, overdue, and completed counts; filters by status, priority, and responsible manager; and task creation from the tasks page, client card, or lead card. Tasks support optional client/application links, responsible manager, due time, optional custom reminder time, and LOW/MEDIUM/HIGH priority. A task is automatically displayed as overdue after its deadline unless completed.

The FastAPI lifespan runs a reminder poll every 30 seconds. It sends configured Telegram reminders 30 minutes before the due time, at the due time, after the task becomes overdue, and at a requested custom reminder time. Each event is recorded in `task_notifications` before calling Telegram and is attempted at most once for that scheduled time. A failed/uncertain delivery is retained as FAILED and is not retried automatically, avoiding duplicate messages. If Telegram is not configured, reminder polling skips notifications. Use UTC ISO timestamps for direct API calls; the CRM form converts the browser's local date and time to UTC.

Task APIs (`/api/tasks`, `/api/tasks/{id}`, `/api/tasks/stats`, `/api/tasks/managers`) use the existing manager password header. Task tables are created additively at app startup; existing leads and clients are not deleted or rewritten.
