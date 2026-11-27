"""Retrieval corpus and local weather evidence for the farmer dashboard."""

from collections import Counter
from datetime import date, timedelta
from math import isfinite, log
import re
from statistics import mean

import httpx


TNAU = "https://agritech.tnau.ac.in"
GUIDE = f"{TNAU}/ta/pdf/2013/CPG%202012.pdf"
SOUTHERN = f"{TNAU}/agriculture/agri_agrometeorology_croppingpattern_southernzone.html"
WEATHER_GUIDE = "https://open-meteo.com/en/docs"


def evidence(id_, title, text, url=None, **metadata):
    return {"id": id_, "title": title, "text": text, "url": url, **metadata}


CROP_GUIDES = (
    evidence("rice", "TNAU · Paddy soils", "For lowland paddy, clay or clay loam that retains water is favorable. The guide gives a soil pH of 5.5–6.5. Confirm a reliable water supply and the locally suitable rice production system.",
             f"{TNAU}/expert_system/paddy/cultivationpractices1.html", crop="Rice", keywords="clay black alluvial kharif reliable wet high rainfall"),
    evidence("maize", "TNAU · Maize production", "Maize needs a well-drained field. Choose rainfed or irrigated varieties and sowing dates for the local season. Water stress at flowering and grain development can reduce yield.",
             GUIDE, crop="Maize", keywords="loam sandy red alluvial kharif rabi limited reliable well drained"),
    evidence("wheat", "TNAU · Wheat production", "Wheat is a cool-season cereal. Assess the local sowing window, irrigation and the risk of heat near grain filling. Outside suitable areas, check state extension advice before selecting wheat.",
             GUIDE, crop="Wheat", keywords="loam alluvial rabi november december january cool reliable north"),
    evidence("groundnut", "TNAU · Groundnut in dryland agriculture", "Sandy loam and red soil are among the suitable soils. The dryland guide describes rainfed and irrigated production and early or late kharif in Tamil Nadu. Check water availability and drainage during establishment.",
             f"{TNAU}/agriculture/agri_majorareas_dryland_highyield_groundnut.html", crop="Groundnut", keywords="sandy loam red well drained kharif rainfed limited"),
    evidence("millet", "TNAU · Southern-zone dry-weather crop patterns", "The regional drought plans list pearl millet among alternatives when rainfall is limited. The example comes from southern Tamil Nadu. Establishment still requires adequate moisture and a locally adapted sowing date.",
             SOUTHERN, crop="Pearl millet", keywords="sandy loam red black limited rainfed low water dry kharif"),
    evidence("sorghum", "TNAU · Southern-zone crop patterns for sorghum", "The southern Tamil Nadu plans include sorghum for rainfed black or laterite soils and some drought scenarios. Select a local grain or fodder variety and check sowing moisture first.",
             SOUTHERN, crop="Sorghum", keywords="loam black red rainfed limited low water dry kharif rabi"),
    evidence("mung", "TNAU · Green gram seasons", "TNAU lists multiple green gram sowing windows and rice-fallow rotations in parts of Tamil Nadu. Check drainage and local variety recommendations before sowing, especially on land that held standing water.",
             f"{TNAU}/agriculture/pulses_greengram.html", crop="Green gram", keywords="loam sandy alluvial rice rainfed limited kharif rabi zaid rotation"),
    evidence("chickpea", "TNAU · Bengal gram production", "Bengal gram is a cool-season pulse. Consider well-drained ground, sowing moisture and the local rabi window. Avoid choosing poorly drained plots based on the season alone.",
             GUIDE, crop="Chickpea", keywords="black loam alluvial rabi cool limited rainfed rotation well drained"),
    evidence("tomato", "TNAU · Tomato field requirements", "Well-drained loamy soil rich in organic matter is favored. The guide lists a pH of 6.5–7.5. Assess water availability and drainage before planting in hot or wet conditions. Listed sowing months apply to the source region.",
             f"{TNAU}/horticulture/horti_vegetables_tomato_Soil.html", crop="Tomato", keywords="loam sandy red alluvial reliable well drained cash vegetable"),
    evidence("onion", "TNAU · Bellary onion field requirements", "The guide favors red loam to black soil with good drainage. Confirm the local onion variety and sowing period. Assess expected rainfall around planting and irrigation for bulb development.",
             f"{TNAU}/horticulture/horti_vegetables_bellaryonion.html", crop="Onion", keywords="loam red black reliable well drained rabi cash vegetable"),
    evidence("rotation", "TNAU · Crop selection and rotation", "Select crops using field conditions, water, season and marketing needs. Crop rotation can include pulses after suitable cereals; confirm the next crop's compatibility with the field and its local season.",
             f"{TNAU}/agriculture/agri_cropselect.html"),
    evidence("cauvery", "TNAU · Cauvery Delta rotations", "The delta guide distinguishes water, soil and season, with examples including rice followed by maize or pulses and rotations involving vegetables, onion or groundnut. These calendars apply to the Cauvery Delta.",
             f"{TNAU}/agriculture/agri_agrometeorology_croppingpattern_cauvery.html", keywords="cauvery delta thanjavur thiruvarur nagapattinam rice alluvial tamil nadu"),
)

