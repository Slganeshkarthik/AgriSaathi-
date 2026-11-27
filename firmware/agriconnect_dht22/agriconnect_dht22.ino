#include <Arduino.h>
#include <DHT.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <esp_random.h>
#include <inttypes.h>
#include <mbedtls/md.h>
#include <string.h>
#include <time.h>

struct Dht22Probe {
  Dht22Probe(uint8_t pin, unsigned long temperatureId, unsigned long humidityId)
      : gpio(pin), temperatureId(temperatureId), humidityId(humidityId), sensor(pin, DHT22) {}

  uint8_t gpio;
  unsigned long temperatureId;
  unsigned long humidityId;
  DHT sensor;
};

#if __has_include("device_config.h")
#include "device_config.h"
constexpr bool HAS_DEVICE_CONFIG = true;
#else
#include "device_config.example.h"
constexpr bool HAS_DEVICE_CONFIG = false;
#endif

#ifndef AGRICONNECT_DHT22_PROBE_TABLE
// Accept existing single-probe device_config.h files.
Dht22Probe DHT22_PROBES[] = {{DHT_GPIO, TEMPERATURE_SENSOR_ID, HUMIDITY_SENSOR_ID}};
constexpr char NTP_SERVER[] = "pool.ntp.org";
#endif

constexpr size_t PROBE_COUNT = sizeof(DHT22_PROBES) / sizeof(DHT22_PROBES[0]);
constexpr uint32_t WIFI_RETRY_MS = 15000;
constexpr uint32_t CLOCK_NOTICE_MS = 10000;
constexpr time_t EARLIEST_VALID_TIME = 1700000000;
constexpr int SENDING_SKIPPED = 0;

unsigned char deviceKey[32];
uint32_t nextSampleAt;
uint32_t lastWifiAttempt;
uint32_t lastClockNotice;
bool wifiWasConnected = false;
bool clockWasReady = false;
time_t lastSampleTime = 0;

int hexDigit(char digit) {
  if (digit >= '0' && digit <= '9') return digit - '0';
  if (digit >= 'a' && digit <= 'f') return digit - 'a' + 10;
  if (digit >= 'A' && digit <= 'F') return digit - 'A' + 10;
  return -1;
}

bool loadDeviceKey() {
  if (strlen(DEVICE_KEY_HEX) != sizeof(deviceKey) * 2) return false;
  for (size_t i = 0; i < sizeof(deviceKey); ++i) {
    const int high = hexDigit(DEVICE_KEY_HEX[2 * i]);
    const int low = hexDigit(DEVICE_KEY_HEX[2 * i + 1]);
    if (high < 0 || low < 0) return false;
    deviceKey[i] = static_cast<unsigned char>((high << 4) | low);
  }
  return true;
}

bool validProbeConfiguration() {
  constexpr uint8_t supportedPins[] = {4, 13, 14, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33};
  for (size_t i = 0; i < PROBE_COUNT; ++i) {
    const auto& probe = DHT22_PROBES[i];
    bool supported = false;
    for (uint8_t pin : supportedPins) {
      if (probe.gpio == pin) supported = true;
    }
    if (!supported || (!probe.temperatureId && !probe.humidityId)
        || (probe.temperatureId && probe.temperatureId == probe.humidityId)) {
      Serial.printf("Check the GPIO and channel IDs for probe %u.\n", static_cast<unsigned>(i + 1));
      return false;
    }
    for (size_t j = 0; j < i; ++j) {
      const auto& other = DHT22_PROBES[j];
      const unsigned long previousIds[] = {other.temperatureId, other.humidityId};
      bool sharedId = false;
      for (unsigned long id : previousIds) {
        if (id && (id == probe.temperatureId || id == probe.humidityId)) sharedId = true;
      }
      if (other.gpio == probe.gpio || sharedId) {
        Serial.println("Give each probe a separate GPIO and use each channel ID only once.");
        return false;
      }
    }
  }
  return PROBE_COUNT > 0;
}

bool validConfiguration() {
  if (!HAS_DEVICE_CONFIG) {
    Serial.println("Copy device_config.example.h to device_config.h and fill in the settings.");
    return false;
  }
  const String url(INGEST_URL);
  if (!WIFI_SSID[0] || !url.startsWith("https://") || !url.endsWith("/api/iot/ingest")
      || !strstr(ROOT_CA, "-----BEGIN CERTIFICATE-----") || strstr(ROOT_CA, "PASTE THE ROOT CA")) {
    Serial.println("Set the Wi-Fi network, HTTPS ingest URL and trusted CA certificate.");
    return false;
  }
  if (strlen(DEVICE_ID) != 32 || strspn(DEVICE_ID, "0123456789abcdef") != 32 || !loadDeviceKey()) {
    Serial.println("Set the registered device ID and the provisioned 64-character device key.");
    return false;
  }
  if (PUBLISH_INTERVAL_SECONDS < 5 || PUBLISH_INTERVAL_SECONDS > 86400) {
    Serial.println("Use the device's registered reporting interval of 5 to 86400 seconds.");
    return false;
  }
  return validProbeConfiguration();
}

String encodeHex(const unsigned char* bytes, size_t count) {
  constexpr char digits[] = "0123456789abcdef";
  String result;
  result.reserve(count * 2);
  for (size_t i = 0; i < count; ++i) {
    result += digits[bytes[i] >> 4];
    result += digits[bytes[i] & 0x0f];
  }
  return result;
}

