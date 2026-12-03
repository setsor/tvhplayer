"""Server subtitle preferences, independent of the Qt and MPV runtimes."""

from tvhplayer.core.models import ServerConfig
from tvhplayer.core.subtitle_preferences import (
    normalize_subtitle_language,
    preferred_subtitle_track,
    subtitle_track_language,
)


def test_server_subtitle_language_is_normalized_and_persisted():
    server = ServerConfig.from_dict({
        "name": "TVH", "url": "http://tvh:9981",
        "subtitle_language": "Romanian",
        "remember_subtitle_selection": True,
    })
    assert server.subtitle_language == "ron"
    assert server.remember_subtitle_selection is True
    restored = ServerConfig.from_dict(server.to_dict())
    assert restored.subtitle_language == "ron"
    assert restored.remember_subtitle_selection is True


def test_missing_or_invalid_preferences_fail_closed():
    default = ServerConfig.from_dict({"name": "TVH", "url": "http://tvh:9981"})
    assert default.subtitle_language == ""
    assert not default.remember_subtitle_selection
    invalid = ServerConfig.from_dict({
        "name": "TVH", "url": "http://tvh:9981",
        "subtitle_language": "English Romanian",
        "remember_subtitle_selection": "true",
    })
    assert invalid.subtitle_language == ""
    assert not invalid.remember_subtitle_selection


def test_mpv_dvb_track_language_aliases_and_no_guessing():
    assert normalize_subtitle_language("rum") == "ron"
    assert normalize_subtitle_language("Romanian") == "ron"
    assert normalize_subtitle_language("fr") == "fra"
    assert subtitle_track_language("DVB Subtitles - rum") == "ron"
    assert subtitle_track_language("English - eng") == "eng"
    assert subtitle_track_language("Subtitle 2") is None
    assert preferred_subtitle_track([
        (5, "DVB Subtitles - eng"),
        (7, "DVB Subtitles - rum"),
    ], "Romanian") == 7
    assert preferred_subtitle_track([(1, "English")], "ron") is None
    assert preferred_subtitle_track([(1, "DVB Subtitles")], "ron") is None


def test_ambiguous_subtitle_label_is_not_automatically_selected():
    assert preferred_subtitle_track([(1, "Romanian / English"), (2, "DVB - ron")], "ron") == 2
    assert preferred_subtitle_track([(1, "Romanian / English")], "ron") is None


def test_subtitle_preferences_survive_config_file_roundtrip(tmp_path):
    from tvhplayer.core.config import ConfigStore
    path = tmp_path / 'tvhplayer.conf'
    store = ConfigStore(path)
    store.servers = [
        {'name': 'First', 'url': 'http://first:9981', 'subtitle_language': 'rum',
         'remember_subtitle_selection': True},
        {'name': 'Second', 'url': 'http://second:9981'},
    ]
    store.save()
    loaded = ConfigStore(path)
    assert loaded.servers[0]['subtitle_language'] == 'ron'
    assert loaded.servers[0]['remember_subtitle_selection'] is True
    assert loaded.servers[1]['subtitle_language'] == ''
    assert loaded.servers[1]['remember_subtitle_selection'] is False
