"""Hosted, stateless MCP (Model Context Protocol) endpoint.

Speaks JSON-RPC 2.0 over Streamable HTTP at ``POST /api/mcp/`` using personal
API tokens (``Authorization: Bearer <token>`` or ``X-API-Key``). No session,
no cookies and no CSRF: the endpoint is meant for MCP clients and LLM hosts.

Protocol version handling
-------------------------
Supported versions::

    ['2026-07-28', '2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05']

* ``initialize`` echoes ``params.protocolVersion`` when it is supported. For an
  absent or unsupported requested version we negotiate ``2025-11-25``, the
  newest legacy version in the supported list.
* A request is "modern" (2026-07-28) when the ``MCP-Protocol-Version`` header
  or ``_meta["io.modelcontextprotocol/protocolVersion"]`` selects 2026-07-28.
  Modern results for ``tools/list``, ``tools/call`` and ``server/discover``
  carry ``resultType: "complete"``; legacy results omit it.
* An unsupported version named in the header or ``_meta`` is rejected with
  JSON-RPC error ``-32022`` (HTTP 400) and ``data: {supported, requested}``.
  Legacy ``initialize`` negotiation remains lenient as described above.
"""

import json
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from api_access.authentication import ApiTokenChallengeAuthentication
from archive.models import Anime, Collection, CollectionImage, Episode, Image, Tag
from archive.serializers import (
    AnimeSerializer,
    CollectionSerializer,
    CollectionWriteSerializer,
    EpisodeSerializer,
    ImageSerializer,
)
from archive.views import (
    anime_queryset,
    collection_queryset,
    episode_queryset,
    image_queryset,
)

logger = logging.getLogger(__name__)

SUPPORTED_PROTOCOL_VERSIONS = [
    '2026-07-28',
    '2025-11-25',
    '2025-06-18',
    '2025-03-26',
    '2024-11-05',
]
MODERN_PROTOCOL_VERSION = '2026-07-28'
DEFAULT_NEGOTIATED_PROTOCOL_VERSION = '2025-11-25'
META_PROTOCOL_KEY = 'io.modelcontextprotocol/protocolVersion'

SERVER_INFO = {'name': 'AnimeArchive', 'version': '1.0.0'}
CAPABILITIES = {'tools': {'listChanged': False}}
INSTRUCTIONS = (
    'AnimeArchive stores anime screenshots ("cuts"), series, episodes, '
    'collections and tags. Use these tools to search and browse the archive, '
    'inspect cuts and collections, and organize collections, cut metadata and '
    'tags.'
)

_MISSING = object()


# ---------------------------------------------------------------------------
# Tool schemas
# ---------------------------------------------------------------------------


def _id_schema(description):
    return {
        'anyOf': [
            {'type': 'integer', 'minimum': 1},
            {'type': 'string', 'minLength': 1},
        ],
        'description': description,
    }


def _schema(properties, required=()):
    return {
        'type': 'object',
        'properties': properties,
        'required': list(required),
        'additionalProperties': False,
    }