String signBatch(const char* timestamp, const String& nonce, const String& body) {
  const auto* sha256 = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  unsigned char digest[32], signature[32];
  if (!sha256 || mbedtls_md(sha256, reinterpret_cast<const unsigned char*>(body.c_str()),
                             body.length(), digest) != 0) return "";

  // This layout matches iot/protocol.py. The hash covers the exact bytes sent.
  const String signedMessage = String("agriconnect-iot-v1\n") + DEVICE_ID + "\n" + timestamp
                               + "\n" + nonce + "\n" + encodeHex(digest, sizeof(digest));
  if (mbedtls_md_hmac(sha256, deviceKey, sizeof(deviceKey),
                      reinterpret_cast<const unsigned char*>(signedMessage.c_str()),
                      signedMessage.length(), signature) != 0) return "";
  return encodeHex(signature, sizeof(signature));
}

unsigned appendReading(String& body, unsigned count, unsigned long id, float value,
                        float minimum, float maximum) {
  if (!id || !isfinite(value) || value < minimum || value > maximum) return count;
  if (count) body += ',';
  body += String("{\"sensor_id\":") + id + ",\"value\":" + String(value, 2) + "}";
  return count + 1;
}

int postBatch(const String& body, time_t observedAt) {
  char timestamp[12];
  const int length = snprintf(timestamp, sizeof(timestamp), "%" PRId64, static_cast<int64_t>(observedAt));
  if (length <= 0 || static_cast<size_t>(length) >= sizeof(timestamp)) return SENDING_SKIPPED;
  unsigned char randomBytes[16];
  esp_fill_random(randomBytes, sizeof(randomBytes));
  const String nonce = encodeHex(randomBytes, sizeof(randomBytes));
  const String signature = signBatch(timestamp, nonce, body);
  if (nonce.length() != 32 || signature.length() != 64) return SENDING_SKIPPED;

  WiFiClientSecure tls;
  tls.setCACert(ROOT_CA);
  tls.setHandshakeTimeout(6);
  HTTPClient http;
  if (!http.begin(tls, INGEST_URL)) return SENDING_SKIPPED;
  http.setConnectTimeout(5000);
  http.setTimeout(6000);
  http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Id", DEVICE_ID);
  http.addHeader("X-Timestamp", timestamp);
  http.addHeader("X-Nonce", nonce);
  http.addHeader("X-Signature", signature);
  const int status = http.POST(body);
  http.end();
  return status;
}

void sampleAndPublish(time_t observedAt) {
  String body = "{\"readings\":[";
  body.reserve(16 + PROBE_COUNT * 100);
  unsigned count = 0;
  for (auto& probe : DHT22_PROBES) {
    const unsigned before = count;
    if (probe.temperatureId) {
      count = appendReading(body, count, probe.temperatureId, probe.sensor.readTemperature(), -40, 80);
    }
    if (probe.humidityId) {
      count = appendReading(body, count, probe.humidityId, probe.sensor.readHumidity(), 0, 100);
    }
    const unsigned expected = (probe.temperatureId != 0) + (probe.humidityId != 0);
    if (count - before < expected) {
      Serial.printf("Skipped an invalid DHT22 reading on GPIO %u.\n", static_cast<unsigned>(probe.gpio));
    }
  }
  if (!count) return;
  body += "]}";

  const int status = postBatch(body, observedAt);
  switch (status) {
    case 201: Serial.printf("Uploaded %u measurement(s). HTTP 201.\n", count); break;
    case 400: Serial.println("HTTP 400. Check channel IDs and activation in Sensor Management."); break;
    case 401: Serial.println("HTTP 401. Check the device ID, provisioned key and clock."); break;
    case 403: Serial.println("HTTP 403. Check HTTPS on the ingest server."); break;
    case 409: Serial.println("HTTP 409. The server rejected a reused nonce."); break;
    case 503: Serial.println("HTTP 503. Check the server's device master key."); break;
    case SENDING_SKIPPED: Serial.println("Could not prepare the signed HTTPS upload."); break;
    default:
      if (status < 0) Serial.printf("HTTPS connection failed (%d). Check the URL, network and CA.\n", status);
      else Serial.printf("Unexpected HTTP status %d.\n", status);
  }
}

void setup() {
  Serial.begin(115200);
  if (!validConfiguration()) {
    for (;;) delay(1000);
  }
  for (auto& probe : DHT22_PROBES) probe.sensor.begin();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiAttempt = millis();
  nextSampleAt = lastWifiAttempt + 2000;
  Serial.println("Connecting to Wi-Fi.");
}

void loop() {
  delay(100);
  const uint32_t nowMs = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiWasConnected || nowMs - lastWifiAttempt >= WIFI_RETRY_MS) {
      Serial.println("Wi-Fi unavailable. Retrying.");
      WiFi.reconnect();
      lastWifiAttempt = nowMs;
    }
    wifiWasConnected = false;
    return;
  }
  if (!wifiWasConnected) {
    wifiWasConnected = true;
    configTime(0, 0, NTP_SERVER, "time.nist.gov");
    lastClockNotice = nowMs;
    Serial.println("Wi-Fi connected. Synchronizing the clock.");
  }

  const time_t now = time(nullptr);
  if (now < EARLIEST_VALID_TIME) {
    clockWasReady = false;
    if (nowMs - lastClockNotice >= CLOCK_NOTICE_MS) {
      Serial.println("Waiting for NTP. Check that the network can reach the configured time server.");
      lastClockNotice = nowMs;
    }
    return;
  }
  if (!clockWasReady) {
    clockWasReady = true;
    Serial.println("Clock ready.");
  }
  if (static_cast<int32_t>(nowMs - nextSampleAt) < 0 || now <= lastSampleTime) return;

  nextSampleAt = nowMs + PUBLISH_INTERVAL_SECONDS * 1000UL;
  lastSampleTime = now;
  sampleAndPublish(now);
}
