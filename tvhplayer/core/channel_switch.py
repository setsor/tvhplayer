"""Opt-in per-generation channel switch timing, without URLs or credentials.

The UI and the URL worker share a transaction; event delivery is asynchronous.
Times are observation times, not proof of a valid rendered frame.
"""
from __future__ import annotations

import json
import os
import threading
import time


class ChannelSwitchTrace:
    def __init__(self, generation, channel, clock=time.monotonic, output=print):
        self.generation = generation
        self.channel = channel
        self._clock = clock
        self._output = output
        self._start = clock()
        self._lock = threading.Lock()
        self._seen = set()
        self.mark('selected')

    @classmethod
    def create(cls, generation, channel):
        if os.environ.get('TVHPLAYER_DEBUG_SWITCH', '').strip() not in ('', '0'):
            return cls(generation, channel)
        return None

    def mark(self, stage):
        with self._lock:
            if stage in self._seen:
                return
            self._seen.add(stage)
            self._output('TVH_SWITCH ' + json.dumps({
                'generation': self.generation,
                'channel': self.channel,
                'stage': stage,
                'ms': round((self._clock() - self._start) * 1000, 3),
            }, ensure_ascii=True), flush=True)
