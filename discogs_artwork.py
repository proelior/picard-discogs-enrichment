"""Artwork in folders beside your files, and the front cover inside them.

For every album this saves what the Cover Art Archive and Discogs have, next to the audio files:

    <album folder>/Artwork/CAA/<artist> - <year> - <album> - front.jpg
    <album folder>/Artwork/CAA/<artist> - <year> - <album> - back.jpg ...
    <album folder>/Artwork/Discogs/<artist> - <year> - <album> - cover.jpg
    <album folder>/Artwork/Discogs/<artist> - <year> - <album> - image 001.jpg ...
    <album folder>/cover.jpg

and embeds one front cover in every saved file: the Cover Art Archive's front image, else
Discogs' primary image, else the first Cover Art Archive image.

How it runs. Images are downloaded in the background when the album loads (the Cover Art Archive)
and when its Discogs release is known, into a cache folder named after the MusicBrainz release.
Nothing touches your album folder until Picard has SAVED a file: the post-save step then names the
staged images from the file's own, final tags, embeds the cover and copies them beside the file.
So the names always agree with what was written, however the tags changed on the way.

Pure Python (no Qt, no Picard): the caller hands in the token, the logger and, in tests, the HTTP.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CAA_URL = 'https://coverartarchive.org'
MAX_RETRIES = 3
BACKOFF = 2.0

CAA_DIR = 'CAA'
DISCOGS_DIR = 'Discogs'
# staging helpers in the cache folder, never copied to the album folder
COVER_CAA = 'cover_caa.jpg'               # the Cover Art Archive image typed "front"
COVER_CAA_FIRST = 'cover_caa_first.jpg'   # the first Cover Art Archive image, whatever its type
COVER_DISCOGS = 'cover_discogs.jpg'       # Discogs' primary image
STAGING_COVER_FILES = (COVER_CAA, COVER_CAA_FIRST, COVER_DISCOGS)
MARKER = '.release'                       # which Discogs release the staged Discogs images are of

_DISC_DIR = re.compile(r'^(disc|cd|disk)\s*\d+', re.IGNORECASE)

_JOBS: dict = {}
_COPIED: set = set()
_LOCK = threading.Lock()


def _say(logger, message):
    if logger:
        try:
            logger(message)
        except Exception:
            pass


# ---------------------------------------------------------------- names
def sanitize_filename(name):
    if not name:
        return 'Unknown'
    return re.sub(r'[\\/*?:"<>|]', '', str(name)).strip() or 'Unknown'


def album_prefix(artists, album, dates) -> str:
    """'AFC Botswana - 1995 - The Cynical E.P.': album artist, year, album.

    `artists` is the album artist value(s) (a collaboration may be several names), `dates` the
    candidates for the year in order of preference (original date, original year, date)."""
    if isinstance(artists, (list, tuple)):
        artists = ' & '.join(str(a) for a in artists if str(a).strip())
    artist = sanitize_filename(artists or 'Unknown Artist')
    title = sanitize_filename(album or 'Unknown Album')
    year = '0000'
    for d in dates or ():
        d = str(d or '').strip()
        if len(d) >= 4 and d[:4].isdigit():
            year = d[:4]
            break
    return f'{artist} - {year} - {title}'


def caa_label(image: dict) -> str:
    """'front', 'back', 'front (comment)', 'booklet, back' ... the Cover Art Archive's types and comment."""
    types = [str(t).lower() for t in (image.get('types') or [])]
    comment = str(image.get('comment') or '').strip()
    base = ', '.join(types) if types else 'image'
    return sanitize_filename(f'{base} ({comment})' if comment else base)


def album_folder_of(path: str) -> str:
    """The album's folder: the file's own, or its parent when the file sits in 'Disc 1' / 'CD 2'."""
    folder = os.path.dirname(path)
    while folder and _DISC_DIR.match(os.path.basename(folder)):
        folder = os.path.dirname(folder)
    return folder


def cache_root(base: str, mb_release_id) -> str:
    key = re.sub(r'[^0-9A-Za-z_-]', '_', str(mb_release_id or 'unknown'))
    return os.path.join(base, key)


# ---------------------------------------------------------------- http
def http_get(url, headers=None, timeout=15):
    """(status, bytes), retrying on 429/5xx. A 404 is (404, b'') and not an error."""
    for attempt in range(MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b''
            if e.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                time.sleep(BACKOFF ** attempt)
                continue
            return e.code, b''
        except Exception:
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF ** attempt)
                continue
            return 0, b''
    return 0, b''


def _track(root, thread):
    with _LOCK:
        _JOBS.setdefault(root, []).append(thread)
    thread.start()


