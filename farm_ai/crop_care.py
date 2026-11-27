"""Grounded crop-protection triage for the AgriConnect site assistant."""

import re

from agriconnect.features.community.repository import CROPS, infer_crop

from .decision_models import object_schema
from .government_schemes import STATES


TOMATO_GUIDE = {
    "label": "NIPHM · Integrated pest management for tomato",
    "href": "https://niphm.gov.in/IPMPackages/Tomato-R.pdf",
}
IPM_DIRECTORY = {
    "label": "India.gov.in · Crop-specific pest management guides",
    "href": "https://www.india.gov.in/category/agriculture-rural-environment/subcategory/resources-for-agriculture/details/information-on-integrated-pest-management-package-for-different-crops",
}
INDIAN_LABEL = {
    "label": "PPQS · Tomato uses on the cyantraniliprole label",
    "href": "https://ppqs.gov.in/sites/default/files/cyantraniliprole_10.26_od93ffmc_india_private_limited_1.pdf",
}

TOMATO_PESTS = {
    "whitefly": {
        "title": "whiteflies",
        "named": r"\bwhite\s*(?:flies|fly)\b|\bbemisia\b",
        "clue": r"\b(?:tiny|small)\s+white\s+(?:insects?|bugs?)\b",
        "text": "Check under the leaves for tiny white adults that fly up when disturbed. Use yellow sticky traps to monitor their numbers.",
        "source": {"label": "TNAU · Tomato whitefly", "href": "https://www.agritech.tnau.ac.in/crop_protection/tomato/tomato_4.html"},
    },
    "leafminer": {
        "title": "leafminers",
        "named": r"\bleaf\s*miner[s]?\b|\bliriomyza\b",
        "clue": r"\b(?:winding|serpentine|zigzag|squiggly)\b.{0,45}\b(?:tracks?|lines?|tunnels?|trails?|mines?)\b",
        "text": "Look for winding tunnels inside the leaves. Remove mined leaves when practical and check nearby plants for fresh damage.",
        "source": {"label": "TNAU · Tomato leafminer", "href": "https://www.agritech.tnau.ac.in/crop_protection/tomato/tomato_2.html"},
    },
    "fruit_borer": {
        "title": "fruit borers",
        "named": r"\b(?:fruit\s+borers?|helicoverpa)\b",
        "clue": r"\bholes?\s+(?:in|on)\s+(?:the\s+)?(?:fruits?|tomatoes)\b|\b(?:fruits?|tomatoes)\b.{0,30}\bholes?\b",
        "text": "Check for round entry holes and caterpillars inside or near the damaged fruit. Remove affected fruit and inspect nearby fruit for new damage.",
        "source": {"label": "TNAU · Tomato fruit borer", "href": "https://www.agritech.tnau.ac.in/crop_protection/tomato/tomato_1.html"},
    },
}

PESTICIDE = re.compile(r"\b(?:pesti?cides?|insecticides?|fungicides?|weedkillers?|herbicides?)\b", re.I)
SPRAY = re.compile(r"\b(?:spray(?:ing)?|spry)\b", re.I)
ADVICE = re.compile(r"\b(?:spray(?:ing)?|spry|best|apply|recommend|use|control|treat|kill|prevent)\b", re.I)
SYMPTOMS = re.compile(
    r"\b(?:pests?|insects?|bugs?|caterpillars?|white\s*(?:fly|flies)|(?:leaf|fruit)\s*(?:miners?|borers?)|"
    r"holes?|(?:yellow|curl|wilt|dry)(?:ing)?|(?:brown|black|leaf)\s+spots?|blight|webbing|tunnels?|trails?|"
    r"sticky leaves|damage[d]?|dying|eating|attacking)\b",
    re.I,
)
SHOPPING = re.compile(r"\b(?:price|cost|buy|sell|stock|shop|store|catalog|cart|order|checkout)\b", re.I)
LOOKUP = re.compile(r"^(?:(?:please|can you|could you)\s+)*(?:find|search for|show|look up)\b", re.I)
NEGATION = re.compile(r"\b(?:no|none|not|without|never|haven't|don't)\b", re.I)
INDIA = re.compile(r"\b(?:India|" + "|".join(map(re.escape, STATES)) + r")\b", re.I)
HARVEST = re.compile(r"\b(?:harvest(?:ing)?|picking|fruiting|flowering|seedlings?)\b", re.I)
GROWING = re.compile(r"\b(?:i (?:grow|planted)|i(?:['’]m| am) (?:growing|planting)|my (?:crop|plants?) (?:is|are))\b", re.I)
LABEL_CHECK = "If spraying is needed, check that the label lists your crop and pest, and follow the label’s waiting period before harvest."


