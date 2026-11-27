# AgriConnect

A web-based **E-Commerce Platform for Farmers** developed using **Flask (Python)**.  
This application allows farmers to sell agricultural products directly to customers, while admins manage users, products, and orders.

---

## 📌 Project Overview

The Farm E-Commerce Website provides a simple and user-friendly platform where:
- Farmers can log in and add products
- Customers can browse products and place orders
- Admin can manage users, products, and orders

The system reduces the role of middlemen and supports direct farmer-to-consumer sales.

---

## 🚀 Features

### 👨‍🌾 Farmer Module
- Farmer registration and login
- Add new products
- Manage inventory
- View sales details
- Use the Farmer Dashboard for AI mandi price forecasts, field-based crop suggestions, and document-assisted government scheme research
- Logout

### 🛒 Customer Module
- User registration and login
- Browse agricultural products
- Add products to cart
- Checkout and payment
- View order confirmation

### 🛠 Admin Module
- Admin login
- View and manage users
- Manage products
- View customer orders
- Logout

---

## 🧰 Technologies Used

| Technology | Purpose |
|----------|--------|
| Python | Backend logic |
| Flask | Web framework |
| HTML | Web pages |
| CSS | Styling |
| JavaScript | Client-side interactions |
| SQLite | Database |
| Git & GitHub | Version control |

---

## Project structure

```text
app.py                         Local startup and WSGI entry point
agriconnect/
  application.py               Flask factory and blueprint registration
  settings.py                  Shared paths and application settings
  database.py                  SQLite schema and migration startup
  features/
    accounts/                  Sign-in, registration, and profiles
    admin/                     Order administration and notifications
    checkout/                  Cart, checkout, and payment pages
    community/                 Discussions, crop filters, and full-text search
    feedback/                  Customer feedback
    orders/                    Order submission, verification, and invoices
    portal/                    Dashboard pages and React assets
    seller/                    Farmer listings and seller notifications
    soil_testing/              Soil-test bookings and status
    storefront/                Produce, farm supplies, dealers, and delivery
farm_ai/                       AI tools, forecasts, crop advice, and schemes
iot/                           Sensor API, reliability, and reporting
firmware/                      ESP32 source and device configuration
frontend/src/pages/            React pages grouped by feature
templates/                     Flask templates grouped by feature
static/                        Public assets and uploaded images
tests/                         Flask and service regression tests
```

Keep HTTP handlers in their feature's `routes.py`. The Flask factory wires the features together. Public URLs, catalog files, and the SQLite database path use the existing locations.

Run `python app.py` for local development. For WSGI hosting, build the React frontend, initialize the database with `python -m flask --app app init-db`, and serve `app:app` through your WSGI server. See the [setup guide](SETUP.md).
---

## Local Farm Assistant

The Farm Assistant uses the local LM Studio model for general farming questions, marketplace search, cart changes, checkout guidance, and sensor summaries. It uses the signed-in AgriConnect account and only queries that account's sensors. Confirm proposed cart changes in the conversation and use the existing checkout to review and place orders.

### Install dependencies and build the frontend

Run these commands in PowerShell from the project root. Create the virtual environment with `python -m venv .venv` if it is missing.

```powershell
.venv/Scripts/python.exe -m pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
```

### Start LM Studio and configure the model