TOOLS = [
    {
        'name': 'archive_overview',
        'title': 'Archive overview',
        'description': (
            'Get archive totals: cuts, series, episodes, collections, tags and '
            'favourite cuts.'
        ),
        'inputSchema': _schema({}),
    },
    {
        'name': 'search_archive',
        'title': 'Search archive',
        'description': (
            'Search cuts (title, scene, tags, characters), series (title, '
            'alternate title) and collections (name).'
        ),
        'inputSchema': _schema(
            {
                'query': {
                    'type': 'string',
                    'minLength': 1,
                    'maxLength': 200,
                    'description': 'Search text (trimmed, 1-200 characters).',
                },
                'limit': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 20,
                    'default': 10,
                    'description': 'Maximum results overall (1-20).',
                },
            },
            required=['query'],
        ),
    },
    {
        'name': 'list_anime',
        'title': 'List anime',
        'description': 'List series, optionally filtered by title or alternate title.',
        'inputSchema': _schema(
            {
                'query': {
                    'type': 'string',
                    'description': 'Optional substring to match title or alternate title.',
                },
                'limit': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 50,
                    'description': 'Maximum series to return (1-100).',
                },
            }
        ),
    },
    {
        'name': 'get_anime',
        'title': 'Get anime',
        'description': 'Get one series and its episodes.',
        'inputSchema': _schema(
            {'animeId': _id_schema('Series id.')},
            required=['animeId'],
        ),
    },
    {
        'name': 'list_collections',
        'title': 'List collections',
        'description': 'List collections with their cut ids.',
        'inputSchema': _schema(
            {
                'limit': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 50,
                    'description': 'Maximum collections to return (1-100).',
                },
            }
        ),
    },
    {
        'name': 'get_collection',
        'title': 'Get collection',
        'description': 'Get one collection and its cut ids.',
        'inputSchema': _schema(
            {'collectionId': _id_schema('Collection id.')},
            required=['collectionId'],
        ),
    },
    {
        'name': 'list_cuts',
        'title': 'List cuts',
        'description': (
            'List cuts with optional filters for series, episode, collection, '
            'favourite flag, tag and text query.'
        ),
        'inputSchema': _schema(
            {
                'animeId': _id_schema('Filter by series id.'),
                'episodeId': _id_schema('Filter by episode id.'),
                'collectionId': _id_schema('Filter by collection id.'),
                'favourite': {
                    'type': 'boolean',
                    'description': 'Filter by favourite flag.',
                },
                'tag': {
                    'type': 'string',
                    'description': 'Filter by exact tag name.',
                },
                'query': {
                    'type': 'string',
                    'description': 'Match title, scene title or tag name.',
                },
                'limit': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 50,
                    'description': 'Maximum cuts to return (1-100).',
                },
                'offset': {
                    'type': 'integer',
                    'minimum': 0,
                    'default': 0,
                    'description': 'Number of cuts to skip.',
                },
            }
        ),
    },
    {
        'name': 'get_cut',
        'title': 'Get cut',
        'description': 'Get one cut with its full metadata and URLs.',
        'inputSchema': _schema(
            {'cutId': _id_schema('Cut (screenshot) id.')},
            required=['cutId'],
        ),
    },
    {
        'name': 'create_collection',
        'title': 'Create collection',
        'description': 'Create a new collection owned by the authenticating user.',
        'inputSchema': _schema(
            {
                'name': {
                    'type': 'string',
                    'minLength': 1,
                    'maxLength': 255,
                    'description': 'Collection name.',
                },
                'description': {
                    'type': 'string',
                    'description': 'Optional collection description.',
                },
                'coverUrl': {
                    'type': 'string',
                    'description': 'Optional http/https cover image URL.',
                },
            },
            required=['name'],
        ),
    },
    {
        'name': 'add_cut_to_collection',
        'title': 'Add cut to collection',
        'description': 'Add a cut to a collection and return the updated collection.',
        'inputSchema': _schema(
            {
                'collectionId': _id_schema('Collection id.'),
                'cutId': _id_schema('Cut (screenshot) id.'),
            },
            required=['collectionId', 'cutId'],
        ),
    },
    {
        'name': 'remove_cut_from_collection',
        'title': 'Remove cut from collection',
        'description': (
            'Remove a cut from a collection and return the updated collection.'
        ),
        'inputSchema': _schema(
            {
                'collectionId': _id_schema('Collection id.'),
                'cutId': _id_schema('Cut (screenshot) id.'),
            },
            required=['collectionId', 'cutId'],
        ),
    },
    {
        'name': 'update_cut',
        'title': 'Update cut',
        'description': (
            'Update a cut\'s title, scene title, notes, timecode, tags, '
            'characters or favourite flag.'
        ),
        'inputSchema': _schema(
            {
                'cutId': _id_schema('Cut (screenshot) id.'),
                'title': {
                    'type': 'string',
                    'description': 'Title (truncated to 255 characters).',
                },
                'sceneTitle': {
                    'type': 'string',
                    'description': 'Scene title (truncated to 255 characters).',
                },
                'notes': {'type': 'string', 'description': 'Free-form notes.'},
                'timecode': {
                    'type': 'string',
                    'description': 'Playback position (truncated to 16 characters).',
                },
                'tags': {
                    'anyOf': [
                        {'type': 'array', 'items': {'type': 'string'}},
                        {'type': 'string'},
                    ],
                    'description': 'List of tag names or a comma-separated string.',
                },
                'characters': {
                    'anyOf': [
                        {'type': 'array', 'items': {'type': 'string'}},
                        {'type': 'string'},
                    ],
                    'description': 'List of character names or a comma-separated string.',
                },
                'favourite': {
                    'type': 'boolean',
                    'description': 'Favourite flag.',
                },
            },
            required=['cutId'],
        ),
    },
]

