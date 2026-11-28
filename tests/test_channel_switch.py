import json
from tvhplayer.core.channel_switch import ChannelSwitchTrace


def test_trace_is_opt_in(monkeypatch):
    monkeypatch.delenv('TVHPLAYER_DEBUG_SWITCH', raising=False)
    assert ChannelSwitchTrace.create(1, 'News') is None
    monkeypatch.setenv('TVHPLAYER_DEBUG_SWITCH', '0')
    assert ChannelSwitchTrace.create(1, 'News') is None
    monkeypatch.setenv('TVHPLAYER_DEBUG_SWITCH', '1')
    assert ChannelSwitchTrace.create(1, 'News') is not None


def test_trace_records_each_stage_once_with_relative_time():
    now = [5.0]
    lines = []
    trace = ChannelSwitchTrace(8, 'News HD', clock=lambda: now[0],
                               output=lambda text, **kw: lines.append(text))
    now[0] = 5.25
    trace.mark('url_request')
    now[0] = 6.0
    trace.mark('url_request')
    trace.mark('url_delivered')
    rows = [json.loads(line.removeprefix('TVH_SWITCH ')) for line in lines]
    assert [(r['stage'], r['ms']) for r in rows] == [
        ('selected', 0.0), ('url_request', 250.0), ('url_delivered', 1000.0)]
    assert all(r['generation'] == 8 and r['channel'] == 'News HD' for r in rows)
