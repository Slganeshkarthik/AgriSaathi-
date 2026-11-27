"""Curated government evidence and retrieval for farmer scheme research."""

from collections import Counter
import re


MYSCHEME = "https://www.myscheme.gov.in/"
REVIEWED_ON = "2026-11-24"
STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
)
GOALS = {
    "any": "Find relevant schemes", "income": "Income or livelihood support", "insurance": "Crop insurance",
    "credit": "Farm credit", "irrigation": "Irrigation or solar pumps", "soil": "Soil testing",
    "storage": "Storage or post-harvest infrastructure", "pension": "Farmer pension",
}
ROLES = {"unknown": "Prefer not to say", "owner": "Owner-cultivator", "tenant": "Tenant or sharecropper",
         "landless": "Landless agricultural household"}
LAND_BANDS = {"unknown": "Prefer not to say", "under-two": "Up to 2 hectares", "over-two": "Over 2 hectares"}
AGE_BANDS = {"unknown": "Prefer not to say", "18-40": "18 to 40", "other": "Outside 18 to 40"}


def scheme(id_, title, goal, benefit, criteria, action, source_url, action_url, terms, *, state=None, roles=()):
    return {"id": id_, "title": title, "goal": goal, "benefit": benefit, "criteria": criteria, "action": action,
            "url": source_url, "action_url": action_url, "terms": terms, "state": state, "roles": roles}


SCHEMES = (
    scheme("pm-kisan", "PM-KISAN", "income", "Income support for eligible farmer families with cultivable land.",
           "Cultivable land must be recorded in the family's name. Exclusions include institutional holders and certain households based on tax, occupation or public employment.",
           "Check the latest eligibility and registration or e-KYC options on the PM-KISAN portal.",
           "https://pmkisan.gov.in/Documents/RevisedPM-KISANOperationalGuidelines%28English%29.pdf", "https://pmkisan.gov.in/",
           "income cash instalment landholder land record patta khatauni khata 7/12 cultivable पीएम किसान जमीन", roles=("owner",)),
    scheme("pmfby", "Pradhan Mantri Fasal Bima Yojana (PMFBY)", "insurance", "Insurance for specified risks to notified crops.",
           "Check your state, district, crop and season notification and the current enrolment cutoff. Tenants and sharecroppers need evidence accepted by the state.",
           "Use Farmer Corner to check the notified crop and enrolment details for the current season.",
           "https://pmfby.gov.in/faq", "https://pmfby.gov.in/",
           "crop loss insurance premium hail flood drought lease sowing kharif rabi tenant sharecrop फसल बीमा", roles=("owner", "tenant")),
    scheme("kcc", "Kisan Credit Card (KCC)", "credit", "Bank credit for cultivation, farm expenses and eligible allied activities.",
           "Owner-cultivators, tenants, oral lessees and sharecroppers may be considered. Banks check cultivation evidence and their lending requirements.",
           "Ask your bank or cooperative about its KCC application and acceptable cultivation records.",
           "https://rbi.org.in/ScriptS/BS_ViewMasDirections.aspx?id=13522", None,
           "credit loan bank working capital dairy fishery lease oral lessee tenant cooperative sharecrop ऋण", roles=("owner", "tenant")),
    scheme("pdmc", "Per Drop More Crop (PDMC)", "irrigation", "Support for micro-irrigation such as drip and sprinkler systems.",
           "States and Union Territories implement the programme. Check local components, water and land requirements, application windows and pre-approval.",
           "Check with the state agriculture or horticulture department before buying equipment.",
           "https://www.pib.gov.in/PressNoteDetails.aspx?ModuleId=3&NoteId=159757&id=159757&lang=1&reg=46", None,
           "irrigation drip sprinkler micro water subsidy water harvesting सिंचाई ठिबक பாசனம்", roles=("owner", "tenant")),
    scheme("soil-health", "Soil Health Card", "soil", "Soil testing results and field-specific nutrient recommendations.",
           "A soil sample is collected and tested through local arrangements. Ask the agriculture office how to have your field sampled.",
           "Find local sampling guidance or use the portal to track a sample and find its card.",
           "https://soilhealth.dac.gov.in/files/FAQ_Final_English.pdf", "https://soilhealth.dac.gov.in/",
           "soil test sample nutrient fertilizer pH soil health card मिट्टी मृदा மண்", roles=("owner", "tenant")),
    scheme("aif", "Agriculture Infrastructure Fund (AIF)", "storage", "Interest-supported financing for eligible infrastructure projects.",
           "Individual farmers and eligible groups can propose projects such as warehouses, grading or cold storage. Project rules, lending and the application window must be checked.",
           "Check project categories and the current financing window on the official portal.",
           "https://agriinfra.dac.gov.in/Content/DocAttachment/FINALSchemeGuidelinesAIF.pdf", "https://agriinfra.dac.gov.in/",
           "storage warehouse cold chain grading pack house post harvest infrastructure processing भंडारण", roles=("owner",)),
    scheme("pm-kmy", "PM Kisan Maan-Dhan Yojana (PM-KMY)", "pension", "A voluntary, contributory pension for eligible small and marginal farmers.",
           "Entry is for ages 18 to 40 with up to two hectares of cultivable land in the applicable land records. Verify record-date rules and exclusions.",
           "Check the official programme details and ask a Common Service Centre about enrolment.",
           "https://pmkisan.gov.in/Documents/PMKMYFAQs.pdf", "https://eshram.gov.in/Schemes",
           "retirement pension age birth small marginal holding hectare land pensioner पेंशन", roles=("owner",)),
    scheme("pm-kusum", "PM-KUSUM", "irrigation", "The programme covered standalone agricultural solar pumps and solarisation of grid-connected pumps.",
           "The published scheme period ran through March 2026. Check any current extension or successor and whether your state is taking fresh applications.",
           "Use the MNRE portal to identify the state implementing agency and verify fresh intake before paying anyone.",
           "https://mnre.gov.in/offerings/schemes-and-services/details/pradhan-mantri-kisan-urja-suraksha-evam-utthaan-mahabhiyaan-pm-kusum-kzM2IjMtQWa",
           "https://pmkusum.mnre.gov.in/", "solar pump photovoltaic grid power electricity सौर पंप", roles=("owner",)),
    scheme("mh-namo", "Namo Shetkari Maha Sanman Nidhi", "income", "Maharashtra income support linked to PM-KISAN.",
           "The Maharashtra resolution links eligibility to enrolment and eligibility under PM-KISAN. Verify the current state beneficiary rules and record status.",
           "Check PM-KISAN status and confirm the state benefit with the Maharashtra agriculture office.",
           "https://gr.maharashtra.gov.in/Site/Upload/Government%20Resolutions/Marathi/202306151745513101.pdf", "https://pmkisan.gov.in/",
           "namo shetkari maha maharashtra income लाभ नमो शेतकरी सातबारा", state="Maharashtra", roles=("owner",)),
    scheme("odisha-cm-kisan", "Odisha CM KISAN", "income", "Cultivation support for qualifying small and marginal farmers and livelihood support for qualifying landless agricultural households.",
           "The categories have different requirements. The Odisha portal requires an AgriStack Farmer ID for registration.",
           "Use the CM KISAN portal to check the criteria and register under the applicable category.",
           "https://agri.odisha.gov.in/en/schemes-agriculture/agriculture/cm-kisan", "https://cmkisan.odisha.gov.in/",
           "odisha landless livelihood marginal household agri stack cm kisan କୃଷକ", state="Odisha", roles=("owner", "landless")),
)

