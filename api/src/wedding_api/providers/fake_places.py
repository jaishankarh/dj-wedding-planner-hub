"""The fake place search's fixed list (Spec 6.1, #301): real public stations, airports and bus stands of
the seed cities, and invented hotels and venues (no real business is named). Pins are approximate.
The fake's place ref and Google place ID for a place is `fake:<slug>`."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FakePlace:
    slug: str
    name: str
    city: str
    state: str
    lat: float
    lng: float

    @property
    def secondary(self) -> str:
        return f"{self.city}, {self.state}"

    @property
    def address(self) -> str:
        return f"{self.name}, {self.city}, {self.state}, India"


def _p(slug, name, city, state, lat, lng):
    return FakePlace(slug, name, city, state, lat, lng)


PLACES: tuple[FakePlace, ...] = (
    # Chennai
    _p("maa", "Chennai International Airport (MAA)", "Chennai", "Tamil Nadu", 12.9941, 80.1709),
    _p("chennai-central", "Chennai Central", "Chennai", "Tamil Nadu", 13.0827, 80.2755),
    _p("chennai-egmore", "Chennai Egmore", "Chennai", "Tamil Nadu", 13.0732, 80.2609),
    _p("chennai-marina-residency", "Marina Bay Residency", "Chennai", "Tamil Nadu", 13.0500, 80.2824),
    # Puducherry
    _p("puducherry-station", "Puducherry Railway Station", "Puducherry", "Puducherry", 11.9340, 79.8300),
    _p("puducherry-bus-stand", "Puducherry New Bus Stand", "Puducherry", "Puducherry", 11.9534, 79.8040),
    _p("puducherry-promenade-hotel", "Promenade Heritage Hotel", "Puducherry", "Puducherry", 11.9345, 79.8365),
    _p("puducherry-ocean-hall", "Ocean Breeze Convention Hall", "Puducherry", "Puducherry", 11.9140, 79.8160),
    # Bengaluru
    _p("blr", "Kempegowda International Airport Bengaluru (BLR)", "Bengaluru", "Karnataka", 13.1986, 77.7066),
    _p("ksr-bengaluru", "KSR Bengaluru City Junction", "Bengaluru", "Karnataka", 12.9784, 77.5694),
    _p("yesvantpur", "Yesvantpur Junction", "Bengaluru", "Karnataka", 13.0233, 77.5517),
    _p("bengaluru-cantonment", "Bengaluru Cantonment Railway Station", "Bengaluru", "Karnataka", 12.9930, 77.5993),
    _p("bengaluru-gulmohar-hotel", "Gulmohar Grand Hotel", "Bengaluru", "Karnataka", 12.9698, 77.6000),
    _p("bengaluru-lalbagh-hall", "Lalbagh View Banquet Hall", "Bengaluru", "Karnataka", 12.9507, 77.5848),
    # The other seed Households' cities
    _p("mysuru-junction", "Mysuru Junction", "Mysuru", "Karnataka", 12.3123, 76.6481),
    _p("mysuru-airport", "Mysuru Airport (MYQ)", "Mysuru", "Karnataka", 12.2300, 76.6558),
    _p("hyderabad-airport", "Rajiv Gandhi International Airport (HYD)", "Hyderabad", "Telangana", 17.2403, 78.4294),
    _p("secunderabad", "Secunderabad Junction", "Hyderabad", "Telangana", 17.4339, 78.5016),
    _p("mumbai-airport", "Chhatrapati Shivaji Maharaj International Airport (BOM)", "Mumbai", "Maharashtra", 19.0896, 72.8656),
    _p("mumbai-csmt", "Chhatrapati Shivaji Maharaj Terminus (CSMT)", "Mumbai", "Maharashtra", 18.9398, 72.8355),
    _p("delhi-airport", "Indira Gandhi International Airport (DEL)", "Delhi", "Delhi", 28.5562, 77.1000),
    _p("new-delhi-station", "New Delhi Railway Station", "Delhi", "Delhi", 28.6430, 77.2197),
    _p("pune-airport", "Pune International Airport (PNQ)", "Pune", "Maharashtra", 18.5793, 73.9089),
    _p("pune-junction", "Pune Junction", "Pune", "Maharashtra", 18.5286, 73.8742),
    _p("kochi-airport", "Cochin International Airport (COK)", "Kochi", "Kerala", 10.1520, 76.4019),
    _p("ernakulam-junction", "Ernakulam Junction", "Kochi", "Kerala", 9.9690, 76.2899),
    _p("coimbatore-airport", "Coimbatore International Airport (CJB)", "Coimbatore", "Tamil Nadu", 11.0300, 77.0434),
    _p("coimbatore-junction", "Coimbatore Junction", "Coimbatore", "Tamil Nadu", 10.9977, 76.9663),
)
BY_REF = {f"fake:{place.slug}": place for place in PLACES}