def wait_for_downloads(root, timeout=30):
    with _LOCK:
        threads = list(_JOBS.get(root, []))
    deadline = time.time() + timeout
    for th in threads:
        th.join(max(0.0, deadline - time.time()))


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------- Cover Art Archive
def stage_caa(root, mb_release_id, user_agent, get=http_get, logger=None) -> int:
    """Download every Cover Art Archive image of the release into <root>/CAA/<label>.jpg.
    Returns how many files are staged. Does nothing if they already are."""
    if not mb_release_id:
        return 0
    folder = os.path.join(root, CAA_DIR)
    if os.path.isdir(folder) and any(not n.startswith('.') for n in os.listdir(folder)):
        return 0
    headers = {'User-Agent': user_agent}
    status, body = get(f'{CAA_URL}/release/{mb_release_id}', headers, 15)
    if status != 200 or not body:
        _say(logger, f'Artwork: no Cover Art Archive entry for {mb_release_id} (HTTP {status})')
        return 0
    try:
        images = json.loads(body.decode('utf-8')).get('images') or []
    except (ValueError, AttributeError):
        return 0

    used, seen_urls, saved = set(), set(), {}

    def one(index, image):
        url = image.get('image')
        if not url or url in seen_urls:
            return
        seen_urls.add(url)
        label = caa_label(image)
        with _LOCK:
            name, n = f'{label}.jpg', 1
            while name in used:
                name = f'{label} ({n}).jpg'
                n += 1
            used.add(name)
        code, data = get(url, headers, 20)
        if code == 200 and data:
            path = os.path.join(folder, name)
            _write(path, data)
            saved[index] = (path, 'front' in [str(t).lower() for t in (image.get('types') or [])])
        else:
            _say(logger, f'Artwork: Cover Art Archive image failed ({code}): {url}')

    with ThreadPoolExecutor(max_workers=8) as pool:
        for i, image in enumerate(images):
            pool.submit(one, i, image)
    # chosen by position in the Cover Art Archive's list, never by which download finished first
    ordered = [saved[i] for i in sorted(saved)]
    front = next((p for p, is_front in ordered if is_front), None)
    for staged, source in ((COVER_CAA, front), (COVER_CAA_FIRST, ordered[0][0] if ordered else None)):
        if source:
            shutil.copy2(source, os.path.join(root, staged))
    _say(logger, f'Artwork: staged {len(ordered)} Cover Art Archive image(s) for {mb_release_id}')
    return len(ordered)


def _run_safely(job, logger, label):
    try:
        job()
    except Exception as e:                       # a background download must never raise
        _say(logger, f'Artwork: {label} failed: {e}')


def start_caa(root, mb_release_id, user_agent, get=http_get, logger=None):
    job = lambda: stage_caa(root, mb_release_id, user_agent, get, logger)      # noqa: E731
    _track(root, threading.Thread(target=_run_safely, args=(job, logger, 'Cover Art Archive download'), daemon=True))


# ---------------------------------------------------------------- Discogs
def stage_discogs(root, discogs_release_id, uris, token, user_agent, max_images=50, get=http_get, logger=None) -> int:
    """Stage Discogs' images: the first is the primary one (<root>/Discogs/cover.jpg, and the Discogs
    fallback cover), the others <root>/Discogs/image 001.jpg ... Images of another Discogs release
    than the staged one are cleared first. Returns how many files are staged."""
    uris = [u for u in (uris or []) if u]
    if not uris:
        return 0
    folder = os.path.join(root, DISCOGS_DIR)
    marker = os.path.join(folder, MARKER)
    try:
        with open(marker, encoding='utf-8') as fh:
            staged_for = fh.read().strip()
    except OSError:
        staged_for = ''
    if staged_for and staged_for != str(discogs_release_id):
        shutil.rmtree(folder, ignore_errors=True)
        try:
            os.remove(os.path.join(root, COVER_DISCOGS))
        except OSError:
            pass
    headers = {'User-Agent': user_agent}
    if token:
        headers['Authorization'] = f'Discogs token={token}'

    def one(index, url):
        name = 'cover.jpg' if index == 0 else f'image {index:03d}.jpg'
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return 1
        code, data = get(url, headers, 20)
        if code == 200 and data:
            _write(path, data)
            if index == 0:
                shutil.copy2(path, os.path.join(root, COVER_DISCOGS))
            return 1
        _say(logger, f'Artwork: Discogs image {index} failed ({code})')
        return 0

    count = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for n in pool.map(lambda iu: one(*iu), list(enumerate(uris))[:max(1, int(max_images))]):
            count += n
    os.makedirs(folder, exist_ok=True)
    with open(marker, 'w', encoding='utf-8') as fh:
        fh.write(str(discogs_release_id))
    _say(logger, f'Artwork: staged {count} Discogs image(s) of release {discogs_release_id}')
    return count