def shopping_request(message):
    return SHOPPING.search(message) or (LOOKUP.match(message) and not ADVICE.search(message))


def care_question(message, crop):
    if shopping_request(message):
        return False
    if PESTICIDE.search(message):
        return crop != "general" or bool(ADVICE.search(message))
    return crop != "general" and bool(SYMPTOMS.search(message) or SPRAY.search(message))


def care_context(message, history):
    if shopping_request(message):
        return None
    crop = infer_crop("", message)
    earlier = [item["content"] for item in history if item["role"] == "user"][-8:]
    if care_question(message, crop):
        if crop != "general":
            return crop, [message]
    else:
        follow_up = SYMPTOMS.search(message) or INDIA.search(message) or HARVEST.search(message) or SPRAY.search(message)
        if not follow_up:
            return None

    # Carry only the recent crop-care exchange into follow-up questions.
    for index in range(len(earlier) - 1, -1, -1):
        previous = earlier[index]
        previous_crop = infer_crop("", previous)
        growing = (previous_crop != "general" and GROWING.search(previous)
                   and (SYMPTOMS.search(message) or SPRAY.search(message) or PESTICIDE.search(message)))
        if care_question(previous, previous_crop) or growing:
            if crop != "general" and previous_crop not in ("general", crop):
                break
            observations = [turn for turn in earlier[index:] if not shopping_request(turn)]
            return previous_crop if crop == "general" else crop, [*observations, message]
    return (crop, [message]) if care_question(message, crop) else None


def observed_pest(observations):
    for message in reversed(observations):
        if NEGATION.search(message):
            return "", False
        matches = {
            key: bool(re.search(pest["named"], message, re.I))
            for key, pest in TOMATO_PESTS.items()
            if re.search(pest["named"], message, re.I) or re.search(pest["clue"], message, re.I)
        }
        if len(matches) == 1:
            return next(iter(matches.items()))
        if matches:
            break
    return "", False


def model_pest(observations, assess):
    candidates = ("uncertain", *TOMATO_PESTS)
    evidence = [{"id": key, "title": pest["title"], "text": pest["text"]} for key, pest in TOMATO_PESTS.items()]
    schema = object_schema(pest={"type": "string", "enum": list(candidates)})

    def validate(result):
        if result["pest"] not in candidates:
            raise ValueError("Unrecognized crop-care suggestion")
        return result["pest"]

    reviews = assess(
        "Identify a possible tomato pest only when a specific reported observation fits the evidence. "
        "Yellowing, curling, spots or a pesticide request alone do not identify an insect. "
        "Use 'uncertain' for missing, conflicting, or nonspecific evidence. Return only a pest ID.",
        {"observations": observations}, evidence, schema, validate,
    )
    choices = {review["result"] for review in reviews if review["status"] == "used"}
    return next(iter(choices)) if len(choices) == 1 and "uncertain" not in choices else ""


def crop_care_reply(crop, observations, assess):
    if crop != "tomato":
        plant = f"your {CROPS[crop].split(' (')[0].lower()}" if crop != "general" else "the crop"
        question = "What symptoms do you see, and where are you growing it?"
        if crop == "general":
            question = "Which crop are you growing, what damage do you see, and where are you growing it?"
        return {
            "response": f"Choose a spray once you know what is damaging {plant}. "
                        f"Inspect the undersides of leaves and any damaged stems or fruit. {question}",
            "links": [IPM_DIRECTORY],
        }

    pest_id, named = observed_pest(observations)
    if not pest_id and any(SYMPTOMS.search(message) for message in observations):
        pest_id = model_pest(observations, assess)
    pest = TOMATO_PESTS.get(pest_id)
    if not pest:
        return {
            "response": "The right spray for tomatoes depends on the cause. First check for tiny white insects "
                        "under the leaves, winding tunnels in the leaves, or holes in the fruit. "
                        "What damage do you see, where are you growing the tomatoes, and how soon will you harvest?",
            "links": [TOMATO_GUIDE],
        }

    links = [pest["source"], TOMATO_GUIDE]
    response = f"On tomatoes, {pest['title']} are one possibility. {pest['text']}"
    in_india = any(INDIA.search(message) for message in observations)
    if named and in_india:
        response += (" If you've confirmed the pest and need a spray in India, the linked PPQS label "
                     "for cyantraniliprole 10.26% OD lists this tomato use. Compare it with the label on your product.")
        links.append(INDIAN_LABEL)
    question = "How soon will you harvest?" if in_india else "Where are you growing them, and how soon will you harvest?"
    response += f" {LABEL_CHECK} {question}"
    return {"response": response, "links": links}