In LM Studio, open **Developer** and start the server on port `1234` with **Serve on Local Network** disabled. Alternatively, start it with `lms server start --port 1234 --bind 127.0.0.1`. Load the chat model in LM Studio, or run `lms load google/gemma-4-e4b --context-length 8192` for the installed Gemma model. The app uses the configured model ID and does not download a model or fall back to a different one. [LM Studio local server documentation](https://lmstudio.ai/docs/cli/serve/server-start)

To require authentication at LM Studio too, enable **Require Authentication** in **Developer → Server Settings**, then generate an API token and put it in `LM_STUDIO_API_KEY`. Leave that variable empty only when you intentionally run the loopback server with its authentication disabled. The Flask API always needs its own separate bearer key. [LM Studio authentication documentation](https://lmstudio.ai/docs/developer/core/authentication)

Copy the example if `.env` does not exist. Edit the file locally. Use a long random value for `FLASK_API_KEY`, such as the output of `python -c "import secrets; print(secrets.token_urlsafe(36))"`. Keep both keys private and use a different value for `SECRET_KEY` if you configure persistent Flask sessions.

```powershell
Copy-Item .env.example .env
```

| Variable | Value |
| --- | --- |
| `LM_STUDIO_BASE_URL` | `http://127.0.0.1:1234/v1` by default. Only loopback URLs are accepted. |
| `LM_STUDIO_API_KEY` | LM Studio's token when upstream authentication is enabled. |
| `LM_STUDIO_MODEL` | Exact chat model ID from the models response. The local setup uses `google/gemma-4-e4b`. |
| `FLASK_API_KEY` | Private bearer key used by trusted REST API clients. |
| `AI_REQUEST_TIMEOUT` | Timeout per inference request in seconds, from 1 to 600. Default is 120. |
| `AI_TRUSTED_ORIGINS` | Optional comma-separated exact origins for bearer API clients. Leave empty for same-origin and command-line use. |

`GET /api/ai/models` works before setting `LM_STUDIO_MODEL`. Use it to find the exact ID and restart Flask after changing `.env`. The list can include IDs for models that are installed but unloaded when LM Studio enables just-in-time loading. [LM Studio model listing](https://lmstudio.ai/docs/developer/openai-compat/models)

### Start Flask and open the assistant

```powershell
.venv/Scripts/python.exe app.py
```

Open [Farm Assistant](http://127.0.0.1:5000/assistant) and sign in with a registered AgriConnect account. The Flask app serves the built frontend. If you use the React development server, start it with `npm start` from `frontend` and open `http://localhost:3000/assistant`. Its development proxy expects Flask on port `5000`.

**Ask AgriConnect** is the floating assistant across the site. It can use AgriConnect services and research public questions. Try “How does drip irrigation work?” followed by “Does it work on slopes?” The assistant saves the last 20 exchanges for your account or guest session, and you can clear them with **New chat**. Conversations expire after 30 days of inactivity. LM Studio and, when enabled, Gemini analyze the evidence and return a direct answer, a short explanation, and links to the sources they used. Public Wikipedia excerpts may be reused for up to ten minutes.

Ask AgriConnect can also draft and revise messages, translate, explain concepts, and work through calculations. General chat uses Gemini when enabled and falls back to LM Studio. If a lookup fails for an established fact, the assistant can answer from general knowledge and labels the reply accordingly. Requests for current information and explicit web lookups stay on the research path.

Public research is enabled by default and needs outbound HTTPS. The assistant can look up Wikipedia articles and fall back to research abstracts from Crossref. Set `BRAVE_SEARCH_API_KEY` in `.env` for broader web search and recent results. Set `SITE_GUIDE_WIKI_USER_AGENT` to identify your deployed application and provide a contact. Set `SITE_GUIDE_WEB_RESEARCH=0` to disable public lookups. Gemini for this assistant also requires `SITE_GUIDE_USE_GEMINI=1` and `GEMINI_API_KEY`.

Try “Add two packets of tomato seeds” or “Summarize last week's humidity readings and faults.” Custom report dates use UTC. For voice, choose a language and select **Dictate**. Review the transcript, then select **Send**. On-device recognition requires a browser and language pack that support it. The optional browser speech service may process audio online. Read-aloud uses an installed local voice for the selected language. [Browser speech support and on-device setup](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API)

### Test the API from PowerShell

```powershell
$base = 'http://127.0.0.1:5000'
$apiKey = .venv/Scripts/python.exe -c "from dotenv import dotenv_values; print(dotenv_values('.env')['FLASK_API_KEY'])"
$headers = @{ Authorization = "Bearer $apiKey" }
Invoke-RestMethod -Uri "$base/api/ai/health" -Headers $headers
Invoke-RestMethod -Uri "$base/api/ai/models" -Headers $headers
Invoke-RestMethod -Uri "$base/api/ai/chat" -Method Post -Headers $headers -ContentType 'application/json' -Body (@{
  message = 'Explain machine learning in one sentence.'
} | ConvertTo-Json)
Remove-Variable apiKey,headers
```

The browser assistant uses the AgriConnect session with CSRF protection. The API key stays outside the browser bundle. The API limits prompts to 3,000 characters, accepts 12 requests per authenticated caller per minute, and processes one inference at a time per Flask process.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| HTTP 401 from Flask | Send `Authorization: Bearer <FLASK_API_KEY>` from your trusted client. To use the browser assistant, sign in normally. |
| LM Studio unavailable | Run `lms server status` and verify the configured loopback port from the same laptop. |
| LM Studio rejected its token | Set the current LM Studio server token in `.env` and restart Flask. The Flask bearer key is separate. |
| Model unavailable or no models | Load the intended chat model in LM Studio, check its exact ID with `GET /api/ai/models`, and verify `LM_STUDIO_MODEL`. |
| HTTP 504 or 429 | Increase the timeout for slow local inference, or wait for the current request or rate window to finish. |
| Assistant page is missing or asks for a build | Rebuild in `frontend` and restart the Flask process using this project root. |

Run the automated API and integration tests with `.venv/Scripts/python.exe -m unittest discover -s tests -v`. The AI tests mock LM Studio at the HTTP transport.
