"""Reference values for demo data. City coordinates double as the mock geocoder."""

CITIES: dict[tuple[str, str], tuple[float, float]] = {
    ("Mumbai", "IN"): (19.076, 72.878),
    ("Pune", "IN"): (18.520, 73.857),
    ("Delhi", "IN"): (28.614, 77.209),
    ("Chennai", "IN"): (13.083, 80.271),
    ("Bengaluru", "IN"): (12.972, 77.595),
    ("Dubai", "AE"): (25.205, 55.271),
    ("Abu Dhabi", "AE"): (24.454, 54.377),
    ("Singapore", "SG"): (1.352, 103.820),
    ("Hamburg", "DE"): (53.551, 9.994),
    ("Frankfurt", "DE"): (50.110, 8.682),
    ("London", "GB"): (51.507, -0.128),
    ("Manchester", "GB"): (53.481, -2.243),
    ("New York", "US"): (40.713, -74.006),
    ("Chicago", "US"): (41.878, -87.630),
    ("Los Angeles", "US"): (34.052, -118.244),
}


def locate(city: str, country: str) -> tuple[float, float] | None:
    wanted = (city.strip().lower(), country.upper())
    return next((v for (c, k), v in CITIES.items() if (c.lower(), k) == wanted), None)


# name, code, modes, then services as (name, mode, service_level, transit_days)
CARRIERS = [
    (
        "Meridian Express",
        "MRD",
        ["parcel", "air"],
        [
            ("Priority Parcel", "parcel", "express", 3),
            ("Economy Parcel", "parcel", "standard", 6),
            ("Air Priority", "air", "express", 4),
        ],
    ),
    (
        "Northstar Road",
        "NSR",
        ["road", "parcel"],
        [("Full Truck", "road", "standard", 5), ("Ground Parcel", "parcel", "standard", 7)],
    ),
    (
        "Bluewater Lines",
        "BWL",
        ["ocean"],
        [
            ("Container Standard", "ocean", "standard", 24),
            ("Container Fast", "ocean", "express", 18),
        ],
    ),
    (
        "Skybridge Cargo",
        "SKB",
        ["air", "road"],
        [("Air Cargo", "air", "standard", 6), ("Road Feeder", "road", "express", 3)],
    ),
]

COMPANIES = [
    "Aster Components",
    "Banyan Textiles",
    "Cobalt Pharma",
    "Delta Agro",
    "Everline Retail",
    "Fjord Machinery",
    "Granite Tools",
    "Harbor Foods",
    "Indus Electronics",
    "Juniper Home",
]

GOODS = [
    "Valves",
    "Cotton garments",
    "Laboratory supplies",
    "Spices",
    "Pump assemblies",
    "Circuit boards",
    "Kitchenware",
    "Auto parts",
]

# Routes (country pairs) with invented demo rates. Most seeded shipments travel on them,
# and each mode mostly on one, so that there is enough history to compare services.
BUSY_ROUTES = [("IN", "AE"), ("DE", "GB"), ("IN", "SG"), ("IN", "US")]
MODE_ROUTE = dict(zip(("parcel", "road", "air", "ocean"), BUSY_ROUTES, strict=True))
# Invented USD per kg by mode, then how each service and route moves it.
MODE_RATE = {"parcel": "6.00", "road": "0.80", "air": "4.20", "ocean": "0.35"}
SERVICE_FACTOR = {
    "Priority Parcel": "1.30",
    "Economy Parcel": "0.90",
    "Ground Parcel": "0.85",
    "Full Truck": "0.95",
    "Road Feeder": "1.20",
    "Air Priority": "1.25",
    "Air Cargo": "1.00",
    "Container Standard": "1.00",
    "Container Fast": "1.25",
}
ROUTE_FACTOR = dict(zip(BUSY_ROUTES, ("1.00", "0.90", "1.15", "1.60"), strict=True))
# Extra share of deliveries that arrive late, so that carriers differ.
CARRIER_LATENESS = {"NSR": 0.25, "BWL": 0.10}
