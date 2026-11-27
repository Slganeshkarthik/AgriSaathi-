"""Crop tags, feed queries and backward-compatible storage for community discussions."""

from collections import defaultdict
import re

from .search import alias_lookup, migrate_search, search_plans


CROPS = {
    "general": "General farming",
    "banana": "Banana",
    "black-gram": "Black gram (urad)",
    "brinjal": "Brinjal (eggplant)",
    "cabbage": "Cabbage",
    "capsicum": "Capsicum",
    "chickpea": "Chickpea (chana)",
    "chilli": "Chilli",
    "coconut": "Coconut",
    "cotton": "Cotton",
    "cucumber": "Cucumber",
    "finger-millet": "Finger millet (ragi)",
    "grape": "Grape",
    "green-gram": "Green gram (moong)",
    "groundnut": "Groundnut (peanut)",
    "maize": "Maize (corn)",
    "mango": "Mango",
    "mustard": "Mustard",
    "okra": "Okra (bhindi)",
    "onion": "Onion",
    "pearl-millet": "Pearl millet (bajra)",
    "pigeon-pea": "Pigeon pea (tur)",
    "potato": "Potato",
    "rice": "Rice (paddy)",
    "sorghum": "Sorghum (jowar)",
    "soybean": "Soybean",
    "sugarcane": "Sugarcane",
    "tomato": "Tomato",
    "turmeric": "Turmeric",
    "wheat": "Wheat",
    "other": "Other crop",
}

ALIASES = {
    "black-gram": ("urad", "blackgram"),
    "brinjal": ("eggplant", "aubergine"),
    "capsicum": ("bell pepper",),
    "chickpea": ("chana", "bengal gram"),
    "chilli": ("chili", "chilies", "chillies"),
    "finger-millet": ("ragi",),
    "green-gram": ("moong", "mung bean", "greengram"),
    "groundnut": ("peanut",),
    "maize": ("corn",),
    "okra": ("bhindi", "lady's finger"),
    "pearl-millet": ("bajra",),
    "pigeon-pea": ("arhar", "tur dal", "toor dal"),
    "rice": ("paddy", "dhan", "dhaan"),
    "sorghum": ("jowar",),
    "soybean": ("soya bean",),
}

TOPICS = {
    "general": "General discussion",
    "planting": "Planting & seed selection",
    "pests": "Pests & diseases",
    "soil": "Soil & nutrients",
    "water": "Irrigation & weather",
    "harvest": "Harvest & storage",
    "market": "Markets & prices",
}

TITLE_LIMIT = 120
CONTENT_LIMIT = 4000
REPLY_LIMIT = 2000
SEARCH_LIMIT = 100
PAGE_SIZE = 20
SORTS = {"newest": "post.id DESC",
         "discussed": "reply_count DESC, post.id DESC",
         "relevance": "post.id DESC"}
REPLY_FILTERS = {"unanswered": "reply_count = 0", "answered": "reply_count > 0"}


def crop_names(crop):
    names = (crop.replace("-", " "), *ALIASES.get(crop, ()))
    return tuple(sorted({form for name in names for form in (name, name + ("es" if name.endswith(("ato", "ngo")) else "s"))}))


CROP_NAMES = {crop: crop_names(crop) for crop in CROPS if crop not in {"general", "other"}}
CROP_PATTERNS = {crop: re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, names)) + r")(?!\w)")
                 for crop, names in CROP_NAMES.items()}
SEARCH_ALIASES = alias_lookup((*CROP_NAMES.values(), ("leaf", "leaves")))
CROP_SPELLINGS = {name: crop for crop, names in CROP_NAMES.items() for name in names if name.isascii() and name.isalpha()}


def infer_crop(title, content):
    """Use a single clear crop in the title, then the post text."""
    for text in (title, content):
        normalized = text.casefold().replace("-", " ").replace("’", "'")
        crops = [key for key, pattern in CROP_PATTERNS.items() if pattern.search(normalized)]
        if crops:
            return crops[0] if len(crops) == 1 else "general"
    return "general"


def migrate_community(db):
    # Serialize the schema check so multiple app workers can start on the same database.
    db.execute("BEGIN IMMEDIATE")
    columns = {row[1] for row in db.execute("PRAGMA table_info(community_posts)")}
    if "crop" not in columns:
        db.execute("ALTER TABLE community_posts ADD COLUMN crop TEXT NOT NULL DEFAULT 'general'")
        rows = db.execute("SELECT id, title, content FROM community_posts").fetchall()
        db.executemany("UPDATE community_posts SET crop = ? WHERE id = ?",
                       [(infer_crop(title, content), post_id) for post_id, title, content in rows])
    if "topic" not in columns:
        db.execute("ALTER TABLE community_posts ADD COLUMN topic TEXT NOT NULL DEFAULT 'general'")
    db.execute("CREATE INDEX IF NOT EXISTS community_posts_crop ON community_posts (crop, id)")
    db.execute("CREATE INDEX IF NOT EXISTS community_replies_post ON community_replies (post_id, id)")
    migrate_search(db, TOPICS)


