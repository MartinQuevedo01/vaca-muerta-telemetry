import pytest

from telemetry.field import Field
from telemetry.monitor import Monitor
from telemetry.registers import decode


class Rig:
    """Un ducto y su centro de control, para contar historias en pocas líneas."""

    def __init__(self, seed):
        self.field = Field(1_800_000_000_000, seed=seed)
        self.monitor = Monitor()
        self.frames = {}
        self.link = True
        self.watch(60)

    def watch(self, seconds):
        for _ in range(round(seconds)):
            self.field.advance(1)
            if self.link:
                self.frames.update({n: decode(words) for n, words in self.field.read().items() if words})
            self.monitor.update(self.field.now, self.frames)

    def leak(self, km, millimeters):
        self.field.command('leak', km=km, millimeters=millimeters)

    @property
    def alarms(self):
        """Las que siguen activas."""
        return {alarm.id: alarm for alarm in self.monitor.alarms.sorted() if alarm.state != 'cleared'}

    @property
    def found(self):
        return self.monitor.detector.leak


@pytest.fixture
def rig():
    return Rig(seed=11)


@pytest.fixture
def make_rig():
    return Rig