TOOL_ARGUMENT_NAMES = {
    tool['name']: set(tool['inputSchema']['properties']) for tool in TOOLS
}


# ---------------------------------------------------------------------------
# Tool argument validation / formatting helpers
# ---------------------------------------------------------------------------


class ToolError(Exception):
    """A user-facing tool failure reported as ``isError: true`` content."""


def _require_known_args(args, allowed):
    unknown = sorted(set(args) - set(allowed))
    if unknown:
        raise ToolError(f'Unknown argument(s): {", ".join(unknown)}.')


def _get_string(
    args,
    name,
    *,
    required=False,
    allow_blank=True,
    max_length=None,
    trim=False,
    default=None,
):
    if name not in args:
        if required:
            raise ToolError(f'"{name}" is required.')
        return default
    value = args[name]
    if not isinstance(value, str):
        raise ToolError(f'"{name}" must be a string.')
    if trim:
        value = value.strip()
    if not allow_blank and not value.strip():
        raise ToolError(f'"{name}" must not be blank.')
    if max_length is not None and len(value) > max_length:
        raise ToolError(f'"{name}" must be at most {max_length} characters.')
    return value


def _get_int(args, name, *, default=_MISSING, minimum=None, maximum=None):
    if name not in args:
        if default is _MISSING:
            raise ToolError(f'"{name}" is required.')
        return default
    value = args[name]
    # bool is a subclass of int in Python; refuse it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f'"{name}" must be an integer.')
    if minimum is not None and value < minimum:
        raise ToolError(f'"{name}" must be at least {minimum}.')
    if maximum is not None and value > maximum:
        raise ToolError(f'"{name}" must be at most {maximum}.')
    return value


def _get_bool(args, name, *, default=_MISSING):
    if name not in args:
        if default is _MISSING:
            raise ToolError(f'"{name}" is required.')
        return default
    value = args[name]
    if not isinstance(value, bool):
        raise ToolError(f'"{name}" must be a boolean.')
    return value


def _get_id(args, name, *, required=False):
    if name not in args:
        if required:
            raise ToolError(f'"{name}" is required.')
        return None
    value = args[name]
    if isinstance(value, bool):
        raise ToolError(f'"{name}" must be a positive integer id.')
    if isinstance(value, int):
        if value > 0:
            return value
        raise ToolError(f'"{name}" must be a positive integer id.')
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.isdigit() and int(cleaned) > 0:
            return int(cleaned)
    raise ToolError(f'"{name}" must be a positive integer id.')


def _get_name_list(args, name, *, truncate_item=None, dedupe=False):
    """Parse a ``list[str]`` or comma-separated string argument."""
    if name not in args:
        return _MISSING
    value = args[name]
    if isinstance(value, str):
        parts = value.split(',')
    elif isinstance(value, list):
        if any(not isinstance(item, str) for item in value):
            raise ToolError(
                f'"{name}" must be a list of strings or a comma-separated string.'
            )
        parts = value
    else:
        raise ToolError(
            f'"{name}" must be a list of strings or a comma-separated string.'
        )

    items = []
    for part in parts:
        item = part.strip()
        if not item:
            continue
        if truncate_item is not None:
            item = item[:truncate_item].strip()
            if not item:
                continue
        items.append(item)
    if dedupe:
        items = list(dict.fromkeys(items))
    return items


def _format_serializer_errors(errors):
    if isinstance(errors, dict):
        parts = []
        for field, value in errors.items():
            text = _format_serializer_errors(value)
            if field == 'non_field_errors':
                parts.append(text)
            else:
                parts.append(f'{field}: {text}')
        return '; '.join(parts)
    if isinstance(errors, (list, tuple)):
        return '; '.join(_format_serializer_errors(item) for item in errors)
    return str(errors)


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------


def _tool_archive_overview(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['archive_overview'])
    return {
        'cuts': Image.objects.count(),
        'series': Anime.objects.count(),
        'episodes': Episode.objects.count(),
        'collections': Collection.objects.count(),
        'tags': Tag.objects.count(),
        'favourites': Image.objects.filter(favourite=True).count(),
    }


