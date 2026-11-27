# AgriConnect Sensor Monitoring

The IoT module runs in the root AgriConnect application. The Flask blueprint provides APIs under `/api/iot`, the React dashboard lives at `/iot`, and versioned SQLite migrations add shared tables to `user_database.db`. The module uses the existing account session and scopes device, sensor, alert, and report queries to the account that registered the device.

## Run the dashboard locally

From the project root in PowerShell:

```powershell
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe app.py
```

In a second terminal:

```powershell
cd frontend
npm ci
npm start
```

Open **IoT Monitoring** from the navigation at `http://localhost:3000` and sign in with a registered AgriConnect account. The React development proxy forwards API calls to Flask. The overview and live readings refresh every five seconds.

For a Flask-only startup, run `npm run build` from `frontend` after installing dependencies. Then run `app.py` and open `http://localhost:5000/iot`. The Flask home page, farmer page, and profile link to this dashboard. Flask serves the built React assets and the IoT APIs from the same origin. Rebuild React after editing frontend source files. If you deploy React separately, configure a fallback to `index.html` for React routes and forward `/api/*` to Flask on the same origin.

`python app.py` applies the versioned IoT migrations at startup. For a separate WSGI server, initialize the application database and apply its migrations before starting the server.

```powershell
.venv/Scripts/python.exe -m flask --app app init-db
```

## Register hardware and provision device keys

