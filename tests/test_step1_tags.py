"""Step 1: match state, the plugin's credit tags, the streaming links, the tags kept from the files."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import discogs_mapping as dm  # noqa: E402


class Meta(dict):
    """The little of Picard's Metadata that the mapping reads."""
    def getall(self, k):
        v = self.get(k, [])
        return v if isinstance(v, list) else [v]


class MatchState(unittest.TestCase):
    def test_the_link_is_the_source_when_musicbrainz_names_that_release(self):
        self.assertEqual(dm.match_state(123, '123'),
                         {'Discogs_Status': 'LINKED', 'Discogs_Match_Source': 'MUSICBRAINZ_LINK'})

    def test_anything_else_is_a_search_find(self):
        self.assertEqual(dm.match_state(456, '123')['Discogs_Match_Source'], 'SEARCH_FALLBACK')
        self.assertEqual(dm.match_state(456, None)['Discogs_Match_Source'], 'SEARCH_FALLBACK')

    def test_no_match(self):
        self.assertEqual(dm.NO_MATCH_STATE, {'Discogs_Status': 'MISSING_MB_DISCOGS_LINK',
                                             'Discogs_Match_Source': 'NONE'})

    def test_the_release_status_is_only_written_when_it_says_something(self):
        self.assertNotIn('Discogs_Release_Status', dm.extract_discogs_fields({'id': 1, 'status': 'Accepted'}))
        self.assertEqual(dm.extract_discogs_fields({'id': 1, 'status': 'Draft'}).get('Discogs_Release_Status'), 'Draft')
        self.assertNotIn('Discogs_Status', dm.extract_discogs_fields({'id': 1, 'status': 'Draft'}))   # that is the match state


class Credits(unittest.TestCase):
    RELEASE = {'extraartists': [
        {'name': 'Pro Ducer', 'role': 'Written-By, Producer'},
        {'name': 'Pro Ducer', 'role': 'Mixed By'},
        {'name': 'Rem Ixer (2)', 'role': 'Remix', 'tracks': '2'},          # limited to a track: still listed
        {'name': 'Dee Jay', 'role': 'DJ Mix'},
        {'name': 'Mast Er', 'role': 'Mastered By'},
        {'name': 'Snd', 'role': 'Sound Designer'},                          # not artwork, no tag
        {'name': 'Pho To', 'role': 'Photography By'},
        {'name': 'Vo Cal', 'role': 'Vocals [Lead, Backing]'},
        {'name': 'Nobody', 'role': 'Management'},
        {'name': '', 'role': 'Producer'},
    ]}

    def test_the_plugin_credit_tags(self):
        self.assertEqual(dm.extract_plugin_credits(self.RELEASE), {
            'Discogs_Producer': 'Pro Ducer', 'Discogs_Mixer': 'Pro Ducer', 'Discogs_Remixer': 'Rem Ixer (2)',
            'Discogs_Writer': 'Pro Ducer', 'Discogs_Mastered_By': 'Mast Er', 'Discogs_Vocals': 'Vo Cal',
            'Discogs_DJ_Mix': 'Dee Jay', 'Discogs_Photography_By': 'Pho To'})

    def test_several_names_are_joined(self):
        r = {'extraartists': [{'name': 'A', 'role': 'Producer'}, {'name': 'B', 'role': 'Producer'},
                              {'name': 'A', 'role': 'Co-producer'}]}
        self.assertEqual(dm.extract_plugin_credits(r), {'Discogs_Producer': 'A; B'})

    def test_they_are_in_the_fields_and_album_wide(self):
        f = dm.extract_discogs_fields(self.RELEASE)
        self.assertEqual(f['Discogs_Producer'], 'Pro Ducer')
        self.assertTrue(dm.is_album_wide('Discogs_Producer'))
        self.assertIn('Discogs_Producer', dm.album_wide_only(f))
        self.assertIn('Discogs_Producer', dm.filter_fields(f, performers=False))

    def test_the_standard_credit_tags_are_still_written(self):
        f = dm.extract_discogs_fields(self.RELEASE)
        self.assertIn('producer', f)


class StreamingLinks(unittest.TestCase):
    def test_links_are_recognised_by_their_domain(self):
        node = {'relations': [
            {'type': 'discogs', 'url': {'resource': 'https://www.discogs.com/release/1'}},
            {'type': 'streaming', 'url': {'resource': 'https://notspotify.com/'}},                  # not a subdomain
            {'type': 'streaming', 'url': {'resource': 'https://open.spotify.com/album/x'}},
            {'type': 'purchase for download', 'url': {'resource': 'https://artist.bandcamp.com/album/y'}},
            {'type': 'purchase for mail-order', 'url': {'resource': 'https://www.amazon.co.uk/dp/B0'}},
            {'type': 'streaming', 'url': {'resource': 'https://music.apple.com/gb/album/z'}},
            {'type': 'streaming', 'url': {'resource': 'https://open.spotify.com/album/second'}},   # the first wins
            {'type': 'other', 'url': {'resource': 'https://example.org/'}},
        ]}
        self.assertEqual(dm.streaming_links(node), {
            'Spotify_URL': 'https://open.spotify.com/album/x',
            'Bandcamp_URL': 'https://artist.bandcamp.com/album/y',
            'Amazon_URL': 'https://www.amazon.co.uk/dp/B0',
            'AppleMusic_URL': 'https://music.apple.com/gb/album/z'})

    def test_all_sixteen_services(self):
        self.assertEqual(len(dm._STREAMING_SERVICES) + 1, 16)       # fifteen domains and Amazon's many

    def test_nothing_to_read(self):
        self.assertEqual(dm.streaming_links({}), {})
        self.assertEqual(dm.streaming_links(None), {})
        self.assertEqual(dm.streaming_links('not a node'), {})
        self.assertEqual(dm.streaming_links({'relations': [{'url': None}, 'junk']}), {})


class KeptFromTheFiles(unittest.TestCase):
    def test_a_flac_gives_lower_case_names(self):
        f = Meta({'discogs_album_artist': ['Sid Shanti - Deck Wizards'], 'discogs_artist_id': ['77'],
                  'discogs_master_id': ['9'], 'discogs_genre': ['Electronic; Dance'],
                  'discogs_style': ['Trance', 'Goa Trance'], 'title': ['x']})
        got = dm.preferred_tags_from_files([f])
        self.assertEqual(got, {'Discogs_Album_Artist': 'Sid Shanti - Deck Wizards', 'Discogs_Artist_ID': '77',
                               'Discogs_Master_ID': '9', 'Discogs_Genre': 'Electronic; Dance',
                               'Discogs_Style': ['Trance', 'Goa Trance'],
                               'genre': ['Electronic', 'Dance'], 'style': ['Trance', 'Goa Trance']})

    def test_an_mp3_keeps_its_case_and_the_first_file_that_has_a_tag_wins(self):
        a = Meta({'title': ['no tags here']})
        b = Meta({'Discogs_Album_Artist': ['Various'], 'style': ['Ambient']})
        c = Meta({'Discogs_Album_Artist': ['Someone Else']})
        got = dm.preferred_tags_from_files([a, b, c])
        self.assertEqual(got['Discogs_Album_Artist'], 'Various Artists')       # normalised, as the plugin does
        self.assertEqual(got['style'], ['Ambient'])

    def test_nothing_on_the_files_nothing_kept(self):
        self.assertEqual(dm.preferred_tags_from_files([Meta({'title': ['x']})]), {})
        self.assertEqual(dm.preferred_tags_from_files([]), {})


if __name__ == '__main__':
    unittest.main()