def _tool_search_archive(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['search_archive'])
    term = _get_string(
        args, 'query', required=True, allow_blank=False, max_length=200, trim=True
    )
    limit = _get_int(args, 'limit', default=10, minimum=1, maximum=20)
    context = {'request': request}
    results = []

    images = (
        image_queryset()
        .filter(
            Q(title__icontains=term)
            | Q(scene_title__icontains=term)
            | Q(tags__name__icontains=term)
            | Q(characters__icontains=term)
        )
        .distinct()[:limit]
    )
    for image in images:
        results.append(
            {
                'type': 'screenshot',
                'id': str(image.pk),
                'title': image.title or 'Untitled',
                'subtitle': image.scene_title,
                'thumbUrl': ImageSerializer(image, context=context).data['thumbUrl'],
            }
        )

    if len(results) < limit:
        anime_qs = anime_queryset().filter(
            Q(title__icontains=term) | Q(alt_title__icontains=term)
        )[:limit]
        for anime in anime_qs:
            results.append(
                {
                    'type': 'anime',
                    'id': str(anime.pk),
                    'title': anime.title,
                    'subtitle': anime.alt_title,
                    'thumbUrl': anime.cover_url,
                }
            )
            if len(results) >= limit:
                break

    if len(results) < limit:
        collections = Collection.objects.filter(name__icontains=term)[:limit]
        for collection in collections:
            results.append(
                {
                    'type': 'collection',
                    'id': str(collection.pk),
                    'title': collection.name,
                    'subtitle': collection.description,
                }
            )
            if len(results) >= limit:
                break

    return {'query': term, 'results': results[:limit]}


def _tool_list_anime(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['list_anime'])
    query = _get_string(args, 'query', allow_blank=True, trim=True)
    limit = _get_int(args, 'limit', default=50, minimum=1, maximum=100)
    queryset = anime_queryset()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) | Q(alt_title__icontains=query)
        )
    return AnimeSerializer(
        queryset[:limit], many=True, context={'request': request}
    ).data


def _tool_get_anime(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['get_anime'])
    anime_id = _get_id(args, 'animeId', required=True)
    anime = anime_queryset().filter(pk=anime_id).first()
    if anime is None:
        raise ToolError('Anime not found.')
    context = {'request': request}
    episodes = episode_queryset().filter(anime=anime)
    return {
        'anime': AnimeSerializer(anime, context=context).data,
        'episodes': EpisodeSerializer(episodes, many=True, context=context).data,
    }


def _tool_list_collections(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['list_collections'])
    limit = _get_int(args, 'limit', default=50, minimum=1, maximum=100)
    return CollectionSerializer(
        collection_queryset()[:limit], many=True, context={'request': request}
    ).data


def _tool_get_collection(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['get_collection'])
    collection_id = _get_id(args, 'collectionId', required=True)
    collection = collection_queryset().filter(pk=collection_id).first()
    if collection is None:
        raise ToolError('Collection not found.')
    return CollectionSerializer(collection, context={'request': request}).data


def _tool_list_cuts(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['list_cuts'])
    anime_id = _get_id(args, 'animeId') if 'animeId' in args else None
    episode_id = _get_id(args, 'episodeId') if 'episodeId' in args else None
    collection_id = (
        _get_id(args, 'collectionId') if 'collectionId' in args else None
    )
    favourite = _get_bool(args, 'favourite', default=None)
    tag = _get_string(args, 'tag', allow_blank=True, trim=True)
    query = _get_string(args, 'query', allow_blank=True, trim=True)
    limit = _get_int(args, 'limit', default=50, minimum=1, maximum=100)
    offset = _get_int(args, 'offset', default=0, minimum=0)

    queryset = image_queryset()
    if anime_id is not None:
        queryset = queryset.filter(anime_id=anime_id)
    if episode_id is not None:
        queryset = queryset.filter(episode_id=episode_id)
    if collection_id is not None:
        queryset = queryset.filter(collection_entries__collection_id=collection_id)
    if favourite is not None:
        queryset = queryset.filter(favourite=favourite)
    if tag:
        queryset = queryset.filter(tags__name=tag)
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(scene_title__icontains=query)
            | Q(tags__name__icontains=query)
        )
    queryset = queryset.distinct()
    page = queryset[offset: offset + limit]
    return ImageSerializer(page, many=True, context={'request': request}).data