MARKET_GUIDE = evidence(
    "mandi-method", "AGMARKNET · Wholesale price reporting",
    "The modal price describes the reported wholesale market. Arrivals indicate supply. Traded volume, when provided, is realized trade and can reflect both demand and supply. Neither proves buyer demand. Benchmark one mandi, commodity, variety and grade in INR per quintal.",
    "https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi",
)


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def retrieve_crop_guides(inputs):
    query = set(words(" ".join(str(inputs.get(field, "")) for field in (
        "location", "soil", "drainage", "irrigation", "season", "previous_crop", "goal", "weather_terms",
    ))))
    documents = [Counter(words(f"{doc.get('crop', '')} {doc['text']} {doc.get('keywords', '')}"))
                 for doc in CROP_GUIDES]
    frequency = Counter(word for counts in documents for word in counts)

    def relevance(index):
        counts = documents[index]
        return sum(log(1 + (len(documents) - frequency[word] + 0.5) / (frequency[word] + 0.5))
                   * counts[word] / (counts[word] + 1.2) for word in sorted(query & counts.keys()))

    ranked = sorted(range(len(documents)), key=relevance, reverse=True)
    selected = [CROP_GUIDES[index] for index in ranked if CROP_GUIDES[index].get("crop")][:8]
    selected.extend(doc for doc in CROP_GUIDES if doc["id"] == "rotation"
                    or (doc["id"] == "cauvery" and query & {"cauvery", "delta", "thanjavur", "thiruvarur", "nagapattinam"}))
    return selected


def planting_weather(location, planting_date, today):
    if (planting_date - today).days >= 7:
        return None, "The planting date is beyond the live seven-day forecast."
    try:
        geocode = httpx.get("https://geocoding-api.open-meteo.com/v1/search",
                            params={"name": location, "count": 10, "countryCode": "IN", "language": "en"}, timeout=5.0)
        geocode.raise_for_status()
        matches = geocode.json().get("results", [])
        name = location.split(",", 1)[0].strip().casefold()
        exact = [item for item in matches if item["name"].casefold() == name or name in item.get("postcodes", [])]
        candidates = exact or matches
        if len(candidates) != 1:
            return None, "A unique location could not be found. Try the nearest town with its state or a PIN code."
        place = candidates[0]
        response = httpx.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "Asia/Kolkata",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "forecast_days": 7,
        }, timeout=5.0)
        response.raise_for_status()
        daily = response.json()["daily"]
        rows = []
        for day, high, low, rain in zip(daily["time"], daily["temperature_2m_max"], daily["temperature_2m_min"],
                                         daily["precipitation_sum"], strict=True):
            if (planting_date <= date.fromisoformat(day) < today + timedelta(days=7)
                    and all(isinstance(value, (int, float)) and isfinite(value) for value in (high, low, rain))):
                rows.append((day, high, low, rain))
        if not rows:
            return None, "The weather service returned no usable days for this planting window."
        return {"place": ", ".join(filter(None, (place["name"], place.get("admin1")))),
                "from": rows[0][0], "to": rows[-1][0], "days": len(rows), "average_high": round(mean(row[1] for row in rows), 1),
                "lowest_temperature": min(row[2] for row in rows), "rainfall": round(sum(row[3] for row in rows), 1)}, None
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        return None, "Local weather is temporarily unavailable."
