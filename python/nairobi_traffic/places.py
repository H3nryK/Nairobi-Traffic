"""Where people live and work: the city centre and the estates."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[2] / "data"   # downloads and generated files live here

CENTRE = (36.822, -1.286)   # longitude, latitude
TOWN_KM = 2                 # "in town" = this close to the centre
ESTATE_KM = 1.5


@dataclass(frozen=True)
class Estate:
    """Numbers from the 2019 census (KNBS volumes II and IV)."""
    lon: float
    lat: float
    people: int
    households: int
    cars: float   # households x share that own a car. The share is only known per sub-county.

    @property
    def people_without_car(self):
        return self.people * (1 - self.cars / self.households)


ESTATES = {
    "Umoja": Estate(36.890, -1.284, 140_216, 43_458, 43_458 * 0.115),
    # Kayole and Kayole North are in different sub-counties
    "Kayole": Estate(36.911, -1.273, 189_189, 63_856, 40_194 * 0.115 + 23_662 * 0.106),
    "Kasarani": Estate(36.918, -1.228, 198_918, 66_607, 66_607 * 0.119),   # with Mwiki
    "Kibera": Estate(36.775, -1.306, 120_057, 39_593, 39_593 * 0.094),
}


def find_place(text):
    """Where is "Umoja", "Town" or "36.89,-1.284"? Gives (longitude, latitude)."""
    places = {name.lower(): (estate.lon, estate.lat) for name, estate in ESTATES.items()} | {"town": CENTRE}
    if text.lower() in places:
        return places[text.lower()]
    try:
        lon, lat = map(float, text.split(","))
        return lon, lat
    except ValueError:
        raise ValueError(f"Where is {text!r}? Use Town, {', '.join(ESTATES)} or longitude,latitude") from None


def km_between(lon1, lat1, lon2, lat2):
    """Straight-line distance. Good enough this close to the equator."""
    return np.hypot((lon1 - lon2) * 111.3, (lat1 - lat2) * 110.6)
