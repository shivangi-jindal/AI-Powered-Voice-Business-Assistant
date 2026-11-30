# Kirana Voice

Kirana Voice is a voice-first shop management app for recording everyday kirana shop sales, customer udhaar, wholesaler purchases, and expenses. It provides a Hindi/Hinglish assistant, searchable business records, and a dashboard with date-based summaries and SQL-calculated business insights.

## Features

- Voice Home with Hindi browser speech recognition, typed messages, spoken replies, and sample commands.
- Gemini-powered conversational agent that can ask follow-up questions, look up shop records, and save confirmed transactions.
- Browser speech synthesis fallback when Sarvam TTS is not configured or unavailable.
- Dashboard cards for date-selected daily sales, selectable week/month/year sales and spending, and pending customer udhaar.
- A 60-day horizontally scrollable sales graph with daily cash/UPI breakdowns and peak-day highlighting.
- Business Analysis & Growth Insights for peak sales weekday, week-over-week sales change, payment-mode mix, and udhaar health. These insights use SQLite queries and do not call an LLM.
- Separate pages for sales, customer ledger/passbooks, wholesaler purchases, expenses, and filtered spending records.
- Customer ledger filters for all, pending, or cleared accounts; sales filters for all, cash, or UPI.
- SQLite database auto-creation and starter parties for `shop_1` when the parties table is empty.
- Short-term chat state stored in Redis with a process-memory fallback when Redis is unavailable.
- Browser-local conversation history and save-confirmation toast notifications.

## Technologies

- Python 3.12, FastAPI, and Uvicorn
- SQLite and SQLAlchemy
- Redis for short-lived assistant sessions
- Google Gemini API (`gemini-3.5-flash-lite`) for agentic chat
- Sarvam AI Bulbul TTS, with browser `speechSynthesis` fallback
- Web Speech API for browser microphone input
- Tailwind CSS and Chart.js loaded from CDNs, plus custom CSS in `static/styles.css`
- Docker Compose

## Project layout

```text
backend/
  __init__.py
  agent.py
  database.py
  main.py
  models.py
  tts.py
static/
  app.js
  index.html
  styles.css
Dockerfile
docker-compose.yml
requirements.txt
.env.example
.gitignore
README.md
```

## Start with Docker Compose

Install and start Docker Desktop, then open a terminal in the `kirana-agent` folder. Run:

```shell
docker compose up --build
```

Open [http://localhost:3000](http://localhost:3000). Compose starts the FastAPI app and Redis. The app is mapped to port `3000` on your computer.

To stop the running services, press `Ctrl+C` in the terminal. The named Docker volume `kirana_data` keeps the SQLite database when containers stop or are recreated.

## Optional API keys

The app can start without either API key. Copy `.env.example` to `.env` in this folder, then replace the example values with real keys:

```dotenv
GEMINI_API_KEY=your_actual_gemini_api_key
SARVAM_API_KEY=your_actual_sarvam_api_key
```

In PowerShell, copy the example with:

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and recreate the app container so Compose loads the new environment:

```shell
docker compose up -d --force-recreate
```

Refresh the site and check the service-status pill.

- **Gemini:** Needed for natural-language understanding and transaction recording through chat. Without it, the app and records pages still open, but chat returns a message that the Gemini key is not set.
- **Sarvam:** Optional speech provider. When the key is absent or a Sarvam request fails, the browser uses `window.speechSynthesis` to speak the reply.

Keep `.env` private; it is excluded from Git. Do not put actual keys in `.env.example` or commit them.

## How to use the application

1. Open Voice Home. Type a message or tap the microphone and grant browser microphone permission.
2. Speak or type a request, for example: “Aaj ki bikri 500 rupaye cash” or “Ramesh Sharma ka udhaar kitna hai?”
3. Answer any short clarification from the assistant. For a transaction, confirm the required amount, payment mode, party, or bill details.
4. After a transaction is saved, use the toast or the destination page to confirm it. Voice requests that answer or save can open the related business page.
5. Use the top navigation to view the Dashboard, Daily Sales, Customer Ledger, Wholesalers, or Expenses.
6. On the Dashboard, choose a date or week/month/year period. Click a card to open its filtered records; use the graph’s horizontal scrollbar to browse daily sales.
7. Use **View conversation history** on Voice Home to see this browser’s saved chat history.

## Useful endpoints

- `GET /dashboard/shop_1` — Dashboard data with optional date and period parameters.
- `GET /api/analytics/insights?shop_id=shop_1` — SQL-only business insights.
- `GET /api/records/shop_1/sales` — Sales history, optionally filtered by date and payment mode.
- `GET /api/records/shop_1/ledger?balance_filter=all|pending|cleared` — Customer balances.
- `POST /api/chat` — Agent conversation and transaction workflow.
- `POST /api/tts` — Sarvam speech generation or browser-fallback signal.
- `GET /status` — Non-secret API-key and Redis status.

## Known limitations

- The UI and agent use the fixed shop ID `shop_1`. There is no login, user authorization, or multi-shop selector; do not expose this demo publicly with real business data.
- SQLite is suitable for a local demo/single shop workflow, not concurrent multi-user production workloads. In Docker, the active database is `/app/data/kirana.db` inside the persistent `kirana_data` volume; the repository-root `kirana.db` is not the Docker volume database.
- If Redis is unavailable, session state uses process memory and is lost if the app process restarts. Chat sessions expire after about three minutes and are keyed by shop, not by individual user.
- Conversation history is stored in the current browser’s local storage. It is not synchronized across browsers/devices and can be cleared by browser storage cleanup.
- Voice recognition support depends on the browser and microphone permissions. If Web Speech recognition is unavailable, typed chat remains available. Browser speech synthesis voices vary by device and browser.
- Gemini chat requires a valid Gemini API key and network access. Sarvam speech requires a valid Sarvam key and network access; browser TTS is the fallback.
- Dashboard analytics are only as complete as the records entered. Weekday averages use the recent 84-day window and days without recorded sales are not included in the weekday average. Week-over-week growth is unavailable when the previous week has no sales.
- Frontend Tailwind CSS, Chart.js, and web fonts load from CDNs, so some styling or charts may be unavailable without internet access.
- Starter customer and wholesaler records are seeded only when the `parties` table has no rows. The application does not currently provide forms for editing parties or manually adding records outside the voice workflow.
