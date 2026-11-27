# Dukaan Dost

Voice-first bookkeeping for neighborhood shops. This project pairs a React + TypeScript frontend with a Flask REST API and SQLite. Customer and supplier balances are derived from appendable ledger transactions, not user-editable balance fields.

## Run with Docker Desktop

1. Start Docker Desktop and wait for the engine to show **Running**.
2. From this folder, run:

   ```sh
   docker compose up --build
   ```

3. Open [http://localhost:8080](http://localhost:8080). The Flask API is available at [http://localhost:5000/api/health](http://localhost:5000/api/health).

Docker Compose builds the React app into an Nginx image and runs Flask as a separate service. Nginx serves the browser UI and forwards `/api` requests to Flask. SQLite lives at `/data/dukaandost.db` inside the backend container, mounted to the named volume `dukaandost_data`; container rebuilds and `docker compose down` preserve business data.

Useful commands:

```sh
docker compose logs -f          # follow app logs
docker compose stop             # stop containers and preserve data
docker compose start            # resume stopped containers
docker compose down             # remove containers/network, preserve data
docker compose down -v          # remove containers AND erase the database volume
```

Both services and their built images appear in Docker Desktop. Leave them running while using the app. The database volume is intentionally separate from the container lifecycle.

## Sarvam configuration

Credentials stay on the backend. `.env` is ignored by Git and currently contains empty values. Copy `.env.example` if needed, then configure the values yourself:

```dotenv
SARVAM_API_KEY=
SARVAM_LLM_MODEL=
SARVAM_TTS_MODEL=
```

Restart the backend after setting them (`docker compose up -d --force-recreate backend`). Without a key, the app clearly reports that AI is not configured and uses a limited deterministic parser; all manual bookkeeping remains available. With a key, the backend calls Sarvam chat completions and Bulbul speech APIs. The current default models are `sarvam-105b-conversations` and `bulbul:v3` when their model variables are blank. The browser never receives the API key.

## Core workflows

- Sales, credit sales, customer repayments, wholesale purchases, supplier payments, and expenses are distinct transaction types.
- Credit sales debit the customer ledger. Repayments credit it and cannot exceed the current amount owed.
- Purchases debit supplier payable. Payments credit it and cannot exceed the payable. A purchase can include product, quantity, and unit details and an initial partial payment.
- Cancelling a transaction keeps its record and marks corresponding ledger rows cancelled. Cancellation is blocked when reversing an earlier credit sale or purchase would make later repayments/payments exceed the remaining balance.
- Customer ledger convention: debit increases the customer’s amount owed; credit represents repayment. Supplier ledger convention: debit increases the amount payable; credit is a payment.
- Sales summaries include paid and credit sales. Repayments and supplier payments do not increase sales or purchase totals. Wholesale purchase totals are not claimed as cost of goods sold, so profit is shown as unavailable rather than fabricated.

Voice input uses the browser Web Speech API when available; manual text input is always available. Browser speech support and microphone permissions vary. Voice intent interpretation is a limited fallback without Sarvam; generated financial actions must be reviewed and confirmed before any future conversational shortcut is connected to a write endpoint.

## Local development

Backend: `cd backend`, install `requirements.txt`, then `python app.py`. Frontend: `cd frontend`, install npm dependencies, then `npm run dev`. The frontend dev server should proxy `/api` to port 5000 if you add local development proxy configuration; the containerized setup already routes requests through Nginx.

## Tests

Run backend ledger tests with `python -m unittest -v test_app.py` from `backend`. Tests cover customer credits and repayments, overpayment protection, supplier purchases/payments, and cancellation audit history.

## Current scope and limitations

- No stock-on-hand tracking.
- Product costs are not recorded as cost of goods sold; estimated profit is intentionally unavailable.
- Ledger screens have search and date filters; statement rows currently show transaction details summarized from the purchase item and transaction records.
- Multi-line purchase entry and a confirmation form for detected voice transactions are implemented. Balance inquiries and conversational summaries still require the Reports and Ledger screens.
- To correct a recorded transaction, cancel it (which retains the audit record) and enter the corrected transaction. The app does not yet have a single-step correction form.
- Reports currently show today's totals; selectable weekly and monthly report periods are not implemented yet.
- Bulbul TTS speaks the assistant's short response when configured; the assistant does not yet vocalize every dashboard or ledger response.
- No demo records are loaded automatically. Start with **Add customer** or **Add supplier** and the transaction forms.
