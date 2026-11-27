"""Channel profiles for the classic ESP32 with Wi-Fi enabled."""

CATALOG = {
    "dht22_temperature": {
        "label": "DHT22 temperature", "hardware": "dht22", "kind": "temperature",
        "unit": "°C", "min": -40, "max": 80, "noise": 0.2, "jump": 3,
        "pins": [4, 13, 14, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33],
    },
    "dht22_humidity": {
        "label": "DHT22 humidity", "hardware": "dht22", "kind": "humidity",
        "unit": "%RH", "min": 0, "max": 100, "noise": 0.5, "jump": 8,
        "pins": [4, 13, 14, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33],
    },
    "analog_soil_moisture": {
        "label": "Analog soil moisture", "hardware": "analog", "kind": "soil_moisture",
        "unit": "%", "min": 0, "max": 100, "noise": 0.5, "jump": 12,
        "pins": [32, 33, 34, 35, 36, 39],
    },
    "analog_light": {
        "label": "Analog light", "hardware": "analog", "kind": "light",
        "unit": "lux", "min": 0, "max": 150000, "noise": 2, "jump": 1000,
        "pins": [32, 33, 34, 35, 36, 39],
    },
}


def profile_for(sensor):
    return CATALOG[f"{sensor['hardware']}_{sensor['kind']}"]


def pin_available(db, device_id, gpio, profile, ignore_id=None):
    occupants = db.execute(
        "SELECT id, hardware, kind FROM iot_sensors WHERE device_id = ? AND gpio = ? AND active = 1",
        (device_id, gpio),
    )
    return all(
        row["id"] == ignore_id or (
            row["hardware"] == profile["hardware"] == "dht22" and row["kind"] != profile["kind"]
        )
        for row in occupants
    )
