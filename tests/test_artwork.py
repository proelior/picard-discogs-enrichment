"""discogs_artwork: the Artwork/CAA and Artwork/Discogs folders, the cover embedded in the files.

Run: python3 tests/test_artwork.py"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import discogs_artwork as art  # noqa: E402

CAA_FRONT, CAA_BACK, CAA_BOOK, DG_PRIMARY, DG_2, DG_3 = (b'FRONT-jpg', b'BACK-jpg', b'BOOKLET-jpg',
                                                         b'DISCOGS-PRIMARY', b'DISCOGS-2', b'DISCOGS-3')
CAA_JSON = {'images': [
    {'image': 'https://x/back.jpg', 'types': ['Back'], 'comment': ''},
    {'image': 'https://x/front.jpg', 'types': ['Front'], 'comment': ''},
    {'image': 'https://x/book.jpg', 'types': ['Booklet'], 'comment': 'page 1'},
    {'image': 'https://x/front2.jpg', 'types': ['Front'], 'comment': ''},
]}
BODIES = {'https://x/front.jpg': CAA_FRONT, 'https://x/back.jpg': CAA_BACK, 'https://x/book.jpg': CAA_BOOK,
          'https://x/front2.jpg': b'FRONT-2-jpg',
          'https://d/1.jpg': DG_PRIMARY, 'https://d/2.jpg': DG_2, 'https://d/3.jpg': DG_3}
MP3_FRAME = bytes([0xFF, 0xFB, 0x90, 0x04]) + b'\x00' * 413


def make_get(caa=True, calls=None):
    def get(url, headers=None, timeout=15):
        if calls is not None:
            calls.append((url, dict(headers or {})))
        if url.startswith(art.CAA_URL):
            return (200, json.dumps(CAA_JSON).encode()) if caa else (404, b'')
        return (200, BODIES[url]) if url in BODIES else (404, b'')
    return get


def mp3(path):
    from mutagen.id3 import ID3
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(MP3_FRAME * 8)
    ID3().save(path)


class Names(unittest.TestCase):
    def test_prefix(self):
        self.assertEqual(art.album_prefix('AFC Botswana', 'The Cynical E.P.', ['1995-03-01']),
                         'AFC Botswana - 1995 - The Cynical E.P.')

    def test_prefix_year_preference_and_gaps(self):
        self.assertEqual(art.album_prefix('A', 'B', ['', '1999', '2005-01-01']), 'A - 1999 - B')
        self.assertEqual(art.album_prefix('A', 'B', []), 'A - 0000 - B')
        self.assertEqual(art.album_prefix(None, None, None), 'Unknown Artist - 0000 - Unknown Album')

    def test_prefix_strips_characters_a_file_name_cannot_have(self):
        self.assertEqual(art.album_prefix('AC/DC', 'Back: In Black?', ['1980']), 'ACDC - 1980 - Back In Black')

    def test_collaboration_names_are_joined(self):
        self.assertEqual(art.album_prefix(['Max Corbacho', 'Bruno Sanfilippo'], 'X', ['2020']),
                         'Max Corbacho & Bruno Sanfilippo - 2020 - X')

    def test_caa_labels(self):
        self.assertEqual(art.caa_label({'types': ['Front']}), 'front')
        self.assertEqual(art.caa_label({'types': ['Booklet', 'Back'], 'comment': 'page 1'}), 'booklet, back (page 1)')
        self.assertEqual(art.caa_label({'types': []}), 'image')

    def test_album_folder_skips_disc_folders(self):
        self.assertEqual(art.album_folder_of('/m/A/Album/CD 2/01.flac'), '/m/A/Album')
        self.assertEqual(art.album_folder_of('/m/A/Album/Disc1/01.flac'), '/m/A/Album')
        self.assertEqual(art.album_folder_of('/m/A/Album/01.flac'), '/m/A/Album')


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, 'cache', art.cache_root('', 'mbid-1').strip(os.sep))
        self.album = os.path.join(self.tmp.name, 'music', 'AFC Botswana', 'The Cynical E.P.')
        self.song = os.path.join(self.album, '01 Song.mp3')
        mp3(self.song)
        art._COPIED.clear()
        art._JOBS.clear()
        self.prefix = 'AFC Botswana - 1995 - The Cynical E.P.'

    def stage(self, caa=True):
        art.stage_caa(self.root, 'mbid-1', 'UA', make_get(caa))
        art.stage_discogs(self.root, 15362398, ['https://d/1.jpg', 'https://d/2.jpg', 'https://d/3.jpg'],
                          'TOKEN', 'UA', 50, make_get(caa))

    def test_the_exact_file_names(self):
        self.stage()
        copied = art.copy_after_save(self.root, self.song, self.prefix)
        names = lambda d: sorted(os.listdir(os.path.join(self.album, 'Artwork', d)))   # noqa: E731
        self.assertEqual(names('CAA'), sorted([
            f'{self.prefix} - booklet (page 1).jpg', f'{self.prefix} - back.jpg',
            f'{self.prefix} - front (1).jpg', f'{self.prefix} - front.jpg']))
        self.assertEqual(names('Discogs'), sorted([
            f'{self.prefix} - cover.jpg', f'{self.prefix} - image 001.jpg', f'{self.prefix} - image 002.jpg']))
        self.assertTrue(os.path.exists(os.path.join(
            self.album, 'Artwork', 'CAA', 'AFC Botswana - 1995 - The Cynical E.P. - front.jpg')))
        self.assertTrue(os.path.exists(os.path.join(
            self.album, 'Artwork', 'Discogs', 'AFC Botswana - 1995 - The Cynical E.P. - image 001.jpg')))
        self.assertEqual(copied, 4 + 3 + 1)                       # + cover.jpg

    def test_contents_are_the_right_images(self):
        self.stage()
        art.copy_after_save(self.root, self.song, self.prefix)
        read = lambda *p: Path(self.album, *p).read_bytes()        # noqa: E731
        self.assertEqual(read('Artwork', 'CAA', f'{self.prefix} - front.jpg'), CAA_FRONT)
        self.assertEqual(read('Artwork', 'CAA', f'{self.prefix} - back.jpg'), CAA_BACK)
        self.assertEqual(read('Artwork', 'Discogs', f'{self.prefix} - cover.jpg'), DG_PRIMARY)
        self.assertEqual(read('Artwork', 'Discogs', f'{self.prefix} - image 001.jpg'), DG_2)
        self.assertEqual(read('Artwork', 'Discogs', f'{self.prefix} - image 002.jpg'), DG_3)

    def test_cover_is_the_caa_front_and_is_embedded(self):
        from mutagen.id3 import ID3
        self.stage()
        art.copy_after_save(self.root, self.song, self.prefix)
        self.assertEqual(Path(self.album, 'cover.jpg').read_bytes(), CAA_FRONT)
        apic = ID3(self.song).getall('APIC')
        self.assertEqual(len(apic), 1)
        self.assertEqual((apic[0].data, apic[0].type), (CAA_FRONT, 3))

    def test_discogs_primary_is_the_cover_when_caa_has_nothing(self):
        self.stage(caa=False)
        art.copy_after_save(self.root, self.song, self.prefix)
        self.assertEqual(Path(self.album, 'cover.jpg').read_bytes(), DG_PRIMARY)
        self.assertFalse(os.path.exists(os.path.join(self.album, 'Artwork', 'CAA')))

    def test_no_discogs_fallback_means_no_cover(self):
        self.stage(caa=False)
        art.copy_after_save(self.root, self.song, self.prefix, discogs_fallback=False)
        self.assertFalse(os.path.exists(os.path.join(self.album, 'cover.jpg')))

    def test_embedding_can_be_switched_off(self):
        from mutagen.id3 import ID3
        self.stage()
        art.copy_after_save(self.root, self.song, self.prefix, embed=False)
        self.assertEqual(ID3(self.song).getall('APIC'), [])
        self.assertTrue(os.path.exists(os.path.join(self.album, 'cover.jpg')))

    def test_every_saved_file_gets_the_cover_but_the_copy_happens_once(self):
        from mutagen.id3 import ID3
        second = os.path.join(self.album, '02 Song.mp3')
        mp3(second)
        self.stage()
        first_copy = art.copy_after_save(self.root, self.song, self.prefix)
        again = art.copy_after_save(self.root, second, self.prefix)
        self.assertGreater(first_copy, 0)
        self.assertEqual(again, 0)
        self.assertEqual(ID3(second).getall('APIC')[0].data, CAA_FRONT)

    def test_disc_folders_share_one_artwork_folder(self):
        disc2 = os.path.join(self.album, 'CD 2', '01.mp3')
        mp3(disc2)
        self.stage()
        art.copy_after_save(self.root, disc2, self.prefix)
        self.assertTrue(os.path.isdir(os.path.join(self.album, 'Artwork', 'CAA')))
        self.assertFalse(os.path.exists(os.path.join(self.album, 'CD 2', 'Artwork')))

    def test_nothing_overwrites_what_is_already_there(self):
        self.stage()
        os.makedirs(os.path.join(self.album, 'Artwork', 'CAA'))
        mine = os.path.join(self.album, 'Artwork', 'CAA', f'{self.prefix} - front.jpg')
        Path(mine).write_bytes(b'MINE')
        Path(self.album, 'cover.jpg').write_bytes(b'MY COVER')
        art.copy_after_save(self.root, self.song, self.prefix)
        self.assertEqual(Path(mine).read_bytes(), b'MINE')
        self.assertEqual(Path(self.album, 'cover.jpg').read_bytes(), b'MY COVER')

    def test_staged_helpers_never_reach_the_album_folder(self):
        self.stage()
        art.copy_after_save(self.root, self.song, self.prefix)
        for name in art.STAGING_COVER_FILES + (art.MARKER,):
            self.assertFalse(list(Path(self.album).rglob(name)), name)

    def test_discogs_images_of_another_release_are_replaced(self):
        art.stage_discogs(self.root, 111, ['https://d/1.jpg', 'https://d/2.jpg'], 't', 'UA', 50, make_get())
        art.stage_discogs(self.root, 222, ['https://d/3.jpg'], 't', 'UA', 50, make_get())
        folder = os.path.join(self.root, 'Discogs')
        self.assertEqual(sorted(n for n in os.listdir(folder) if not n.startswith('.')), ['cover.jpg'])
        self.assertEqual(Path(folder, 'cover.jpg').read_bytes(), DG_3)
        self.assertEqual(Path(self.root, art.COVER_DISCOGS).read_bytes(), DG_3)

    def test_same_release_is_not_downloaded_twice(self):
        calls = []
        art.stage_discogs(self.root, 111, ['https://d/1.jpg', 'https://d/2.jpg'], 't', 'UA', 50, make_get(calls=calls))
        n = len(calls)
        art.stage_discogs(self.root, 111, ['https://d/1.jpg', 'https://d/2.jpg'], 't', 'UA', 50, make_get(calls=calls))
        self.assertEqual(len(calls), n)
        art.stage_caa(self.root, 'mbid-1', 'UA', make_get(calls=calls))
        n = len(calls)
        art.stage_caa(self.root, 'mbid-1', 'UA', make_get(calls=calls))
        self.assertEqual(len(calls), n)

    def test_the_discogs_token_goes_to_discogs_only(self):
        calls = []
        art.stage_caa(self.root, 'mbid-1', 'UA', make_get(calls=calls))
        art.stage_discogs(self.root, 1, ['https://d/1.jpg'], 'SECRET', 'UA', 50, make_get(calls=calls))
        for url, headers in calls:
            if url.startswith('https://d/'):
                self.assertEqual(headers.get('Authorization'), 'Discogs token=SECRET')
            else:
                self.assertNotIn('Authorization', headers)

    def test_max_images_counts_the_primary_one(self):
        art.stage_discogs(self.root, 1, ['https://d/1.jpg', 'https://d/2.jpg', 'https://d/3.jpg'], 't', 'UA', 2,
                          make_get())
        self.assertEqual(sorted(n for n in os.listdir(os.path.join(self.root, 'Discogs')) if not n.startswith('.')),
                         ['cover.jpg', 'image 001.jpg'])

    def test_background_downloads_are_waited_for(self):
        art.start_caa(self.root, 'mbid-1', 'UA', make_get())
        art.start_discogs(self.root, 5, ['https://d/1.jpg', 'https://d/2.jpg'], 't', 'UA', 50, make_get())
        art.copy_after_save(self.root, self.song, self.prefix)
        self.assertTrue(os.path.exists(os.path.join(self.album, 'Artwork', 'CAA', f'{self.prefix} - front.jpg')))
        self.assertTrue(os.path.exists(os.path.join(self.album, 'Artwork', 'Discogs', f'{self.prefix} - image 001.jpg')))

    def test_a_failing_download_job_does_not_raise(self):
        def broken(url, headers=None, timeout=15):
            raise RuntimeError('network down')
        logs = []
        art.start_caa(self.root, 'mbid-1', 'UA', broken, logs.append)
        art.wait_for_downloads(self.root, 5)
        self.assertTrue(any('failed' in m for m in logs))

    def test_nothing_staged_nothing_copied(self):
        self.assertEqual(art.copy_after_save(os.path.join(self.tmp.name, 'nowhere'), self.song, self.prefix), 0)
        self.assertFalse(os.path.exists(os.path.join(self.album, 'Artwork')))

    def test_prune(self):
        base = os.path.join(self.tmp.name, 'old')
        os.makedirs(os.path.join(base, 'a'))
        os.makedirs(os.path.join(base, 'b'))
        os.utime(os.path.join(base, 'a'), (1, 1))
        self.assertEqual(art.prune_cache(base, 7), 1)
        self.assertEqual(os.listdir(base), ['b'])


if __name__ == '__main__':
    unittest.main()
