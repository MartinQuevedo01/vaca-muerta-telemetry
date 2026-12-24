"""Alarmas con el ciclo de vida de ISA-18.2.

Una alarma pide que alguien haga algo. Si se resuelve sola antes de que la miren, sigue en
la lista hasta que un operador la reconozca: que haya pasado también es información.
"""
from dataclasses import dataclass, field

UNACKED, ACKED, CLEARED = 'unacked', 'acked', 'cleared'  # activa sin ver, activa vista, resuelta sin ver


@dataclass(frozen=True)
class Rule:
    priority: int        # 1 es la más urgente
    on_delay: float = 0  # s que tiene que durar para sonar
    off_delay: float = 0


RULES = {
    'leak': Rule(1),
    'pressure_max': Rule(1, 1, 5),
    'pressure_high': Rule(2, 3, 10),
    'pressure_low': Rule(2, 3, 10),
    'flow_low': Rule(3, 5, 10),
    'offline': Rule(2, 5, 2),
    'link': Rule(1, 5, 2),
    'broken': Rule(2, 2, 2),
    'frozen': Rule(3),
}


@dataclass
class Alarm:
    kind: str
    tag: str
    raised: float
    state: str = UNACKED
    value: float | None = None
    cleared: float | None = None
    details: dict = field(default_factory=dict)

    @property
    def id(self):
        return f'{self.tag}.{self.kind}'

    @property
    def priority(self):
        return RULES[self.kind].priority


class AlarmList:
    def __init__(self):
        self.alarms = {}
        self.pending = {}   # condiciones que todavía no duraron lo suficiente
        self.journal = []   # (hora, id, qué pasó, detalle): lo vacía quien lo guarda

    def check(self, now, kind, tag, active, value=None, **details):
        """Una vuelta de la condición. `active` puede ser None: no se sabe, y no cambia nada."""
        key = f'{tag}.{kind}'
        rule = RULES[kind]
        alarm = self.alarms.get(key)
        ringing = alarm is not None and alarm.state != CLEARED
        if ringing and details:
            alarm.details.update(details)
        if active is None or active == ringing:
            self.pending.pop(key, None)
            return
        since = self.pending.setdefault(key, now)
        if now - since < (rule.on_delay if active else rule.off_delay) * 1000:
            return
        del self.pending[key]
        if active:
            self.alarms[key] = Alarm(kind, tag, now, value=value, details=details)
            self._log(now, key, 'raised', value)
        else:
            alarm.cleared = now
            self._log(now, key, 'cleared', value)
            if alarm.state == ACKED:
                del self.alarms[key]
            else:
                alarm.state = CLEARED

    def acknowledge(self, now, key, who):
        alarm = self.alarms.get(key)
        if alarm is None or alarm.state == ACKED:
            return False
        self._log(now, key, 'acked', who)
        if alarm.state == CLEARED:
            del self.alarms[key]
        else:
            alarm.state = ACKED
        return True

    def _log(self, now, key, what, detail):
        self.journal.append((now, key, what, detail))

    def sorted(self):
        """Primero lo que nadie vio, lo más urgente y lo más nuevo."""
        return sorted(self.alarms.values(), key=lambda a: (a.state != UNACKED, a.priority, -a.raised))