def _tool_get_cut(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['get_cut'])
    cut_id = _get_id(args, 'cutId', required=True)
    image = image_queryset().filter(pk=cut_id).first()
    if image is None:
        raise ToolError('Cut not found.')
    return ImageSerializer(image, context={'request': request}).data


def _tool_create_collection(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['create_collection'])
    if 'name' not in args:
        raise ToolError('"name" is required.')
    if not isinstance(args['name'], str):
        raise ToolError('"name" must be a string.')

    payload = {'name': args['name']}
    if 'description' in args:
        if not isinstance(args['description'], str):
            raise ToolError('"description" must be a string.')
        payload['description'] = args['description']
    if 'coverUrl' in args:
        if not isinstance(args['coverUrl'], str):
            raise ToolError('"coverUrl" must be a string.')
        cover_url = args['coverUrl'].strip()
        if cover_url:
            validator = URLValidator(schemes=['http', 'https'])
            try:
                validator(cover_url)
            except DjangoValidationError:
                raise ToolError('"coverUrl" must be a valid http or https URL.')
        payload['coverUrl'] = cover_url

    serializer = CollectionWriteSerializer(data=payload)
    if not serializer.is_valid():
        raise ToolError(_format_serializer_errors(serializer.errors))

    with transaction.atomic():
        collection = serializer.save(owner=request.user)

    fresh = collection_queryset().filter(pk=collection.pk).first() or collection
    return CollectionSerializer(fresh, context={'request': request}).data


def _tool_add_cut_to_collection(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['add_cut_to_collection'])
    collection_id = _get_id(args, 'collectionId', required=True)
    cut_id = _get_id(args, 'cutId', required=True)

    collection = Collection.objects.filter(pk=collection_id).first()
    if collection is None:
        raise ToolError('Collection not found.')
    image = Image.objects.filter(pk=cut_id).first()
    if image is None:
        raise ToolError('Cut not found.')

    with transaction.atomic():
        CollectionImage.objects.get_or_create(collection=collection, image=image)
        collection.save(update_fields=['updated_at'])

    fresh = collection_queryset().filter(pk=collection.pk).first() or collection
    return CollectionSerializer(fresh, context={'request': request}).data


def _tool_remove_cut_from_collection(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['remove_cut_from_collection'])
    collection_id = _get_id(args, 'collectionId', required=True)
    cut_id = _get_id(args, 'cutId', required=True)

    collection = Collection.objects.filter(pk=collection_id).first()
    if collection is None:
        raise ToolError('Collection not found.')
    image = Image.objects.filter(pk=cut_id).first()
    if image is None:
        raise ToolError('Cut not found.')

    with transaction.atomic():
        CollectionImage.objects.filter(collection=collection, image=image).delete()
        collection.save(update_fields=['updated_at'])

    fresh = collection_queryset().filter(pk=collection.pk).first() or collection
    return CollectionSerializer(fresh, context={'request': request}).data


def _tool_update_cut(args, request):
    _require_known_args(args, TOOL_ARGUMENT_NAMES['update_cut'])
    cut_id = _get_id(args, 'cutId', required=True)
    image = Image.objects.filter(pk=cut_id).first()
    if image is None:
        raise ToolError('Cut not found.')

    changes = {}
    for arg_name, field_name, limit in (
        ('title', 'title', 255),
        ('sceneTitle', 'scene_title', 255),
        ('notes', 'notes', None),
        ('timecode', 'timecode', 16),
    ):
        if arg_name in args:
            value = args[arg_name]
            if not isinstance(value, str):
                raise ToolError(f'"{arg_name}" must be a string.')
            changes[field_name] = value[:limit] if limit is not None else value

    tag_names = (
        _get_name_list(args, 'tags', truncate_item=100, dedupe=True)
        if 'tags' in args
        else _MISSING
    )
    characters = (
        _get_name_list(args, 'characters')
        if 'characters' in args
        else _MISSING
    )
    if 'favourite' in args:
        favourite = args['favourite']
        if not isinstance(favourite, bool):
            raise ToolError('"favourite" must be a boolean.')
        changes['favourite'] = favourite

    with transaction.atomic():
        if changes:
            for field_name, value in changes.items():
                setattr(image, field_name, value)
            image.save(update_fields=list(changes.keys()))
        if tag_names is not _MISSING:
            tags = [Tag.objects.get_or_create(name=name)[0] for name in tag_names]
            image.tags.set(tags)
        if characters is not _MISSING:
            image.characters = characters
            image.save(update_fields=['characters'])

    fresh = image_queryset().filter(pk=image.pk).first() or image
    return ImageSerializer(fresh, context={'request': request}).data


