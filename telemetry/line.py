"""El ducto: traza, caño, fluido y estaciones. Es ficticio, con medidas de un oleoducto real de la zona."""
from bisect import bisect_right
from dataclasses import dataclass
from math import log10, pi, sqrt

G = 9.80665


@dataclass(frozen=True)
class Station:
    id: int
    name: str
    km: float
    flow_meter: bool = False


LENGTH_KM = 120.0

# Cota del terreno (progresiva en km, metros sobre el nivel del mar)
GROUND = (
    (0, 382), (6, 391), (13, 428), (19, 455), (26, 431), (33, 462), (41, 524), (47, 541), (54, 517),
    (61, 489), (67, 421), (72, 356), (78, 331), (84, 338), (91, 377), (98, 419), (105, 436), (112, 404), (120, 366),
)

STATIONS = (
    Station(1, 'Cabecera', 0.0, flow_meter=True),
    Station(2, 'El Bajo', 22.5),
    Station(3, 'Meseta', 47.0),
    Station(4, 'Cañadón', 72.0),
    Station(5, 'La Barda', 96.5),
    Station(6, 'Terminal', LENGTH_KM, flow_meter=True),
)

# Caño de 16 pulgadas en acero X52, con 6,35 mm de pared, y un crudo liviano
DIAMETER = 0.3937          # m, interior
AREA = pi * DIAMETER ** 2 / 4
ROUGHNESS = 0.045e-3       # m
DENSITY = 850.0            # kg/m3
VISCOSITY = 5e-6           # m2/s
WAVE_SPEED = 1150.0        # m/s: a lo que viaja un cambio de presión por el caño
NOMINAL_FLOW = 600 / 3600  # m3/s
MAOP = 80.0                # bar: presión máxima de operación (fórmula de Barlow, factor 0,72)

HEAD_PER_BAR = 1e5 / (DENSITY * G)  # metros de columna de crudo


def elevation(km):
    """Cota del terreno, suavizada entre los puntos relevados."""
    i = min(max(bisect_right(GROUND, (km, float('inf'))) - 1, 0), len(GROUND) - 2)
    (x0, z0), (x1, z1) = GROUND[i], GROUND[i + 1]
    t = min(max((km - x0) / (x1 - x0), 0), 1)
    return z0 + (z1 - z0) * t * t * (3 - 2 * t)


def friction_factor(flow):
    """Darcy, con la fórmula explícita de Swamee-Jain."""
    reynolds = flow / AREA * DIAMETER / VISCOSITY
    return 0.25 / log10(ROUGHNESS / (3.7 * DIAMETER) + 5.74 / reynolds ** 0.9) ** 2


def friction_loss(flow, meters):
    """Metros de columna que se pierden por rozamiento (Darcy-Weisbach)."""
    return friction_factor(NOMINAL_FLOW) * meters / DIAMETER * (flow / AREA) ** 2 / (2 * G)


def orifice(millimeters):
    """Un agujero de ese diámetro pierde `orifice(mm) * raíz(columna)` m3/s."""
    return 0.61 * pi * (millimeters / 1000) ** 2 / 4 * sqrt(2 * G)
