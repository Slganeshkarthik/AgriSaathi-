#pragma once
#define AGRICONNECT_DHT22_PROBE_TABLE

constexpr char WIFI_SSID[] = "YOUR_WIFI_NAME";
constexpr char WIFI_PASSWORD[] = "YOUR_WIFI_PASSWORD";
constexpr char INGEST_URL[] = "https://farm.example.com:5443/api/iot/ingest";
constexpr char DEVICE_ID[] = "a679d680d74548fea589195c0cabbbf7";
constexpr char DEVICE_KEY_HEX[] = "64_HEX_CHARACTERS_FROM_SERVER_PROVISION";
constexpr char NTP_SERVER[] = "pool.ntp.org";
constexpr char ROOT_CA[] = R"PEM(
-----BEGIN CERTIFICATE-----
PASTE THE ROOT CA USED BY YOUR HTTPS ENDPOINT
-----END CERTIFICATE-----
)PEM";

// Set the numeric dashboard sensor IDs. Use 0 for a measurement you did not register.
// One row per physical DHT22. Both channels in a row use that probe's data GPIO.
Dht22Probe DHT22_PROBES[] = {
    {18, 0, 0},  // Data GPIO, temperature sensor ID, humidity sensor ID.
    // {19, 0, 0},  // Optional second DHT22 with its own GPIO and IDs.
};
constexpr unsigned long PUBLISH_INTERVAL_SECONDS = 60;
