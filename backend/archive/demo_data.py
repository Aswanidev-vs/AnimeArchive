"""Seed content that mirrors the front end's former mock data.

Kept data-only so the management command stays readable and the same fixture can
back tests later.
"""

def img(seed: str, width: int = 900, height: int = 1200) -> str:
    """No image for seed rows.

    Demo frames carry no artwork at all — no CDN stand-ins, no generated
    placeholders. Real screenshots arrive through the upload flow (local
    storage today, Google Drive via the gdrive app), and the UI renders an
    empty frame until then.
    """
    return ''


# key, title, alt title, description, cover seed, episode count, favourite, created, updated
ANIME = [
    ('a1', 'Shadows of Edo', 'Edo no Kage',
     'A quiet journey through rain-soaked streets and forgotten shrines.',
     'edo-cover', 4, True, '2025-08-01', '2025-10-12'),
    ('a2', 'Neon Kowloon', 'Kowloon no Yoru',
     'Cyberpunk cityscapes bathed in amber and cyan.',
     'kowloon-cover', 3, True, '2025-08-15', '2025-10-20'),
    ('a3', 'The Last Garden', 'Saigo no Niwa',
     'Soft light, overgrown temples, and whispered farewells.',
     'garden-cover', 2, False, '2025-09-01', '2025-09-30'),
    ('a4', 'Glass Sky', 'Garasu no Sora',
     'Minimalist compositions and vast horizons.',
     'glass-cover', 2, False, '2025-09-10', '2025-10-05'),
    ('a5', 'Iron Season', 'Tetsu no Kisetsu',
     'Heavy industrial textures and kinetic action.',
     'iron-cover', 3, False, '2025-09-20', '2025-10-18'),
    ('a6', 'Paper Moon', 'Kami no Tsuki',
     'Delicate, hand-drawn warmth and quiet nights.',
     'paper-cover', 2, True, '2025-10-01', '2025-10-22'),
]

# number, anime key, image seed, title, scene title, characters, tags, notes, favourite
SCREENSHOTS = [
    (1, 'a1', 'edo-1', 'Rain on Stone', 'Opening', ['Ren'], ['rain', 'night'],
     'The first frame that made me start this archive.', True),
    (2, 'a1', 'edo-2', 'Shrine Lantern', '', ['Ren', 'Yuki'], ['shrine', 'warm light'], '', False),
    (3, 'a1', 'edo-3', 'Empty Alley', '', [], ['alley', 'minimal'], '', True),
    (4, 'a1', 'edo-4', 'Bridge at Dusk', '', ['Yuki'], ['bridge', 'dusk'], '', False),
    (5, 'a2', 'kow-1', 'Neon Alley', 'Chase', ['Kai'], ['neon', 'cyberpunk'], '', True),
    (6, 'a2', 'kow-2', 'Rooftop Signal', '', ['Kai', 'Mira'], ['rooftop', 'night'], '', False),
    (7, 'a2', 'kow-3', 'Market Crowd', '', [], ['market', 'crowd'], '', False),
    (8, 'a2', 'kow-4', 'Subway Glow', '', [], ['subway', 'glow'], '', True),
    (9, 'a3', 'gar-1', 'Overgrown Gate', '', ['Hana'], ['garden', 'nature'], '', True),
    (10, 'a3', 'gar-2', 'Tea Room', '', ['Hana', 'Sensei'], ['interior', 'warm'], '', False),
    (11, 'a3', 'gar-3', 'Petal Fall', '', [], ['petals', 'soft'], '', False),
    (12, 'a4', 'gla-1', 'Horizon Line', '', [], ['sky', 'minimal'], '', True),
    (13, 'a4', 'gla-2', 'Glass Facade', '', [], ['architecture'], '', False),
    (14, 'a5', 'iro-1', 'Forge Heat', '', ['Tetsu'], ['action', 'fire'], '', True),
    (15, 'a5', 'iro-2', 'Steel Corridor', '', [], ['industrial'], '', False),
    (16, 'a6', 'pap-1', 'Paper Lantern', '', ['Sora'], ['night', 'lantern'], '', True),
    (17, 'a6', 'pap-2', 'Quiet Window', '', [], ['window', 'soft'], '', False),
]

# name, description, cover seed, member shot numbers
COLLECTIONS = [
    ('Favourite Cinematic Cuts', 'The frames we keep coming back to.', 'col-1',
     [1, 5, 9, 12, 16]),
    ('Beautiful Background Art', 'Environments that breathe.', 'col-2', [3, 7, 11, 13]),
    ('Emotional Moments', 'Quiet, heavy, human.', 'col-3', [2, 10, 17]),
    ('Best Fight Scenes', 'Motion frozen in a single frame.', 'col-4', [14, 15]),
]

USERS = [
    ('u1', 'Haruki', 'haruki', 'Haruki', 'owner'),
    ('u2', 'Miyu', 'miyu', 'Miyu', 'collaborator'),
]