TOOL_HANDLERS = {
    'archive_overview': _tool_archive_overview,
    'search_archive': _tool_search_archive,
    'list_anime': _tool_list_anime,
    'get_anime': _tool_get_anime,
    'list_collections': _tool_list_collections,
    'get_collection': _tool_get_collection,
    'list_cuts': _tool_list_cuts,
    'get_cut': _tool_get_cut,
    'create_collection': _tool_create_collection,
    'add_cut_to_collection': _tool_add_cut_to_collection,
    'remove_cut_from_collection': _tool_remove_cut_from_collection,
    'update_cut': _tool_update_cut,
}


# ---------------------------------------------------------------------------
# JSON-RPC plumbing
# ---------------------------------------------------------------------------


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(message)


def _jsonrpc_result(message_id, result):
    return {'jsonrpc': '2.0', 'id': message_id, 'result': result}


def _jsonrpc_error(message_id, code, message, data=None):
    error = {'code': code, 'message': message}
    if data is not None:
        error['data'] = data
    return {'jsonrpc': '2.0', 'id': message_id, 'error': error}


def _valid_id(value):
    return (
        value is None
        or isinstance(value, str)
        or (isinstance(value, int) and not isinstance(value, bool))
    )


def _tool_result(data, *, modern):
    result = {
        'content': [
            {
                'type': 'text',
                'text': json.dumps(data, ensure_ascii=False, indent=2, default=str),
            }
        ],
        'isError': False,
    }
    if modern:
        result['resultType'] = 'complete'
    return result


def _tool_error(message, *, modern):
    result = {
        'content': [{'type': 'text', 'text': message}],
        'isError': True,
    }
    if modern:
        result['resultType'] = 'complete'
    return result


def _meta_protocol_version(message, params):
    meta = None
    if isinstance(params, dict) and isinstance(params.get('_meta'), dict):
        meta = params['_meta']
    elif isinstance(message.get('_meta'), dict):
        meta = message['_meta']
    if not isinstance(meta, dict) or META_PROTOCOL_KEY not in meta:
        return None
    value = meta.get(META_PROTOCOL_KEY)
    if value is None:
        return None
    return value


def _call_tool(params, request, *, modern):
    name = params.get('name')
    if not isinstance(name, str) or not name:
        raise RpcError(-32602, 'Invalid params')

    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        raise RpcError(-32602, 'Unknown tool')

    arguments = params.get('arguments', {})
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return _tool_error('Tool arguments must be a JSON object.', modern=modern)

    try:
        unknown = sorted(set(arguments) - TOOL_ARGUMENT_NAMES[name])
        if unknown:
            raise ToolError(f'Unknown argument(s): {", ".join(unknown)}.')
        data = handler(arguments, request)
        return _tool_result(data, modern=modern)
    except ToolError as exc:
        return _tool_error(str(exc), modern=modern)
    except Exception:
        logger.exception('MCP tool %s failed', name)
        return _tool_error('The tool failed unexpectedly.', modern=modern)


