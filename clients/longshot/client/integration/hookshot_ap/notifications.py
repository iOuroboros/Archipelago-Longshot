"""Cosmetic events emitted only after a durable check or verified delivery."""
from collections import deque


class Notifications:
    def __init__(self):
        self.pending = deque(maxlen=64)

    def add(self, key, item, sender=None):
        def clean(value, limit):
            from .presentation import display_text
            return display_text(str(value)).encode('utf-8')[:limit].decode('utf-8', 'ignore')
        self.pending.append(dict(key=clean(key, 160), item=clean(item, 128),
                                 sender=clean(sender or '', 128), received=int(sender is not None)))

    def found(self, key, item, recipient, sender=None):
        # Fit both names in the existing renderer's item field, including legacy builds.
        def fit(text, limit):
            raw = text.encode('utf-8')
            return text if len(raw) <= limit else raw[:limit-3].decode('utf-8', 'ignore') + '...'
        player = fit(recipient, 48)
        self.add(key, fit(item, 128 - len(player.encode('utf-8')) - 5) + ' for ' + player, sender)

    def drain(self):
        events = list(self.pending)
        self.pending.clear()
        return events