def start_discogs(root, discogs_release_id, uris, token, user_agent, max_images=50, get=http_get, logger=None):
    job = lambda: stage_discogs(root, discogs_release_id, uris, token, user_agent, max_images, get, logger)   # noqa: E731
    _track(root, threading.Thread(target=_run_safely, args=(job, logger, 'Discogs image download'), daemon=True))


# ---------------------------------------------------------------- the cover, embedding, copying
def finalize_cover(root, discogs_fallback=True):
    """<root>/cover.jpg once everything is downloaded: Cover Art Archive front, then Discogs' primary
    image (if allowed), then the first Cover Art Archive image. An existing cover.jpg stays."""
    cover = os.path.join(root, 'cover.jpg')
    if os.path.exists(cover):
        return cover
    order = [COVER_CAA] + ([COVER_DISCOGS] if discogs_fallback else []) + [COVER_CAA_FIRST]
    for name in order:
        source = os.path.join(root, name)
        if os.path.exists(source):
            tmp = cover + '.tmp'
            shutil.copy2(source, tmp)
            os.replace(tmp, cover)
            return cover
    return None


def embed_front(path, image_data, logger=None):
    """Embed image_data as the front cover of one audio file (FLAC, MP3, MP4/M4A, WAV)."""
    if not image_data or not path or not os.path.exists(path):
        return False
    ext = os.path.splitext(path)[1].lower()
    try:
        from mutagen.flac import FLAC, Picture
        from mutagen.id3 import APIC, ID3
        from mutagen.mp3 import MP3
        from mutagen.mp4 import MP4, MP4Cover
        if ext == '.flac':
            audio = FLAC(path)
            picture = Picture()
            picture.data, picture.type, picture.mime, picture.desc = image_data, 3, 'image/jpeg', 'Cover'
            audio.clear_pictures()
            audio.add_picture(picture)
            audio.save()
        elif ext == '.mp3':
            try:
                audio = MP3(path, ID3=ID3)
            except Exception:
                audio = MP3(path)
            try:
                audio.add_tags()
            except Exception:
                pass
            if audio.tags is None:          # (an ID3 tag with no frames yet is falsy, but it is a tag)
                return False
            audio.tags.delall('APIC')
            audio.tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=image_data))
            audio.save()
        elif ext in ('.mp4', '.m4a'):
            audio = MP4(path)
            audio['covr'] = [MP4Cover(image_data, imageformat=MP4Cover.FORMAT_JPEG)]
            audio.save()
        elif ext == '.wav':
            try:
                tags = ID3(path)
            except Exception:
                tags = ID3()
            tags.delall('APIC')
            tags.add(APIC(encoding=3, mime='image/jpeg', type=3, desc='Cover', data=image_data))
            tags.save(path)
        else:
            return False
        return True
    except Exception as e:
        _say(logger, f'Artwork: could not embed the cover in {path}: {e}')
        return False


def copy_after_save(root, saved_file, prefix, embed=True, discogs_fallback=True, logger=None, wait=30) -> int:
    """After Picard saved `saved_file`: embed the album's cover in it (if `embed`) and copy the staged
    images beside it, named with `prefix`. Returns how many files were copied (0 on repeats)."""
    wait_for_downloads(root, wait)
    if not os.path.isdir(root):
        return 0
    os.utime(root, None)
    with _LOCK:
        cover = finalize_cover(root, discogs_fallback)
    if embed and cover:
        with open(cover, 'rb') as fh:
            if embed_front(saved_file, fh.read(), logger):
                _say(logger, f'Artwork: embedded the front cover in {saved_file}')

    album_dir = album_folder_of(saved_file)
    marker = (root, album_dir)
    with _LOCK:
        if marker in _COPIED:
            return 0
    copied = 0
    for sub in (CAA_DIR, DISCOGS_DIR):
        source_dir = os.path.join(root, sub)
        if not os.path.isdir(source_dir):
            continue
        for name in sorted(os.listdir(source_dir)):
            if name.startswith('.') or name.endswith('.tmp'):
                continue
            dst = os.path.join(album_dir, 'Artwork', sub, f'{prefix} - {name}')
            if os.path.exists(dst):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(source_dir, name), dst)
            copied += 1
    if cover:
        dst = os.path.join(album_dir, 'cover.jpg')
        if not os.path.exists(dst):
            shutil.copy2(cover, dst)
            copied += 1
    with _LOCK:
        _COPIED.add(marker)
    _say(logger, f'Artwork: copied {copied} file(s) into {album_dir}')
    return copied


def prune_cache(base, days=7, logger=None) -> int:
    """Delete staged folders not used for `days` days."""
    removed = 0
    try:
        cutoff = time.time() - days * 86400
        for name in os.listdir(base):
            path = os.path.join(base, name)
            if os.path.isdir(path) and os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
    except OSError:
        pass
    if removed:
        _say(logger, f'Artwork: removed {removed} staged folder(s) older than {days} days')
    return removed
