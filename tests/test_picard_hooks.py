"""The Picard-facing hooks of step 1, run on fake albums, tracks and files.

The plugin module is loaded against stand-ins for picard and PyQt6 (neither is importable outside Picard);
if it cannot be loaded here the tests are skipped.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


class _Dummy:
    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Dummy()

    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return _Dummy()

    def __iter__(self):
        return iter(())

    def __or__(self, o):
        return self
    __ror__ = __or__

    def __bool__(self):
        return False


class _Meta(type):
    def __getattr__(cls, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return _Dummy()


class _Stub(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        cls = _Meta(name, (), {'__init__': lambda self, *a, **k: None, '__getattr__': lambda self, n: _Dummy()})
        setattr(self, name, cls)
        return cls


class _Finder:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in ('picard', 'PyQt6', 'PyQt5'):
            return importlib.machinery.ModuleSpec(name, self, is_package=True)

    def create_module(self, spec):
        return _Stub(spec.name)

    def exec_module(self, module):
        module.__path__ = []


def load_plugin():
    finder = _Finder()
    sys.meta_path.insert(0, finder)
    before = set(sys.modules)
    try:
        spec = importlib.util.spec_from_file_location('discogs_enrichment_under_test', os.path.join(ROOT, '__init__.py'),
                                                      submodule_search_locations=[ROOT])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.meta_path.remove(finder)
        for name in set(sys.modules) - before:
            if name.split('.')[0] in ('picard', 'PyQt6', 'PyQt5'):
                del sys.modules[name]


class FakeMeta(dict):
    def __setitem__(self, k, v):
        super().__setitem__(k, list(v) if isinstance(v, (list, tuple)) else [v])

    def getall(self, k):
        return list(self.get(k, []))


class FakeFile:
    def __init__(self, orig=None):
        self.metadata = FakeMeta()
        self.orig_metadata = FakeMeta(orig or {})


class FakeTrack:
    def __init__(self, files):
        self.metadata = FakeMeta()
        self.files = files


class FakeAlbum:
    def __init__(self, orig_tags):
        self.id = 'mbid'
        self.files = [FakeFile(orig_tags), FakeFile(orig_tags)]
        self.tracks = [FakeTrack([f]) for f in self.files]

    def iterfiles(self):
        return iter(self.files)


try:
    PLUGIN = load_plugin()
    LOAD_ERROR = None
except Exception as exc:                                  # pragma: no cover
    PLUGIN, LOAD_ERROR = None, exc


@unittest.skipIf(PLUGIN is None, f'the plugin module cannot be loaded here: {LOAD_ERROR!r}')
class Hooks(unittest.TestCase):
    def setUp(self):
        self.saved = {n: getattr(PLUGIN, n) for n in ('settings', '_album_is_alive', '_refresh_album_ui')}
        self.refreshed = []
        PLUGIN.settings = {'streaming_links': True}
        PLUGIN._album_is_alive = lambda album: True
        PLUGIN._refresh_album_ui = lambda album: self.refreshed.append(album)
        self.tags = {'discogs_album_artist': ['Sid Shanti - Deck Wizards'], 'discogs_artist_id': ['77'],
                     'discogs_genre': ['Electronic; Dance'], 'discogs_style': ['Trance', 'Goa Trance']}

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(PLUGIN, name, value)

    def test_streaming_links_go_on_the_album(self):
        md = FakeMeta()
        PLUGIN.streaming_links_processor(None, FakeAlbum({}), md, {'relations': [
            {'type': 'streaming', 'url': {'resource': 'https://open.spotify.com/album/x'}}]})
        self.assertEqual(md.getall('Spotify_URL'), ['https://open.spotify.com/album/x'])

    def test_streaming_links_can_be_switched_off(self):
        PLUGIN.settings = {'streaming_links': False}
        md = FakeMeta()
        PLUGIN.streaming_links_processor(None, FakeAlbum({}), md, {'relations': [
            {'type': 'streaming', 'url': {'resource': 'https://open.spotify.com/album/x'}}]})
        self.assertEqual(dict(md), {})

    def test_a_broken_release_node_does_not_break_the_load(self):
        PLUGIN.streaming_links_processor(None, FakeAlbum({}), FakeMeta(), 'not a node')      # no exception

    def test_tags_kept_from_the_files_reach_album_tracks_and_files(self):
        album, md = FakeAlbum(self.tags), FakeMeta()
        kept = PLUGIN._restore_preferred_tags(album, md)
        self.assertEqual(kept, ['Discogs_Album_Artist', 'Discogs_Artist_ID', 'Discogs_Genre', 'Discogs_Style',
                                'genre', 'style'])
        for target in [md] + [t.metadata for t in album.tracks] + [f.metadata for f in album.files]:
            self.assertEqual(target.getall('Discogs_Album_Artist'), ['Sid Shanti - Deck Wizards'])
            self.assertEqual(target.getall('genre'), ['Electronic', 'Dance'])
            self.assertEqual(target.getall('Discogs_Style'), ['Trance', 'Goa Trance'])

    def test_files_without_those_tags_keep_nothing(self):
        album, md = FakeAlbum({'title': ['x']}), FakeMeta()
        self.assertEqual(PLUGIN._restore_preferred_tags(album, md), [])
        self.assertEqual(dict(md), {})

    def test_no_match_is_written_everywhere_and_keeps_the_files_tags(self):
        album, md = FakeAlbum(self.tags), FakeMeta()
        PLUGIN._no_discogs_match(album, md)
        for target in [md] + [t.metadata for t in album.tracks] + [f.metadata for f in album.files]:
            self.assertEqual(target.getall('Discogs_Status'), ['MISSING_MB_DISCOGS_LINK'])
            self.assertEqual(target.getall('Discogs_Match_Source'), ['NONE'])
            self.assertEqual(target.getall('Discogs_Album_Artist'), ['Sid Shanti - Deck Wizards'])
        self.assertEqual(self.refreshed, [album])

    def test_an_album_that_went_away_is_left_alone(self):
        PLUGIN._album_is_alive = lambda album: False
        album, md = FakeAlbum(self.tags), FakeMeta()
        PLUGIN._no_discogs_match(album, md)
        self.assertEqual(dict(md), {})
        self.assertEqual(self.refreshed, [])


class FakeClient:
    def __init__(self, data):
        self.data, self.asked = data, []

    def get_artist(self, artist_id, handler):
        self.asked.append(artist_id)
        handler(self.data)


@unittest.skipIf(PLUGIN is None, f'the plugin module cannot be loaded here: {LOAD_ERROR!r}')
class ArtistDetails(unittest.TestCase):
    DATA = {'realname': 'Real Name', 'aliases': [{'name': 'Alias'}], 'groups': [{'name': 'Group'}], 'members': []}

    def setUp(self):
        self.saved = {n: getattr(PLUGIN, n) for n in ('settings', '_album_is_alive', '_refresh_album_ui')}
        self.refreshed = []
        PLUGIN.settings = {'artist_details': True}
        PLUGIN._album_is_alive = lambda album: True
        PLUGIN._refresh_album_ui = lambda album: self.refreshed.append(album)
        self.release = {'artists': [{'id': 77, 'name': 'Main Artist'}]}
        PLUGIN._APPLIED_BY_ALBUM.clear()

    def tearDown(self):
        PLUGIN._APPLIED_BY_ALBUM.clear()
        for name, value in self.saved.items():
            setattr(PLUGIN, name, value)

    def run_it(self, release=None, data=None, album=None):
        album, md = album or FakeAlbum({}), FakeMeta()
        client = FakeClient(self.DATA if data is None else data)
        PLUGIN._fetch_artist_details(client, album, md, self.release if release is None else release)
        return client, album, md

    def test_the_details_reach_album_tracks_and_files(self):
        client, album, md = self.run_it()
        self.assertEqual(client.asked, ['77'])
        for target in [md] + [t.metadata for t in album.tracks] + [f.metadata for f in album.files]:
            self.assertEqual(target.getall('Discogs_Artist_Real_Name'), ['Real Name'])
            self.assertEqual(target.getall('Discogs_Artist_Aliases'), ['Alias'])
            self.assertEqual(target.getall('Discogs_Artist_Groups'), ['Group'])
            self.assertEqual(target.getall('Discogs_Artist_Members'), [])
        self.assertEqual(self.refreshed, [album])

    def test_a_file_that_attaches_later_is_remembered(self):
        import weakref
        album = FakeAlbum({})
        PLUGIN._APPLIED_BY_ALBUM[id(album)] = (weakref.ref(album), {'title': 'x'}, {}, 1)
        self.run_it(album=album)
        self.assertEqual(PLUGIN._APPLIED_BY_ALBUM[id(album)][1]['Discogs_Artist_Real_Name'], 'Real Name')

    def test_various_artists_is_not_asked_about(self):
        client, _album, md = self.run_it(release={'artists': [{'id': 194, 'name': 'Various'}]})
        self.assertEqual((client.asked, dict(md)), ([], {}))

    def test_no_artist_id_no_request(self):
        for release in ({}, {'artists': []}, {'artists': [{'name': 'No Id'}]}, {'artists': ['junk']}):
            client, _album, md = self.run_it(release=release)
            self.assertEqual((client.asked, dict(md)), ([], {}), release)

    def test_it_can_be_switched_off(self):
        PLUGIN.settings = {'artist_details': False}
        client, _album, md = self.run_it()
        self.assertEqual((client.asked, dict(md)), ([], {}))

    def test_a_failed_request_writes_nothing(self):
        client, _album, md = self.run_it(data={})
        self.assertEqual(dict(md), {})
        self.assertEqual(self.refreshed, [])

    def test_an_album_that_went_away_meanwhile_is_left_alone(self):
        PLUGIN._album_is_alive = lambda album: False
        _client, _album, md = self.run_it()
        self.assertEqual(dict(md), {})


@unittest.skipIf(PLUGIN is None, f'the plugin module cannot be loaded here: {LOAD_ERROR!r}')
class OutputPreferences(unittest.TestCase):
    """The plugin's own tags are not performers, companies, identifiers or marketplace data: no switch removes them."""
    def test_shape_fields_keeps_them_with_every_switch_off(self):
        saved = PLUGIN.settings
        PLUGIN.settings = {'style_mode': '', 'marketplace': False, 'performers': False, 'companies': False,
                           'identifiers': False, 'protected_tags': ''}
        try:
            fields = {'Discogs_Track_Position': 'A1', 'Discogs_Track_Artist': 'Guest (2)', 'Discogs_Track_Producer': 'P',
                      'Discogs_Producer': 'P', 'Discogs_Artist_Real_Name': 'Real', 'Discogs_Status': 'LINKED',
                      'Discogs_Pressed_By': 'Plant', 'performer:cello': 'C'}
            kept = PLUGIN._shape_fields(fields)
        finally:
            PLUGIN.settings = saved
        for name in ('Discogs_Track_Position', 'Discogs_Track_Artist', 'Discogs_Track_Producer', 'Discogs_Producer',
                     'Discogs_Artist_Real_Name', 'Discogs_Status'):
            self.assertIn(name, kept, name)
        self.assertNotIn('Discogs_Pressed_By', kept)          # a company: its switch is off
        self.assertNotIn('performer:cello', kept)             # a performer: its switch is off


if __name__ == '__main__':
    unittest.main()
