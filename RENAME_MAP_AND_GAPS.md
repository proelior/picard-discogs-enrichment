# picard-discogs-enrichment: your naming, your artwork, and your plugin's features (steps 1 and 2)

Base: `herculepirate/picard-discogs-enrichment` at a63dc93 (GPL-2.0-or-later: keep headers and LICENSE).
Patches, applied in this order:
1. `naming-and-artwork-on-upstream-latest-0.17.36.patch` (version 0.17.36): tag names, `Discogs_Album_Artist`, artwork commit.
2. `step1-features-on-0.17.36.patch` (version 0.17.37): section 2 below.
3. `step2-track-and-artist-tags-on-0.17.37.patch` (version 0.17.38): section 3 below.

## 1. Tag renames (0.17.36)
`discogs_style/_catalognumber/_release_id/_notes/_released/_format_descriptions/_master_id/_series/_data_quality` become
`Discogs_Style/Catalog_Number/Release_ID/Release_Notes/Released/Format_Descriptions/Master_ID/Series/Data_Quality`;
community, marketplace and "versions" tags likewise (`Discogs_Have`, `Discogs_Want`, `Discogs_Rating`, `Discogs_Main_Release_URL` …);
companies become `Discogs_<Role>` (`Discogs_Pressed_By`, `Discogs_Mastered_At`, `Discogs_Lacquer_Cut_At` …); credit jobs `Discogs_Artwork_By`,
`Discogs_Photography_By`, `Discogs_Lacquer_Cut_By` (other jobs `Discogs_Credit_<Job>`); identifiers `Discogs_Identifier_<Type>`.
Added from data already fetched: `Discogs_Album_Artist`, `Discogs_Artist_ID/URL`, `Discogs_Release_URL`, `Discogs_Master_URL`, `Discogs_Genre`,
`Discogs_Country`, `Discogs_Label`, `Discogs_Barcode`, `Discogs_Format`, `Discogs_Format_Name`.
Your artwork commit (e403d00) is carried over. `tm_*` (vendored TagMender) is never edited.

## 2. Step 1 (0.17.37)
| Feature | How it works here |
|---|---|
| `Discogs_Status`, `Discogs_Match_Source` | A release was applied: `LINKED` with `MUSICBRAINZ_LINK` (MusicBrainz names that very release) or `SEARCH_FALLBACK` (anything else: a search find, or a pressing chosen from your copy's proof). A search that ends with no match writes `MISSING_MB_DISCOGS_LINK` and `NONE`. |
| Discogs credits | `Discogs_Producer`, `_Mixer`, `_Remixer`, `_Engineer`, `_Writer`, `_Mastered_By`, `_Arranged_By`, `_Artwork_By`, `_Lyricist`, `_Composer`, `_Vocals`, `_Featuring`, `_DJ_Mix`, `_Compiled_By`, `_Recorded_By`, `_Photography_By`, `_Lacquer_Cut_By`: release level, names joined with "; ", every credit of the release (track-limited ones too), your role table incl. the "sound" guard. Picard's own `producer`, `engineer`, `performer:*` are still written. Treated as album-wide, so they survive another pressing. |
| 16 streaming / store links | `Bandcamp_URL`, `Beatport_URL`, `AppleMusic_URL`, `Spotify_URL`, `SoundCloud_URL`, `Qobuz_URL`, `Amazon_URL`, `HDtracks_URL`, `7digital_URL`, `PonoMusic_URL`, `Deezer_URL`, `Tidal_URL`, `YouTubeMusic_URL`, `JunoDownload_URL`, `Traxsource_URL`, `Boomkat_URL`. From the links Picard already fetched from MusicBrainz, matched by domain; no extra request; written even without a Discogs match. Setting `streaming_links` (default on; no checkbox). |
| Tags kept from the files | When there is no Discogs data (no token, or a search that finds nothing), `Discogs_Album_Artist`, `_Artist_ID`, `_Master_ID`, `_Genre`, `_Style` (all values) and `genre`/`style` are carried from the files' own tags onto the album, tracks and files, so a reload does not change your folder names. Not run in "MusicBrainz only" mode. |
| Release status | The fork's old `discogs_status` ("Accepted"/"Draft") is only written when it is not "Accepted", as `Discogs_Release_Status`; `Discogs_Status` is the match state. |
| Manifest | `homepage` and `report_bugs_to` point at your fork; `proelior` added to `maintainers`; `authors` and licence unchanged. |

Not covered by step 1: the manual **Search Discogs…** action writes no match state (it is a separate code path); a linked release the plugin
rejects as the wrong kind, and the picker, leave the album without a match state. The restore only runs for the no-token and no-match exits.

## 3. Step 2 (0.17.38)
| Feature | How it works here |
|---|---|
| `Discogs_Track_Position` | Discogs' own position text for each track (`A1`, `B2`, `1-03`), index tracks expanded and headings skipped. |
| `Discogs_Track_Artist` | Only when the track names an artist other than the release's (compared ignoring case and spacing); the "(2)" is kept. |
| `Discogs_Track_Producer`, `_Remixer`, `_Writer`, … (same 17 roles as the release-level tags) | The album-wide credits, plus those naming this track, plus the track's own, as in your plugin. Built from the fork's own credit scope, so one thing differs on purpose: a credit whose track list names no track of the release is left off, not spread to every track. |
| `Discogs_Artist_Real_Name`, `_Aliases`, `_Groups`, `_Members` | One `/artists/{id}` request for the release's first artist, after the release is applied (kept 7 days by the response cache). At most 25 names per list, joined with "; ", "(2)" kept. Written to the album, its tracks and files when the answer arrives. Not asked for "Various" or when the release holds more than the album. Setting `artist_details` (default on; no checkbox). |

Per-track tags are Discogs' current value in every merge mode (a reload replaces an old value instead of combining or keeping it); they are
cleared with the other Discogs tags in "MusicBrainz only" mode. They need the plugin's per-track tags option, as the fork's own per-track tags do.

## 4. Still not in the fork (yours has it)
Nothing planned. Skipped on purpose: token from `DISCOGS_TOKEN` / `discogs_token.txt`. Not covered: the manual **Search Discogs…**
action writes no match state or artist details (a separate code path). No longer a gap: upstream keeps a persistent SQLite response cache.

## 5. Tests and caveats
- 54 new tests (`test_plugin_tag_names`, `test_step1_tags`, `test_step2_tags`, `test_picard_hooks`); the hooks test loads the real plugin module against stand-ins for
  picard/PyQt6 and runs the Picard-facing functions on fake albums and files (it skips itself if it cannot load).
- `test_credits_parity` compares the renamed families under your names and ignores the credit tags only this fork writes.
- Sandbox result with a stand-in for `mutagen`: no new failures against his untouched code, except the 18 `test_artwork` tests (they need the real `mutagen`
  and passed on your server for 0.17.35). Run the full suite after applying.
- NOT run inside Picard. TagMender reads the old lower-case names from files: fine on FLAC, not on MP3 / M4A.