1. In **Sensor Management**, register each ESP32 with a display name, monitoring zone, and expected reporting interval. Use a shared zone only for devices exposed to comparable conditions. An account can register multiple devices. Each device gets a distinct ID.
2. Register one sensor channel per measurement. A DHT22 can have both a temperature and a humidity channel on the same GPIO. For analog moisture and light, send calibrated measurements in the units shown by the dashboard. The allowed pins are for a classic ESP32 running Wi-Fi. Verify that your specific board exposes the selected pin. [Espressif ESP32 GPIO documentation](https://docs.espressif.com/projects/esp-idf/en/v6.0/esp32/api-reference/peripherals/gpio.html)
3. Set two independent persistent server secrets. Use `SECRET_KEY` to keep login sessions valid across restarts and workers. Use `IOT_DEVICE_MASTER_KEY` with 64 hex characters for key derivation. Generate the values once and load them from your deployment secrets store in each backend and CLI process. For example, to initialize environment variables in a local shell:

   ```powershell
   $env:SECRET_KEY = .venv/Scripts/python.exe -c "import secrets; print(secrets.token_hex(32))"
   $env:IOT_DEVICE_MASTER_KEY = .venv/Scripts/python.exe -c "import secrets; print(secrets.token_hex(32))"
   ```

4. In a server terminal with those settings, provision the registered device using its ID. Copy the emitted key directly into the device's private firmware configuration. The dashboard only shows provisioning status. Add `--rotate` to replace a lost or compromised device key, then update that ESP32.

   ```powershell
   .venv/Scripts/python.exe -m flask --app app iot provision DEVICE_ID
   ```

5. For a DHT22, follow the firmware setup below. Repeat with each board's own device ID, key, and registered channel IDs.

### Flash the DHT22 firmware

1. Wire a DHT22 to your classic ESP32. Connect its supply to `3.3V`, ground to `GND`, and data to GPIO18 for the example. For a bare four-pin DHT22, leave the NC pin open and use a pull-up of about 5.1 kΩ from data to `3.3V`. A breakout module may already include the pull-up. The optional second DHT22 can use GPIO19. [DHT22 datasheet](https://cdn-shop.adafruit.com/datasheets/DHT22.pdf)
2. In **Sensor Management**, register each measurement as its own channel. For one physical DHT22, temperature and humidity share the data GPIO. Copy the numeric channel IDs from the registered sensor list.
3. Copy `firmware/agriconnect_dht22/device_config.example.h` to `device_config.h` beside the sketch. Set the Wi-Fi name and password, ingest URL, registered device ID, provisioned device key, and trusted CA in PEM format. Use the laptop's reachable LAN hostname or address from the certificate in the HTTPS URL. The publish interval must match the registered device interval.
4. Edit the `DHT22_PROBES` rows in your private configuration. Each row lists `{data GPIO, temperature channel ID, humidity channel ID}`. For example, use `{18, 12, 13}` for one DHT22 with channel IDs 12 and 13. Use `0` for a measurement that has no registered channel. Uncomment the second row only if a second physical sensor is connected and registered.
5. In Arduino IDE, install the **esp32 by Espressif Systems** 3.x board package and the **DHT sensor library by Adafruit** with its dependencies. Open `agriconnect_dht22.ino`, select your board and serial port, and upload. [Espressif installation guide](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html) · [Adafruit DHT library](https://github.com/adafruit/DHT-sensor-library)
6. Open Serial Monitor at **115200 baud**. `HTTP 201` confirms that Flask accepted the batch. Check **Live Sensors** in AgriConnect. If the sketch waits for NTP, check whether the Wi-Fi network can reach the configured time server. A failing probe is skipped so other configured channels can still report.

Channel type and GPIO are fixed per registration to preserve the meaning of historical measurements. To rewire a channel, disable the old registration and create a new one. Disabling a device blocks ingestion immediately and retains its history. Use a new channel ID when flashing replacement firmware for a reconfigured channel.

## HTTPS and the device protocol

Use a certificate whose hostname matches the URL configured on the ESP32. When a trusted reverse proxy terminates TLS, set `IOT_TRUST_TLS_PROXY=1` only if Flask is reachable exclusively through that proxy. The proxy must overwrite `X-Forwarded-Proto` with the actual external scheme. Set `SESSION_COOKIE_SECURE=1` when serving the browser app over HTTPS. Keep the HTTP React development setup on a local development machine.

For a local hardware demo with a certificate and key already available, keep the React development proxy pointing at Flask on port 5000 and run a second Flask instance over HTTPS for device traffic. Both processes use the same database and server secrets.

```powershell
.venv/Scripts/python.exe -m flask --app app run --host 0.0.0.0 --port 5443 --cert path/to/cert.pem --key path/to/key.pem
```

Send `POST /api/iot/ingest` with a JSON body containing 1 to 64 active channels of the same device. Each channel may appear once. The header timestamp supplies the sample time for the batch. Synchronize the device clock with NTP.

```json
{"readings":[{"sensor_id":1,"value":26.3},{"sensor_id":2,"value":64.2}]}
```

Send `Content-Type: application/json`, `X-Device-Id`, `X-Timestamp` (UTC epoch seconds), `X-Nonce` (32 to 64 lowercase hexadecimal characters), and `X-Signature` (lowercase hexadecimal HMAC-SHA256). Decode the provisioned hexadecimal key into bytes. Sign the following ASCII message with LF separators and no trailing newline. Compute the body hash from the exact UTF-8 bytes transmitted.

```text
agriconnect-iot-v1
<device ID>
<timestamp header>
<nonce header>
<lowercase hex SHA-256 of body>
```

The server allows up to five minutes of clock skew and refuses reuse of an authenticated nonce while its timestamp remains valid. Repeated failure categories are coalesced per device within a minute in the security event table. Device owners see alerts tied to their own devices. Server logs retain categories for unrecognized devices.

## Reliability and reports

- Spike detection uses the recent median, median absolute deviation, and per-channel thresholds. Aligned movement among nearby comparable channels can confirm a shared environmental change and revise a recent spike after the other device reports.
- Stuck detection checks for plateaus against historical variation and nearby sensor movement. Drift detection checks for a progressive change in offset against a stable comparable reference. A steady offset alone is compatible with normal readings.
- An active channel becomes unavailable after three missed reporting intervals. The system records one event per outage. Ingestion, history requests, and report generation record overdue gaps in their scope. For unattended monitoring, schedule the following command at a cadence appropriate for your reporting intervals.

  ```powershell
  .venv/Scripts/python.exe -m flask --app app iot check-missing
  ```

Chart time ranges cover the last hour, day, week, or a custom local-time range. Reports record UTC times with an exclusive end timestamp. The selected reliability status filters measurement and fault records. Security alerts are device-level and use the selected device and date range, or the device of the selected sensor. Reports contain summaries and matching detail records. Each download supports up to 750 results per section for PDF and 20,000 for CSV or Excel. Narrow the range or filter by device or sensor for larger datasets.

## Verification

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
cd frontend
npm run build
```

The integration tests cover controlled fault scenarios, comparable environmental changes, device integrity and replay checks, GPIO conflicts, report filtering and ownership, and existing marketplace endpoints. The reliability rules use transparent thresholds. Field calibration and an accuracy study using labeled physical measurements are separate from these software checks.
