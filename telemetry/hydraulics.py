"""Flujo transitorio en el ducto, por el método de las características.

Cada cambio de caudal viaja por el caño como una onda de presión. Con el paso de tiempo
igual a lo que tarda la onda en cruzar un tramo, las ecuaciones se resuelven nodo por nodo
y el frente no se desdibuja: por eso una fuga se ve llegar a cada sensor.
"""
from math import sqrt

from . import line

SUCTION = 60.0         # m: presión con que llega el crudo a la bomba
PUMP_HEAD = 905.0      # m a caudal cero
PUMP_SLOPE = 8640.0    # m/(m3/s)^2
TANK = 12.0            # m: nivel del tanque de la terminal


class Pipe:
    def __init__(self, step=250.0):
        self.dx = step
        self.n = round(line.LENGTH_KM * 1000 / step)
        self.dt = step / line.WAVE_SPEED
        self.z = [line.elevation(i * step / 1000) for i in range(self.n + 1)]
        self.b = line.WAVE_SPEED / (line.G * line.AREA)
        self.r = line.friction_loss(1, step)
        self.pump = 1.0      # velocidad, de 0 a 1
        self.valve = 1.0     # apertura, de 0 a 1
        self.leak_node = None
        self.leak_size = 0.0
        self.leak_flow = 0.0
        self.time = 0.0
        self._settle()

    def node(self, km):
        return min(max(round(km * 1000 / self.dx), 0), self.n)

    def _settle(self):
        """Arranca en régimen, al caudal nominal: de ahí sale cuánto deja pasar la válvula."""
        q = line.NOMINAL_FLOW
        start = self.z[0] + SUCTION + PUMP_HEAD - PUMP_SLOPE * q * q
        self.h = [start - self.r * q * q * i for i in range(self.n + 1)]
        self.q = [q] * (self.n + 1)
        self.valve_size = q / sqrt(self.h[-1] - self.z[-1] - TANK)
        self._before_leak = q

    def open_leak(self, km, millimeters):
        k = self.leak_node = min(max(self.node(km), 1), self.n - 1)
        self.leak_size = line.orifice(millimeters)
        self.leak_flow = self.leak_size * sqrt(max(self.h[k] - self.z[k], 0))
        self._before_leak = self.q[k]

    def close_leak(self):
        self.leak_node = None
        self.leak_size = self.leak_flow = 0.0

    def step(self):
        """Avanza `dt`: lo que tarda la onda en ir de un nodo al siguiente."""
        b, r, h, q = self.b, self.r, self.h, self.q
        forward = [hi + qi * (b - r * abs(qi)) for hi, qi in zip(h, q)]
        backward = [hi - qi * (b - r * abs(qi)) for hi, qi in zip(h, q)]
        k = self.leak_node
        if k is not None:  # antes de la fuga pasa más caudal que después
            backward[k] = h[k] - self._before_leak * (b - r * abs(self._before_leak))

        first = self._pump(backward[1])
        last = self._valve(forward[-2])
        # Sin presión no hay columna de líquido: ahí el modelo se detiene en cero en vez de dar negativo
        middle = (max((f + c) / 2, z) for f, c, z in zip(forward, backward[2:], self.z[1:]))
        self.h = [first[0], *middle, last[0]]
        self.q = [first[1], *[(f - c) / (2 * b) for f, c in zip(forward, backward[2:])], last[1]]
        if k is not None:
            self._leak(k, forward[k - 1], backward[k + 1])
        self.time += self.dt

    def _pump(self, c):
        """La bomba empuja según su curva. Si no alcanza, la válvula de retención cierra."""
        available = self.z[0] + SUCTION + PUMP_HEAD * self.pump ** 2 - c
        if available <= 0:
            return c, 0.0
        q = (sqrt(self.b ** 2 + 4 * PUMP_SLOPE * available) - self.b) / (2 * PUMP_SLOPE)
        return c + self.b * q, q

    def _valve(self, f):
        """La válvula de la terminal descarga en el tanque."""
        floor = self.z[-1] + TANK
        size = self.b * self.valve_size * self.valve
        if f <= floor or size == 0:
            return f, 0.0
        root = (sqrt(size ** 2 + 4 * (f - floor)) - size) / 2
        return floor + root ** 2, self.valve_size * self.valve * root

    def _leak(self, k, f, c):
        """El agujero pierde según la presión que haya en ese punto."""
        size = self.b * self.leak_size
        push = max(f + c - 2 * self.z[k], 0)
        root = (sqrt(size ** 2 + 8 * push) - size) / 4
        self.h[k] = self.z[k] + root ** 2
        self.leak_flow = self.leak_size * root
        self._before_leak = (f - self.h[k]) / self.b
        self.q[k] = (self.h[k] - c) / self.b

    @property
    def leak_km(self):
        """Dónde quedó: el agujero va en el nodo más cercano."""
        return self.leak_node * self.dx / 1000

    def pressure(self, km):
        """En bar."""
        i = self.node(km)
        return (self.h[i] - self.z[i]) / line.HEAD_PER_BAR

    def flow(self, km):
        """En m3/h."""
        return self.q[self.node(km)] * 3600
