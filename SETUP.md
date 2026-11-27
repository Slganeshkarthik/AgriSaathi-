# Installation Guide for AgriConnect React App

## Quick Start

### 1. Install Python Dependencies

```powershell
pip install -r requirements.txt
```

### 2. Install Node.js Dependencies

```powershell
cd frontend
npm install
```

### 3. Start the Backend Server

Open a PowerShell terminal in the project root:

```powershell
python app.py
```

The Flask server will start on http://localhost:5000

### 4. Start the React Development Server

Open another PowerShell terminal:

```powershell
cd frontend
npm start
```

The React app will automatically open in your browser at http://localhost:3000

## Troubleshooting

### If flask-cors is not found:
```powershell
pip install --upgrade flask flask-cors
```

### If npm install fails:
```powershell
cd frontend
Remove-Item -Recurse -Force node_modules
Remove-Item package-lock.json
npm install
```

### Port already in use:
- Flask (5000): Set the `PORT` environment variable before starting `app.py`.
- React (3000): React will offer to use a different port

## WSGI startup

Build the React frontend with `npm ci` and `npm run build` from `frontend`. From the project root, initialize the database before starting the WSGI server.

```powershell
python -m flask --app app init-db
```

Use `app:app` as the WSGI target. Set a stable `SECRET_KEY` and set `SESSION_COOKIE_SECURE=1` when serving the app over HTTPS. See the [project structure](README.md#project-structure) and the [payment integration guide](docs/payment-integration.md).

## Next Steps

For ESP32 registration, sensor analytics, and report downloads, open **IoT Monitoring** from either frontend and sign in with a registered AgriConnect account. If you run only Flask, build React once with `npm run build` from `frontend`, then open [the Flask dashboard](http://localhost:5000/iot). See the [IoT setup and provisioning guide](iot/README.md).

1. Visit http://localhost:3000
2. Login with demo credentials: admin / admin123
3. Explore the interactive React interface!

## Site assistant

**Ask AgriConnect** is available in the bottom-right corner of the site. Start the configured LM Studio model for conversational task planning. Set `SITE_GUIDE_USE_GEMINI=1` together with `GEMINI_API_KEY` to let Gemini help interpret chat requests. Common commands also work while the planner is unavailable. The farmer dashboard's model settings apply when the assistant runs a forecast, crop suggestions, or scheme research.

Try “Add two packets of tomato seeds to my cart,” “Track my latest order,” “Download a weekly sensor report,” or “Book a soil test.” The assistant presents a form when it needs more details. Scheme research accepts up to three PDF, DOCX, or TXT files in chat. Document text is used by the local model only. Review buttons submit cart changes, soil-test requests, and community posts. Checkout and payment use the existing checkout page. Say “open” to navigate directly to a service.

Select **Dictate** to enter a message by voice, review the transcript, and select **Send**. Use **Voice options** to choose English, Kannada, or Hindi and allow the browser speech service if on-device recognition is unavailable. **Read aloud** uses an installed voice for the selected language.

## Farmer Dashboard

Build the frontend with `npm run build` in `frontend`, start Flask, and sign in as a registered farmer. Open **Farmer Dashboard** from the farmer home page or visit [Farmer Dashboard](http://localhost:5000/farmer-dashboard).

- Start the loopback LM Studio server and load the model specified by `LM_STUDIO_MODEL` in `.env`. The dashboard shares the [local model settings in the README](README.md#start-lm-studio-and-configure-the-model). Use a chat model that supports structured output.
- Set `GEMINI_API_KEY` in the server-side `.env` and restart Flask. `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`. The two models independently assess the retrieved evidence. AgriConnect averages valid price estimates and displays the outer edges of their scenario ranges. Crop rankings prioritize agreement, followed by each model's rank. A result can use either model when the other is unavailable. [Gemini API key setup](https://aistudio.google.com/docs/api-key)
- Set `AGMARKNET_API_KEY` to refresh and retain matching wholesale observations. Use the market's official state, district, mandi and commodity names. Forecasts require a single variety and grade series with at least five trading dates over seven or more days and a latest quote no more than 14 days old. When variety or grade is blank, the dashboard selects a matching series and shows the selection. The latest-price feed may need time to build enough history. [AGMARKNET wholesale dataset](https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi)
- Crop suggestions retrieve guidance from a curated set of TNAU crop references. Open-Meteo supplies up to seven days of weather around planting when the date falls within its forecast window. The farmer can enter a local outlook when the feed is unavailable. The dashboard identifies the source and coverage for the weather used. [Open-Meteo forecast documentation](https://open-meteo.com/en/docs)

### Import historical mandi observations

Use the CSV header below. Prices are in INR per quintal and volumes are in tonnes. `date` accepts `YYYY-MM-DD` or `DD/MM/YYYY`. Variety, grade and volume cells can be blank. `traded_tonnes` is recorded trading activity and may reflect both demand and supply. The dashboard also accepts the farmer's observation of buyer demand. If several publishers report prices for the same series and date, the dashboard uses their median and shows the source links.

```csv
state,district,market,commodity,variety,grade,date,modal_price,arrivals_tonnes,traded_tonnes
```

Run the import from the project root using your actual data file, publisher and source URL. It updates repeated rows from the same source.

```powershell
.venv/Scripts/python.exe -m flask --app app import-market-history "path/to/market-history.csv" --source "Publisher name" --source-url "https://example.org/original-dataset"
```

### Research government schemes

Open **Government schemes** in the Farmer Dashboard. Pick a goal and add any details you know. You can attach up to three files of 2 MB each. PDF files need selectable text and can contain up to 25 pages. Word (`.docx`) and UTF-8 text (`.txt`) files also work. For image-only scans, export a searchable PDF or upload the text from the relevant pages. Use redacted copies of land records, leases, or reports.

AgriConnect processes uploads in memory for the current request. It retrieves relevant passages and sends them to LM Studio over loopback. Gemini receives the selected form values and public scheme references. When LM Studio is unavailable, the report shows the document status and uses any Gemini assessment of the form selections. Install the dependencies in `requirements.txt` to enable PDF parsing.

The report cites a curated catalogue of central programmes and selected state references. It shows the review date, official links, and eligibility conditions to confirm. Check current application windows with the programme office. The [official myScheme directory](https://www.myscheme.gov.in/) covers additional central and state schemes.
