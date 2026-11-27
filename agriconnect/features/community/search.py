"""Full-text index and query planning for the farmer community."""

from dataclasses import dataclass
from itertools import groupby
import unicodedata


STOP_WORDS = frozenset("a an and are can could do for how i in is my of on or should the to what when where with".split())
SEARCH_COLUMNS = "title, content, crop, topic, author_name, username"


def migrate_search(db, topics):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'community_search'").fetchone():
        return

    db.execute(f"""
        CREATE VIRTUAL TABLE community_search USING fts5({SEARCH_COLUMNS},
            tokenize="porter unicode61 remove_diacritics 2 categories 'L* N* Co M*'", prefix='3 4')
    """)

    db.execute("""CREATE TABLE community_search_topics (id TEXT PRIMARY KEY, label TEXT NOT NULL)""")
    db.executemany("INSERT INTO community_search_topics VALUES (?, ?)", topics.items())
    db.execute("""
        CREATE VIEW community_search_source AS
        SELECT post.id, post.title, post.content, replace(post.crop, '-', ' ') AS crop,
               post.topic || ' ' || coalesce(topic.label, '') AS topic,
               coalesce(details.name, '') AS author_name, post.username
        FROM community_posts post
        LEFT JOIN community_search_topics topic ON post.topic = topic.id
        LEFT JOIN user_details details ON post.username = details.username
    """)

    copy_rows = f"""
        INSERT INTO community_search (rowid, {SEARCH_COLUMNS})
        SELECT id, {SEARCH_COLUMNS} FROM community_search_source
    """
    for name, event, statements in (
        ("insert", "INSERT", f"{copy_rows} WHERE id = new.id;"),
        ("update", "UPDATE OF title, content, crop, topic, username", f"""
            DELETE FROM community_search WHERE rowid = old.id;
            {copy_rows} WHERE id = new.id;
        """),
        ("delete", "DELETE", "DELETE FROM community_search WHERE rowid = old.id;"),
    ):
        db.execute(f"CREATE TRIGGER community_search_post_{name} AFTER {event} ON community_posts BEGIN {statements} END")

    for name, event, usernames in (
        ("insert", "INSERT", "new.username"),
        ("update", "UPDATE OF name, username", "old.username, new.username"),
        ("delete", "DELETE", "old.username"),
    ):
        db.execute(f"""
            CREATE TRIGGER community_search_author_{name} AFTER {event} ON user_details BEGIN
                DELETE FROM community_search WHERE rowid IN (
                    SELECT id FROM community_posts WHERE username IN ({usernames})
                );
                {copy_rows} WHERE username IN ({usernames});
            END
        """)
    db.execute("CREATE INDEX IF NOT EXISTS community_posts_author ON community_posts (username)")
    db.execute(copy_rows)


def tokens(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return tuple("".join(group) for is_word, group in groupby(
        normalized, lambda char: char.isalnum() or unicodedata.category(char).startswith("M")
    ) if is_word)


def alias_lookup(groups):
    result = {}
    for group in groups:
        variants = tuple(dict.fromkeys(tokens(name) for name in group))
        for variant in variants:
            result[variant] = variants
    return result


@dataclass(frozen=True)
class SearchPlan:
    match: str
    title_phrase: str
    correction: str = ""


def match_expression(words, aliases, *, prefixes=False):
    groups = []
    index = 0
    max_alias_size = max(map(len, aliases), default=1)
    while index < len(words):
        for size in range(min(max_alias_size, len(words) - index), 0, -1):
            phrase = words[index:index + size]
            if phrase in aliases or size == 1:
                alternatives = aliases.get(phrase, (phrase,))
                break
        index += len(phrase)
        terms = [f'"{" ".join(term)}"' for term in alternatives]
        if len(terms) > 1:
            groups.append("(" + " OR ".join(terms) + ")")
        else:
            prefix = prefixes and len(phrase) == 1 and len(phrase[0]) >= 3
            groups.append(terms[0] + ("*" if prefix else ""))
    return " AND ".join(dict.fromkeys(groups))


def one_typo(word, candidate):
    if len(word) == len(candidate):
        differences = [index for index, pair in enumerate(zip(word, candidate)) if pair[0] != pair[1]]
        if len(differences) == 1:
            return True
        if len(differences) == 2:
            first, second = differences
            return second == first + 1 and word[first] == candidate[second] and word[second] == candidate[first]
        return False
    short, long = sorted((word, candidate), key=len)
    if len(long) != len(short) + 1:
        return False
    first = next((index for index, pair in enumerate(zip(short, long)) if pair[0] != pair[1]), len(short))
    return short[first:] == long[first + 1:]


def corrected_crop(words, spellings):
    for index, word in enumerate(words):
        if len(word) < 4 or not word.isascii() or not word.isalpha() or word in spellings:
            continue
        close = {crop for name, crop in spellings.items() if one_typo(word, name)}
        if len(close) == 1:
            return (*words[:index], *tokens(close.pop()), *words[index + 1:])
    return ()


def search_plans(text, aliases, spellings):
    original = tokens(text)
    if not original:
        return
    words = tuple(word for word in original if word not in STOP_WORDS) or original
    phrase = " ".join(words)
    exact = match_expression(words, aliases)
    yield SearchPlan(exact, phrase)
    prefix = match_expression(words, aliases, prefixes=True)
    if prefix != exact:
        yield SearchPlan(prefix, phrase)
    corrected = corrected_crop(words, spellings)
    if corrected:
        phrase = " ".join(corrected)
        yield SearchPlan(match_expression(corrected, aliases, prefixes=True), phrase, phrase)