def post_fields(data):
    title = field_text(data, "title", "Title", TITLE_LIMIT)
    content = field_text(data, "content", "Post", CONTENT_LIMIT)
    crop = data.get("crop")
    topic = data.get("topic", "general")
    if crop in (None, ""):
        crop = infer_crop(title, content)
    if not isinstance(crop, str) or crop not in CROPS:
        raise ValueError("Choose a crop from the list.")
    if not isinstance(topic, str) or topic not in TOPICS:
        raise ValueError("Choose a discussion topic from the list.")
    return title, content, crop, topic


def field_text(data, key, label, limit):
    raw = data.get(key)
    text = raw.strip() if isinstance(raw, str) else ""
    if not text or len(text) > limit or any(0xD800 <= ord(char) <= 0xDFFF or char == "\x00" for char in text):
        raise ValueError(f"{label} must be between 1 and {limit:,} characters.")
    return text


def feed_filters(params):
    filters = {key: params.get(key, "") for key in ("crop", "topic", "replies", "q", "post", "page")}
    selections = (("crop", CROPS), ("topic", TOPICS), ("replies", REPLY_FILTERS))
    for key, allowed in selections:
        if filters[key] and filters[key] not in allowed:
            raise ValueError(f"Choose a valid {key} filter.")
    filters["q"] = filters["q"].strip()
    if len(filters["q"]) > SEARCH_LIMIT or any(0xD800 <= ord(char) <= 0xDFFF for char in filters["q"]):
        raise ValueError(f"Search with up to {SEARCH_LIMIT} characters.")
    filters["sort"] = params.get("sort", "relevance" if filters["q"] else "newest")
    if filters["sort"] not in SORTS:
        raise ValueError("Choose a valid sort order.")
    for name, maximum in (("post", 2**63 - 1), ("page", 100_000)):
        value = filters[name]
        if value and (not re.fullmatch(r"[0-9]{1,19}", value) or not 1 <= int(value) <= maximum):
            raise ValueError(f"Choose a valid {name}.")
        filters[name] = int(value) if value else None
    return filters


def select_posts(db, filters, plan=None):
    where = []
    values = []
    search_join = ""
    order = SORTS[filters["sort"]]
    if filters["post"]:
        where.append("post.id = ?")
        values.append(filters["post"])
    else:
        for field in ("crop", "topic"):
            if filters[field]:
                where.append(f"post.{field} = ?")
                values.append(filters[field])
        if filters["replies"]:
            where.append(REPLY_FILTERS[filters["replies"]])
        if plan:
            search_join = "JOIN community_search ON community_search.rowid = post.id"
            where.append("community_search MATCH ?")
            values.append(plan.match)
            if filters["sort"] == "relevance":
                order = """(post.id NOT IN (
                               SELECT rowid FROM community_search WHERE community_search MATCH ?
                           )),
                           bm25(community_search, 8.0, 1.0, 4.0, 2.0, 1.5, 1.5), post.id DESC"""
                values.append(f'title : "{plan.title_phrase}"')
    clause = "WHERE " + " AND ".join(where) if where else ""
    page = filters["page"]
    limit = "LIMIT ? OFFSET ?" if page else ""
    if page:
        values += [PAGE_SIZE + 1, (page - 1) * PAGE_SIZE]

    return db.execute(f"""
        SELECT post.id, post.username, post.title, post.content, post.image_path, post.created_at, post.crop, post.topic,
               coalesce(nullif(details.name, ''), post.username) AS author_name,
               (SELECT count(*) FROM community_replies WHERE post_id = post.id) AS reply_count
        FROM community_posts post LEFT JOIN user_details details ON details.username = post.username
        {search_join}
        {clause} ORDER BY {order} {limit}
    """, values).fetchall()


def ranked_posts(db, filters):
    if filters["post"] or not filters["q"]:
        return select_posts(db, filters), ""
    for plan in search_plans(filters["q"], SEARCH_ALIASES, CROP_SPELLINGS):
        rows = select_posts(db, filters, plan)
        if rows:
            return rows, plan.correction
        # Keep the same search tier when a caller requests a page past the last match.
        if (filters["page"] or 1) > 1 and select_posts(db, {**filters, "page": 1}, plan):
            return [], plan.correction
    return [], ""


def feed_posts(db, filters):
    data, correction = ranked_posts(db, filters)
    page = filters["page"]
    more = bool(page and len(data) > PAGE_SIZE)
    posts = [dict(row) for row in (data[:PAGE_SIZE] if page else data)]

    replies = defaultdict(list)
    for offset in range(0, len(posts), 200):
        ids = [post["id"] for post in posts[offset:offset + 200]]
        rows = db.execute(f"""
            SELECT reply.post_id, reply.id, reply.username, reply.content, reply.created_at,
                   coalesce(nullif(details.name, ''), reply.username) AS author_name
            FROM community_replies reply LEFT JOIN user_details details ON details.username = reply.username
            WHERE reply.post_id IN ({', '.join('?' for _ in ids)}) ORDER BY reply.id
        """, ids)
        for row in rows:
            reply = dict(row)
            replies[reply.pop("post_id")].append(reply)

    for post in posts:
        post.update(crop_label=CROPS.get(post["crop"], CROPS["general"]),
                    topic_label=TOPICS.get(post["topic"], TOPICS["general"]), replies=replies[post["id"]])
    return posts, more, correction
