"""Minimal AniList GraphQL client for resolving missing anime cover art."""

import json
import re
import urllib.error
import urllib.request

ANILIST_ENDPOINT = 'https://graphql.anilist.co'
ANILIST_USER_AGENT = 'AnimeArchive/1.0 (+https://github.com/Aswanidev-vs/AnimeArchive)'

COVER_SEARCH_QUERY = """
query ($search: String!) {
  Page(perPage: 8) {
    media(search: $search, type: ANIME, sort: SEARCH_MATCH, isAdult: false) {
      id
      title { romaji english native }
      synonyms
      coverImage { extraLarge large medium }
    }
  }
}
"""


class AniListError(Exception):
    """A network, HTTP, or GraphQL failure from AniList."""


def _normalize_title(value) -> str:
    return ''.join(ch for ch in str(value).casefold() if ch.isalnum())


def _tokenize(value) -> list[str]:
    return [token for token in re.split(r'[^a-z0-9]+', str(value).casefold()) if token]


def _title_values(entry: dict) -> list[str]:
    title = entry.get('title') if isinstance(entry.get('title'), dict) else {}
    values = [title.get('romaji'), title.get('english'), title.get('native')]
    synonyms = entry.get('synonyms')
    if isinstance(synonyms, list):
        values.extend(synonyms)
    return [value.strip() for value in values if isinstance(value, str) and value.strip()]


def _cover_url(entry: dict) -> str:
    cover = entry.get('coverImage') if isinstance(entry.get('coverImage'), dict) else {}
    for key in ('extraLarge', 'large', 'medium'):
        value = cover.get(key)
        if isinstance(value, str) and value.strip().startswith(('http://', 'https://')):
            return value.strip()
    return ''


def pick_best_media(query: str, media: list) -> dict | None:
    """Choose the closest AniList entry for `query` (exact title first, then overlap)."""
    if not media:
        return None
    query_norm = _normalize_title(query)
    for entry in media:
        if not isinstance(entry, dict):
            continue
        if query_norm and query_norm in {_normalize_title(value) for value in _title_values(entry)}:
            if _cover_url(entry):
                return entry

    query_tokens = set(_tokenize(query))
    best = None
    best_key = None
    for entry in media:
        if not isinstance(entry, dict):
            continue
        variants = _title_values(entry)
        overlaps = [len(query_tokens & set(_tokenize(value))) for value in variants]
        overlap = max(overlaps) if overlaps else 0
        diffs = [
            abs(len(_normalize_title(value)) - len(query_norm))
            for value in variants
            if _normalize_title(value)
        ]
        diff = min(diffs) if diffs else 10 ** 6
        key = (overlap, -diff)
        if best_key is None or key > best_key:
            best_key = key
            best = entry
    return best


def search_anime_media(search: str, timeout: float = 15) -> list:
    search = (search or '').strip()
    if not search:
        return []
    body = json.dumps({
        'query': COVER_SEARCH_QUERY,
        'variables': {'search': search},
    }).encode('utf-8')
    request = urllib.request.Request(
        ANILIST_ENDPOINT,
        data=body,
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': ANILIST_USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            parsed = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        raise AniListError(f'AniList returned HTTP {exc.code}.') from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AniListError('AniList could not be reached.') from exc
    except ValueError as exc:
        raise AniListError('AniList returned invalid JSON.') from exc
    if not isinstance(parsed, dict):
        return []
    data = parsed.get('data') if isinstance(parsed.get('data'), dict) else {}
    page = data.get('Page') if isinstance(data, dict) and isinstance(data.get('Page'), dict) else {}
    media = page.get('media') if isinstance(page, dict) else None
    errors = parsed.get('errors')
    if isinstance(errors, list) and errors and not isinstance(media, list):
        raise AniListError('AniList search failed.')
    return [entry for entry in media if isinstance(entry, dict)] if isinstance(media, list) else []


def fetch_anime_cover(title: str, alt_title: str = '', timeout: float = 15) -> str:
    """Return the best AniList cover URL for a title (or '' when unavailable)."""
    queries = []
    for candidate in (title, alt_title):
        if isinstance(candidate, str) and candidate.strip():
            cleaned = candidate.strip()
            if cleaned.casefold() not in {item.casefold() for item in queries}:
                queries.append(cleaned)
    for query in queries:
        best = pick_best_media(query, search_anime_media(query, timeout=timeout))
        if best is not None:
            cover = _cover_url(best)
            if cover:
                return cover
    return ''