IRRIGATION_PORTALS = {
    "Maharashtra": "https://mahadbt.maharashtra.gov.in/Farmer/SchemeData/SchemeData?str=E9DDFA703C38E51AC7B56240D6D84F28",
    "Tamil Nadu": "https://www.tnagrisnet.tn.gov.in/esevai/",
}


def tokens(text):
    return set(re.findall(r"[^\W_]+", text.casefold()))


def private_state(passages):
    text = " ".join(passage["text"] for passage in passages).casefold()
    mentioned = [state for state in STATES if re.search(rf"(?<!\w){re.escape(state.casefold())}(?!\w)", text)]
    return mentioned[0] if len(mentioned) == 1 else None


def retrieve_schemes(profile, passages=()):
    region = profile["state"] or private_state(passages)
    evidence_words = Counter(word for passage in passages for word in tokens(passage["text"]))
    available = [item for item in SCHEMES if not item["state"] or item["state"] == region]

    def relevance(item):
        return (profile["goal"] == item["goal"], bool(item["state"]), profile["role"] in item["roles"],
                sum(min(evidence_words[word], 2) for word in tokens(item["terms"])))

    candidates = sorted(available, key=relevance, reverse=True)
    route = IRRIGATION_PORTALS.get(region)
    return [{**item, "action_url": route} if item["id"] == "pdmc" and route else item for item in candidates[:5]]


def official_evidence(item):
    return {"id": item["id"], "title": item["title"], "text": " ".join(filter(None, (
        f"Scope: {item['state']}." if item["state"] else "Scope: India, subject to local implementation.",
        item["benefit"], item["criteria"], item["action"],
    )))}
