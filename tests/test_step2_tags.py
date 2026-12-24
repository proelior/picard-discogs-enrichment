"""Step 2: the plugin's per-track tags (Discogs_Track_*) and the album artist's details."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import discogs_mapping as dm  # noqa: E402

RELEASE = {
    'id': 1, 'title': 'Album',
    'artists': [{'id': 77, 'name': 'Main Artist', 'join': ''}],
    'tracklist': [
        {'position': 'A1', 'title': 'One', 'type_': 'track'},
        {'position': 'A2', 'title': 'Two', 'type_': 'track',
         'artists': [{'id': 5, 'name': 'Guest (2)', 'join': ''}]},
        {'position': 'B1', 'title': 'Three', 'type_': 'track',
         'artists': [{'id': 77, 'name': 'main  artist', 'join': ''}],               # the release's own artist
         'extraartists': [{'name': 'Own Writer', 'role': 'Written-By'}]},
    ],
    'extraartists': [
        {'name': 'Wide Producer', 'role': 'Producer'},
        {'name': 'Rem Ixer (2)', 'role': 'Remix', 'tracks': 'A2'},
    ],
}


def tracks_of(release):
    out = []
    for disc in dm.parse_discs(release):
        out.extend(disc['tracks'])
    total = len(out)
    return [dm.extract_track_fields(t, i + 1, total) for i, t in enumerate(out)]


class TrackTags(unittest.TestCase):
    def setUp(self):
        self.t = tracks_of(RELEASE)

    def test_one_set_of_fields_per_track(self):
        self.assertEqual(len(self.t), 3)

    def test_position_is_discogs_own_text(self):
        self.assertEqual([t.get('Discogs_Track_Position') for t in self.t], ['A1', 'A2', 'B1'])

    def test_track_artist_only_when_it_is_not_the_releases_artist(self):
        self.assertNotIn('Discogs_Track_Artist', self.t[0])
        self.assertEqual(self.t[1]['Discogs_Track_Artist'], 'Guest (2)')       # the "(2)" kept
        self.assertNotIn('Discogs_Track_Artist', self.t[2])                    # same artist, only spelt differently

    def test_credits_are_the_albums_plus_those_naming_the_track_plus_its_own(self):
        self.assertEqual([t.get('Discogs_Track_Producer') for t in self.t], ['Wide Producer'] * 3)
        self.assertEqual([t.get('Discogs_Track_Remixer') for t in self.t], [None, 'Rem Ixer (2)', None])
        self.assertEqual([t.get('Discogs_Track_Writer') for t in self.t], [None, None, 'Own Writer'])

    def test_the_fork_s_own_per_track_tags_are_still_there(self):
        self.assertEqual(self.t[1]['title'], 'Two')
        self.assertIn('remixer', self.t[1])

    def test_without_scoped_credits_every_track_still_gets_the_albums(self):
        release = {'id': 2, 'artists': [{'id': 1, 'name': 'X'}],
                   'tracklist': [{'position': '1', 'title': 'a', 'type_': 'track'},
                                 {'position': '2', 'title': 'b', 'type_': 'track'}],
                   'extraartists': [{'name': 'P', 'role': 'Producer'}]}
        got = tracks_of(release)
        self.assertEqual([t.get('Discogs_Track_Producer') for t in got], ['P', 'P'])
        self.assertEqual([t.get('Discogs_Track_Position') for t in got], ['1', '2'])

    def test_a_credit_naming_no_track_of_the_release_is_not_spread_to_all(self):
        release = {'id': 3, 'artists': [{'id': 1, 'name': 'X'}],
                   'tracklist': [{'position': '1', 'title': 'a', 'type_': 'track'}],
                   'extraartists': [{'name': 'Lost', 'role': 'Mixed By', 'tracks': 'nonsense'}]}
        self.assertNotIn('Discogs_Track_Mixer', tracks_of(release)[0])

    def test_headings_are_no_tracks_and_sub_tracks_are_expanded(self):
        release = {'id': 4, 'artists': [{'id': 1, 'name': 'X'}], 'tracklist': [
            {'position': '', 'title': 'Side A', 'type_': 'heading'},
            {'position': '1', 'title': 'Suite', 'type_': 'index', 'sub_tracks': [
                {'position': '1.1', 'title': 'Part one', 'type_': 'track'},
                {'position': '1.2', 'title': 'Part two', 'type_': 'track'}]},
            {'position': '2', 'title': 'Single', 'type_': 'track'}]}
        self.assertEqual([t.get('Discogs_Track_Position') for t in tracks_of(release)], ['1.1', '1.2', '2'])

    def test_a_track_without_a_position_gets_no_position_tag(self):
        release = {'id': 5, 'artists': [{'id': 1, 'name': 'X'}],
                   'tracklist': [{'position': '', 'title': 'a', 'type_': 'track'}]}
        self.assertNotIn('Discogs_Track_Position', tracks_of(release)[0])

    def test_they_replace_an_old_value_in_every_mode_except_musicbrainz_only(self):
        for mode in (dm.MODE_COMBINE, dm.MODE_FILL_GAPS, dm.MODE_OVERRIDE, dm.MODE_DISCOGS_ONLY):
            self.assertEqual(dm.resolve_field_value(['old'], 'A2', mode, field='Discogs_Track_Position'), ['A2'], mode)
            self.assertEqual(dm.resolve_field_value([], ['x', 'y'], mode, field='Discogs_Track_Artist'), ['x', 'y'], mode)
        self.assertIsNone(dm.resolve_field_value(['old'], 'A2', dm.MODE_MB_ONLY, field='Discogs_Track_Position'))

    def test_other_tags_keep_their_merge_rules(self):
        self.assertIsNone(dm.resolve_field_value(['Old Title'], 'New Title', dm.MODE_FILL_GAPS, field='title'))

    def test_they_count_as_discogs_tags_for_clearing(self):
        self.assertEqual(dm.stale_discogs_tags(['Discogs_Track_Position', 'discogs_track_producer', 'title']),
                         ['Discogs_Track_Position', 'discogs_track_producer'])


class ArtistDetails(unittest.TestCase):
    def test_all_four_tags(self):
        data = {'realname': '  Real   Name ',
                'aliases': [{'name': 'A'}, {'name': 'A'}, {'name': 'B (2)'}],
                'groups': [{'name': 'The Group'}],
                'members': [{'name': 'M1'}, {'name': 'M2'}]}
        self.assertEqual(dm.artist_detail_tags(data), {
            'Discogs_Artist_Real_Name': 'Real Name', 'Discogs_Artist_Aliases': 'A; B (2)',
            'Discogs_Artist_Groups': 'The Group', 'Discogs_Artist_Members': 'M1; M2'})

    def test_lists_stop_at_25(self):
        data = {'members': [{'name': f'M{i}'} for i in range(40)]}
        self.assertEqual(len(dm.artist_detail_tags(data)['Discogs_Artist_Members'].split('; ')), 25)

    def test_a_band_has_no_real_name_and_empty_things_write_nothing(self):
        self.assertEqual(dm.artist_detail_tags({'realname': '', 'aliases': [], 'groups': None}), {})
        self.assertEqual(dm.artist_detail_tags({'members': [{'name': '  '}, {}, 'junk']}), {})
        self.assertEqual(dm.artist_detail_tags(None), {})
        self.assertEqual(dm.artist_detail_tags('not a dict'), {})


if __name__ == '__main__':
    unittest.main()