def _process_message(message, request, header_version):
    """Handle one JSON-RPC message.

    Returns ``(response_dict_or_None, http_status_override)``. ``None`` means
    the message was a notification and needs no JSON-RPC response.
    """
    if not isinstance(message, dict):
        return _jsonrpc_error(None, -32600, 'Invalid Request'), None

    message_id = message.get('id')
    id_present = 'id' in message
    if id_present and not _valid_id(message_id):
        return _jsonrpc_error(None, -32600, 'Invalid Request'), None

    method = message.get('method')
    if message.get('jsonrpc') != '2.0' or not isinstance(method, str) or not method:
        return _jsonrpc_error(message_id if id_present else None, -32600, 'Invalid Request'), None

    params = message.get('params')
    if params is None:
        params = {}

    meta_version = _meta_protocol_version(message, params)
    if meta_version is not None and meta_version not in SUPPORTED_PROTOCOL_VERSIONS:
        return (
            _jsonrpc_error(
                message_id if id_present else None,
                -32022,
                'Unsupported protocol version',
                {'supported': list(SUPPORTED_PROTOCOL_VERSIONS), 'requested': meta_version},
            ),
            400,
        )
    if header_version is not None and header_version not in SUPPORTED_PROTOCOL_VERSIONS:
        return (
            _jsonrpc_error(
                message_id if id_present else None,
                -32022,
                'Unsupported protocol version',
                {'supported': list(SUPPORTED_PROTOCOL_VERSIONS), 'requested': header_version},
            ),
            400,
        )

    effective_version = meta_version if meta_version is not None else header_version
    modern = effective_version == MODERN_PROTOCOL_VERSION

    # Notifications never receive a JSON-RPC response.
    if not id_present or method.startswith('notifications/'):
        return None, None

    if not isinstance(params, dict):
        return _jsonrpc_error(message_id, -32602, 'Invalid params'), None

    if method == 'initialize':
        requested = params.get('protocolVersion')
        if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
            negotiated = requested
        else:
            negotiated = DEFAULT_NEGOTIATED_PROTOCOL_VERSION
        return (
            _jsonrpc_result(
                message_id,
                {
                    'protocolVersion': negotiated,
                    'capabilities': {'tools': {'listChanged': False}},
                    'serverInfo': dict(SERVER_INFO),
                    'instructions': INSTRUCTIONS,
                },
            ),
            None,
        )

    if method == 'ping':
        return _jsonrpc_result(message_id, {}), None

    if method == 'server/discover':
        result = {
            'supportedVersions': list(SUPPORTED_PROTOCOL_VERSIONS),
            'capabilities': {'tools': {'listChanged': False}},
            'instructions': INSTRUCTIONS,
            'resultType': 'complete',
        }
        if modern:
            result['_meta'] = {'serverInfo': dict(SERVER_INFO)}
        return _jsonrpc_result(message_id, result), None

    if method == 'tools/list':
        result = {'tools': TOOLS}
        if modern:
            result['resultType'] = 'complete'
        return _jsonrpc_result(message_id, result), None

    if method == 'tools/call':
        try:
            result = _call_tool(params, request, modern=modern)
        except RpcError as exc:
            return _jsonrpc_error(message_id, exc.code, exc.message, exc.data), None
        return _jsonrpc_result(message_id, result), None

    return _jsonrpc_error(message_id, -32601, 'Method not found'), None


class McpView(APIView):
    """Stateless Streamable HTTP MCP endpoint (JSON-RPC 2.0 over POST)."""

    authentication_classes = [ApiTokenChallengeAuthentication]
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]

    def post(self, request):
        try:
            raw_body = request.body
        except Exception:
            raw_body = b''

        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return Response(
                _jsonrpc_error(None, -32700, 'Parse error'),
                status=400,
            )

        header_version = (request.META.get('HTTP_MCP_PROTOCOL_VERSION') or '').strip() or None

        if isinstance(payload, list):
            if not payload:
                return Response(
                    _jsonrpc_error(None, -32600, 'Invalid Request'),
                    status=200,
                )
            responses = []
            any_version_error = False
            for item in payload:
                try:
                    response, status_override = _process_message(
                        item, request, header_version
                    )
                except Exception:
                    logger.exception('MCP batch item failed')
                    item_id = None
                    if isinstance(item, dict) and _valid_id(item.get('id')):
                        item_id = item.get('id')
                    response, status_override = (
                        _jsonrpc_error(item_id, -32603, 'Internal error'),
                        None,
                    )
                if response is not None:
                    responses.append(response)
                if status_override == 400:
                    any_version_error = True
            if not responses:
                return HttpResponse(status=202, content_type='application/json')
            return Response(responses, status=400 if any_version_error else 200)

        try:
            response, status_override = _process_message(
                payload, request, header_version
            )
        except Exception:
            logger.exception('MCP request failed')
            message_id = None
            if isinstance(payload, dict) and _valid_id(payload.get('id')):
                message_id = payload.get('id')
            response, status_override = (
                _jsonrpc_error(message_id, -32603, 'Internal error'),
                None,
            )

        if response is None:
            return HttpResponse(status=202, content_type='application/json')
        return Response(response, status=status_override or 200)
