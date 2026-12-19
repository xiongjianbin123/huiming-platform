"""Process-local observations, never evidence of stock or a persisted queue."""
from threading import RLock
from time import monotonic
from uuid import uuid4
from datetime import datetime, timezone

INTERVAL = 10
STALE_AFTER = 45


class BridgeMonitor:
    def __init__(self, enabled, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.enabled = enabled
        self.started = self.clock()
        self.progress = self.started
        self.data = {
            'instance': str(uuid4()), 'started_at': self.stamp(),
            'cycle_started_at': None, 'cycle_finished_at': None,
            'cycles': 0, 'groups': None, 'applied': None, 'blocked': None,
            'error': None, 'processing': False,
        }

    @staticmethod
    def stamp():
        return datetime.now(timezone.utc).isoformat()

    def begin(self):
        with self.lock:
            self.progress = self.clock()
            self.data.update(processing=True, cycle_started_at=self.stamp())

    def finish(self, groups=None, applied=None, blocked=None, error=None):
        with self.lock:
            self.progress = self.clock()
            self.data.update(processing=False, cycle_finished_at=self.stamp(),
                             cycles=self.data['cycles'] + 1, groups=groups,
                             applied=applied, blocked=blocked, error=error)

    def report(self, task):
        with self.lock:
            age = max(0, self.clock() - self.progress)
            if not self.enabled:
                state = 'disabled'
            elif task is None:
                state = 'unknown'
            elif task.done():
                state = 'stopped'
            elif age > STALE_AFTER:
                state = 'delayed'
            elif self.data['error']:
                state = 'retrying'
            elif not self.data['cycles']:
                state = 'starting'
            else:
                state = 'running'
            return {**self.data, 'state': state, 'checked_at': self.stamp(),
                    'age_seconds': round(age, 1), 'interval_seconds': INTERVAL,
                    'stale_after_seconds': STALE_AFTER}


def runtime_report(state):
    monitor = getattr(state, 'stock_bridge_monitor', None)
    if monitor is None:
        return {'state': 'unknown', 'checked_at': BridgeMonitor.stamp(),
                'interval_seconds': INTERVAL, 'cycle_finished_at': None}
    return monitor.report(getattr(state, 'stock_bridge_task', None))
