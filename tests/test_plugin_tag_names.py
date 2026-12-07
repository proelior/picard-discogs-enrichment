"""The tags this fork writes carry the names of the author's own plugin (Discogs_Title_Case)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import discogs_mapping as dm  # noqa: E402

RELEASE = {
    'id': 123, 'master_id': 456, 'title': 'Angels & Demons', 'country': 'UK', 'notes': 'Some notes',
    'released': '2010-05-03', 'data_quality': 'Correct', 'uri': 'https://www.discogs.com/release/123-x',
    'artists': [{'id': 77, 'name': 'Artist A (2)', 'join': '&'}, {'id': 78, 'name': 'Artist B', 'join': ''}],
    'genres': ['Electronic'], 'styles': ['Trance', 'Progressive Trance'],
    'labels': [{'name': 'JOOF  Recordings', 'catno': 'J00F075R'}],
    'identifiers': [{'type': 'Barcode', 'value': '5060000000001'}, {'type': 'Matrix / Runout', 'value': 'AB-1'}],
    'formats': [{'name': 'File', 'qty': '1', 'descriptions': ['FLAC', 'Album']}],
    'companies': [{'name': 'Plant X', 'entity_type_name': 'Pressed By'},
                  {'name': 'Studio Y', 'entity_type_name': 'Lacquer Cut At'},
                  {'name': 'Plant Z', 'entity_type_name': 'Manufactured By'}],
    'extraartists': [{'name': 'Designer', 'role': 'Artwork By'}, {'name': 'Shooter', 'role': 'Photography By'},
                     {'name': 'Cutter', 'role': 'Lacquer Cut By'}],
    'community': {'have': 10, 'want': 5, 'rating': {'average': 4.5, 'count': 3}},
    'series': [{'name': 'Chill Out'}],
}


class PluginTagNames(unittest.TestCase):
    def setUp(self):
        self.f = dm.extract_discogs_fields(RELEASE)

    def test_names_match_the_plugin(self):
        expected = {
            'Discogs_Album_Artist': 'Artist A (2) & Artist B',     # "(2)" kept: the naming script relies on it
            'Discogs_Artist_ID': '77', 'Discogs_Artist_URL': 'https://www.discogs.com/artist/77',
            'Discogs_Release_ID': '123', 'Discogs_Release_URL': 'https://www.discogs.com/release/123',
            'Discogs_Master_ID': '456', 'Discogs_Master_URL': 'https://www.discogs.com/master/456',
            'Discogs_Genre': 'Electronic', 'Discogs_Country': 'UK', 'Discogs_Label': 'JOOF Recordings',
            'Discogs_Barcode': '5060000000001', 'Discogs_Format': 'File, FLAC, Album', 'Discogs_Format_Name': 'File',
            'Discogs_Release_Notes': 'Some notes', 'Discogs_Released': '2010-05-03',
            'Discogs_Pressed_By': ['Plant X', 'Plant Z'], 'Discogs_Lacquer_Cut_At': 'Studio Y',
            'Discogs_Artwork_By': 'Designer', 'Discogs_Photography_By': 'Shooter', 'Discogs_Lacquer_Cut_By': 'Cutter',
            'Discogs_Have': '10', 'Discogs_Want': '5', 'Discogs_Rating': '4.5', 'Discogs_Rating_Count': '3',
            'Discogs_Data_Quality': 'Correct', 'Discogs_Series': 'Chill Out',
        }
        for name, want in expected.items():
            self.assertIn(name, self.f, name)
            got = self.f[name]
            if isinstance(want, list):
                self.assertEqual(sorted(got if isinstance(got, list) else [got]), sorted(want), name)
            else:
                self.assertEqual(got if not isinstance(got, list) else got[0] if len(got) == 1 else got, want, name)
        self.assertEqual(self.f['Discogs_Style'], ['Trance', 'Progressive Trance'])

    def test_no_lowercase_discogs_names_left_except_fork_only(self):
        left = [k for k in self.f if k.startswith('discogs_')]
        self.assertEqual(left, [], left)

    def test_plugin_tag_helper(self):
        self.assertEqual(dm.plugin_tag('master_id'), 'Discogs_Master_ID')
        self.assertEqual(dm.plugin_tag('dj_mix_by'), 'Discogs_DJ_Mix_By')

    def test_various_artists(self):
        self.assertEqual(dm.discogs_album_artist([{'name': 'Various'}]), 'Various Artists')

    def test_supplementary_and_filters_see_title_case_names(self):
        self.assertTrue(dm.is_supplementary_field('Discogs_Pressed_By'))
        self.assertTrue(dm.is_supplementary_field('discogs_pressed_by'))   # FLAC returns names lower-cased
        self.assertNotIn('Discogs_Pressed_By', dm.filter_fields(self.f, companies=False))
        self.assertNotIn('Discogs_Identifier_Matrix_Runout', dm.filter_fields(self.f, identifiers=False))
        self.assertNotIn('Discogs_Have', dm.filter_fields(self.f, marketplace=False))
        self.assertIn('Discogs_Have', dm.filter_fields(self.f, marketplace=True))
        self.assertEqual(dm.stale_discogs_tags(['Discogs_Style', 'discogs_pressed_by', 'artist']),
                         ['Discogs_Style', 'discogs_pressed_by'])

    def test_case_insensitive_read(self):
        class M(dict):
            def getall(self, k): v = self.get(k, []); return v if isinstance(v, list) else [v]
        self.assertEqual(dm.get_tag_ci(M({'discogs_release_id': ['9']}), 'Discogs_Release_ID'), '9')


if __name__ == '__main__':
    unittest.main()
