"""Electricity systems covered by the platform and the cities that represent their weather."""

from dataclasses import dataclass
from typing import Literal
from zoneinfo import ZoneInfo

Service = Literal["Peninsula", "Baleares", "Canarias"]

MADRID = "Europe/Madrid"
CANARY = "Atlantic/Canary"


@dataclass(frozen=True, slots=True)
class City:
    """A weather point; ``weight`` is the resident population it stands for, in thousands."""

    key: str
    latitude: float
    longitude: float
    weight: float


@dataclass(frozen=True, slots=True)
class Zone:
    """One electricity system with its data-source codes, clock and calendar."""

    key: str
    name: str
    service: Service
    curve: str
    timezone: str
    cities: tuple[str, ...]
    regions: tuple[str, ...]

    @property
    def tz(self) -> ZoneInfo:
        """Return the local time zone of the system."""
        return ZoneInfo(self.timezone)


# Weights are the approximate 2024 populations (thousands) of the surrounding region.
_CITIES = (
    City("madrid", 40.4168, -3.7038, 9100),
    City("barcelona", 41.3874, 2.1686, 8000),
    City("valencia", 39.4699, -0.3763, 3300),
    City("alicante", 38.3452, -0.4810, 2000),
    City("sevilla", 37.3891, -5.9845, 5200),
    City("malaga", 36.7213, -4.4214, 3400),
    City("murcia", 37.9922, -1.1307, 1570),
    City("zaragoza", 41.6488, -0.8891, 1350),
    City("bilbao", 43.2630, -2.9350, 3550),
    City("valladolid", 41.6523, -4.7245, 2400),
    City("coruna", 43.3623, -8.4115, 2700),
    City("oviedo", 43.3619, -5.8494, 1010),
    City("palma", 39.5696, 2.6502, 960),
    City("ibiza", 38.9067, 1.4206, 170),
    City("mao", 39.8885, 4.2658, 100),
    City("las_palmas", 28.1235, -15.4363, 860),
    City("santa_cruz", 28.4636, -16.2518, 640),
    City("adeje", 28.1227, -16.7260, 320),
    City("arrecife", 28.9630, -13.5477, 163),
    City("puerto_rosario", 28.5004, -13.8627, 127),
    City("la_palma", 28.6835, -17.7642, 85),
    City("san_sebastian", 28.0916, -17.1133, 22),
    City("valverde", 27.8092, -17.9154, 12),
    City("ceuta", 35.8894, -5.3213, 83),
    City("melilla", 35.2923, -2.9381, 86),
)
CITIES: dict[str, City] = {city.key: city for city in _CITIES}

_MAINLAND = tuple(city.key for city in _CITIES[:12])
_BALEARIC = ("palma", "ibiza", "mao")
_CANARY = (
    "las_palmas",
    "santa_cruz",
    "adeje",
    "arrecife",
    "puerto_rosario",
    "la_palma",
    "san_sebastian",
    "valverde",
)
_MAINLAND_REGIONS = (
    "AN", "AR", "AS", "CB", "CL", "CM", "CT", "EX", "GA", "MC", "MD", "NC", "PV", "RI", "VC",
)  # fmt: skip


def _canary(key: str, name: str, curve: str, *cities: str) -> Zone:
    return Zone(key, name, "Canarias", curve, CANARY, cities, ("CN",))


_ZONES = (
    Zone(
        "national",
        "Spain",
        "Peninsula",
        "NACIONALAU",
        MADRID,
        (*_MAINLAND, *_BALEARIC, *_CANARY, "ceuta", "melilla"),
        (*_MAINLAND_REGIONS, "IB", "CN", "CE", "ML"),
    ),
    Zone("peninsula", "Peninsula", "Peninsula", "DEMANDAAU", MADRID, _MAINLAND, _MAINLAND_REGIONS),
    Zone("balearic", "Balearic Islands", "Baleares", "BALEARESAU", MADRID, _BALEARIC, ("IB",)),
    _canary("canary", "Canary Islands", "CANARIASAU", *_CANARY),
    _canary("gran_canaria", "Gran Canaria", "GCANARIAAU", "las_palmas"),
    _canary("tenerife", "Tenerife", "TENERIFEAU", "santa_cruz", "adeje"),
    _canary(
        "lanzarote_fuerteventura",
        "Lanzarote-Fuerteventura",
        "LZ_FVAU",
        "arrecife",
        "puerto_rosario",
    ),
    _canary("la_palma", "La Palma", "LA_PALMAAU", "la_palma"),
    _canary("la_gomera", "La Gomera", "LA_GOMERAAU", "san_sebastian"),
    _canary("el_hierro", "El Hierro", "EL_HIERROAU", "valverde"),
    Zone("ceuta", "Ceuta", "Peninsula", "CEUTAAU", MADRID, ("ceuta",), ("CE",)),
    Zone("melilla", "Melilla", "Peninsula", "MELILLAAU", MADRID, ("melilla",), ("ML",)),
)
ZONES: dict[str, Zone] = {zone.key: zone for zone in _ZONES}

# The grid operator publishes no forecast for the two cities in Africa.
OPERATOR_ZONES = tuple(key for key in ZONES if key not in {"ceuta", "melilla"})
