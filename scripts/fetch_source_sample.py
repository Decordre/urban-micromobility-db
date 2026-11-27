"""
Download the public trip measurements used as templates for the synthetic
GSU campus dataset.

Source: City of Chicago, "E-Scooter Trips - 2020" (Socrata dataset 3rse-fbp6)
        https://data.cityofchicago.org/Transportation/E-Scooter-Trips-2020/3rse-fbp6

Selection rule (fully reproducible, no randomness):
  1. vendor IN ('lime', 'bird')             -> the two providers in our schema
  2. 300 <= trip_distance <= 2500 meters    -> plausible for a downtown campus ride
  3. 120 <= trip_duration <= 1800 seconds   -> 2 to 30 minutes
  4. ORDER BY trip_id, first FETCH_PER_VENDOR rows per vendor
  5. Local filter: average speed between 1.0 and 6.7 m/s (3.6-24 km/h),
     which drops GPS glitches and rides faster than the 24 km/h scooter cap.

Only trip_id, vendor, trip_distance (m) and trip_duration (s) are kept.
Chicago's start/end times are rounded to the hour and its locations are
community-area centroids, so neither is used: campus racks and timestamps
are simulated by generate_seed.py.

Usage (stdlib only):  python scripts/fetch_source_sample.py
Output:               data/source/chicago_escooter_2020_sample.csv
"""

import csv
import json
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://data.cityofchicago.org/resource/3rse-fbp6.json"
VENDORS = ["lime", "bird"]
FETCH_PER_VENDOR = 60
MIN_SPEED_MS, MAX_SPEED_MS = 1.0, 6.7

OUT = Path(__file__).resolve().parent.parent / "data" / "source" / "chicago_escooter_2020_sample.csv"


def fetch(vendor: str) -> list[dict]:
    params = {
        "$select": "trip_id,vendor,trip_distance,trip_duration",
        "$where": (
            f"vendor = '{vendor}' "
            "AND trip_distance between 300 and 2500 "
            "AND trip_duration between 120 and 1800"
        ),
        "$order": "trip_id",
        "$limit": str(FETCH_PER_VENDOR),
    }
    url = API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.load(resp)


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    kept_rows = []
    for vendor in VENDORS:
        rows = fetch(vendor)
        kept = 0
        for r in rows:
            meters = float(r["trip_distance"])
            seconds = int(float(r["trip_duration"]))
            speed = meters / seconds
            if not (MIN_SPEED_MS <= speed <= MAX_SPEED_MS):
                continue
            kept_rows.append({
                "source_trip_id": r["trip_id"],
                "vendor": vendor,
                "distance_m": int(meters),
                "duration_s": seconds,
            })
            kept += 1
        print(f"{vendor}: fetched {len(rows)}, kept {kept} after speed filter")

    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source_trip_id", "vendor", "distance_m", "duration_s"])
        w.writeheader()
        w.writerows(kept_rows)
    print(f"wrote {len(kept_rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
