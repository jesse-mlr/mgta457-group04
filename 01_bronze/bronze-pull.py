#!/usr/bin/env python3
"""Download the data for the Chicago rideshare-fee project as CSV files.

Path B: the course Databricks workspace can't reach the City of Chicago portal,
so this runs on a laptop and the CSVs are uploaded to /Volumes/group_04/bronze/raw/.

Run from a working folder outside the repository (it writes data/ into the current folder).
Keep both keys in environment variables, never in this file:
    export CHICAGO_APP_TOKEN=...       # strongly recommended (the portal throttles without it)
    export CENSUS_API_KEY=...          # optional; without it the Census file is skipped
    python3 bronze-pull.py               # core data, about 30 to 90 minutes
    python3 bronze-pull.py --with-prev   # also the year-earlier winter (slower); the project uses this
    python3 bronze-pull.py --test        # one day per job, into data_test/

Safe to stop (Ctrl+C) and re-run: days already saved are skipped, failed days are retried.
Upload the files in data/combined/ to Databricks. Everything else is working files.
Uses only the Python standard library.
"""
import argparse
import csv
import io
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PORTAL = "https://data.cityofchicago.org/resource"
RIDES_2025 = "6dvr-xwnh"  # Transportation Network Providers - Trips (2025-)
RIDES_2023 = "n26f-ihde"  # Transportation Network Providers - Trips (2023-2024), very slow
TAXI = "ajtu-isnz"        # Taxi Trips (2024-), slow
AREAS = "igwz-8jzy"       # Boundaries - Community Areas
OHARE = "USW00094846"     # NOAA station: Chicago O'Hare

PAGE = 50_000             # rows per request when a result has to be paged
BACKOFF = [10, 30, 60, 120]

# ---------- what each daily job asks the portal ----------

RIDE_AGG_SELECT = (
    "date_trunc_ymd(trip_start_timestamp) as trip_date, "
    "date_extract_hh(trip_start_timestamp) as trip_hour, "
    "pickup_community_area, dropoff_community_area, shared_trip_authorized, "
    "count(*) as trips, avg(fare) as avg_fare, avg(trip_miles) as avg_miles"
)
RIDE_AGG_GROUP = "trip_date, trip_hour, pickup_community_area, dropoff_community_area, shared_trip_authorized"

TAXI_AGG_SELECT = (
    "date_trunc_ymd(trip_start_timestamp) as trip_date, "
    "date_extract_hh(trip_start_timestamp) as trip_hour, "
    "pickup_community_area, dropoff_community_area, "
    "count(*) as trips, avg(fare) as avg_fare, avg(trip_miles) as avg_miles"
)
TAXI_AGG_GROUP = "trip_date, trip_hour, pickup_community_area, dropoff_community_area"

# Version 2 summaries (added November 29): the same rows, plus duration, price, tip, extra charges
# and a count of short trips, so averages stay exact and "did short trips change?" can be answered.
# Short = more than 0 and under 2 miles (taxis often record 0 miles, which is a data error, not a short trip).
_V2_COMMON = (
    "count(*) as trips, avg(fare) as avg_fare, avg(trip_miles) as avg_miles, "
    "avg(trip_seconds) as avg_seconds, avg(trip_total) as avg_total, "
    "sum(case(trip_miles > 0 and trip_miles < 2, 1, true, 0)) as short_trips"
)
RIDE_V2_SELECT = (
    "date_trunc_ymd(trip_start_timestamp) as trip_date, "
    "date_extract_hh(trip_start_timestamp) as trip_hour, "
    "pickup_community_area, dropoff_community_area, shared_trip_authorized, "
    + _V2_COMMON + ", avg(tip) as avg_tip, avg(additional_charges) as avg_extra"
)
TAXI_V2_SELECT = (
    "date_trunc_ymd(trip_start_timestamp) as trip_date, "
    "date_extract_hh(trip_start_timestamp) as trip_hour, "
    "pickup_community_area, dropoff_community_area, "
    + _V2_COMMON + ", avg(tips) as avg_tip, avg(extras) as avg_extra, avg(tolls) as avg_tolls"
)

# Same-area single rides during charged hours (6am to 10pm), counted by extra-charge value.
# A community area is inside the new zone if its common value jumps from 1.23 to 2.73 after January 8, 2026.
FEE_SELECT = "date_trunc_ymd(trip_start_timestamp) as trip_date, pickup_community_area, additional_charges, count(*) as trips"
FEE_WHERE = ("pickup_community_area = dropoff_community_area and shared_trip_authorized = false "
             "and date_extract_hh(trip_start_timestamp) between 6 and 21")
FEE_GROUP = "trip_date, pickup_community_area, additional_charges"

# Which census tracts sit in which community area, read from the trips themselves (for joining Census income).
XWALK_SELECT = "pickup_census_tract, pickup_community_area, count(*) as trips"
XWALK_WHERE = "pickup_census_tract is not null"
XWALK_GROUP = "pickup_census_tract, pickup_community_area"


@dataclass
class Job:
    name: str
    start: date
    end: date               # inclusive
    select: str = ""        # empty = all columns (raw rows)
    where: str = ""
    group: str = ""
    order: str = ""         # needed for paging raw rows
    timeout: int = 180
    prev: bool = False      # part of --with-prev
    dataset_for_day: object = None

    def dataset(self, d):
        return self.dataset_for_day(d)

    def days(self):
        d = self.start
        while d <= self.end:
            yield d
            d += timedelta(days=1)


def rides_dataset(d):
    return RIDES_2023 if d.year <= 2024 else RIDES_2025


JOBS = [
    Job("fee_check", date(2025, 12, 25), date(2026, 1, 21), FEE_SELECT, FEE_WHERE, FEE_GROUP,
        timeout=180, dataset_for_day=rides_dataset),
    Job("rideshare_agg", date(2025, 12, 1), date(2026, 2, 28), RIDE_AGG_SELECT, "", RIDE_AGG_GROUP,
        timeout=240, dataset_for_day=rides_dataset),
    Job("raw_trips", date(2026, 1, 5), date(2026, 1, 11), order="trip_start_timestamp, trip_id",
        timeout=240, dataset_for_day=rides_dataset),
    Job("tract_xwalk", date(2026, 1, 12), date(2026, 1, 18), XWALK_SELECT, XWALK_WHERE, XWALK_GROUP,
        timeout=180, dataset_for_day=rides_dataset),
    Job("taxi_agg", date(2025, 12, 1), date(2026, 2, 28), TAXI_AGG_SELECT, "", TAXI_AGG_GROUP,
        timeout=480, dataset_for_day=lambda d: TAXI),
    # Version 2 of the two summaries (more columns). Same days; the v1 files above are kept untouched.
    Job("rideshare_agg_v2", date(2025, 12, 1), date(2026, 2, 28), RIDE_V2_SELECT, "", RIDE_AGG_GROUP,
        timeout=300, dataset_for_day=rides_dataset),
    Job("taxi_agg_v2", date(2025, 12, 1), date(2026, 2, 28), TAXI_V2_SELECT, "", TAXI_AGG_GROUP,
        timeout=480, dataset_for_day=lambda d: TAXI),
    # Year-earlier winter, version 2 columns. December 2024 lives in the slow 2023-2024 dataset.
    Job("rideshare_agg_v2_prev", date(2024, 12, 1), date(2025, 2, 28), RIDE_V2_SELECT, "", RIDE_AGG_GROUP,
        timeout=600, prev=True, dataset_for_day=rides_dataset),
    Job("taxi_agg_v2_prev", date(2024, 12, 1), date(2025, 2, 28), TAXI_V2_SELECT, "", TAXI_AGG_GROUP,
        timeout=480, prev=True, dataset_for_day=lambda d: TAXI),
]

STATIC = ["community_areas", "weather", "census"]

# ---------- plumbing ----------

_lock = threading.Lock()


def _ssl_context():
    """Default certificates plus any extra bundle on this Mac.

    Some Python installs (for example ones made by uv) lack the GlobalSign root the
    city portal uses; Homebrew's bundle or certifi has it.
    """
    ctx = ssl.create_default_context()
    candidates = [os.environ.get("SSL_CERT_FILE"),
                  "/opt/homebrew/etc/ca-certificates/cert.pem", "/opt/homebrew/etc/openssl@3/cert.pem",
                  "/usr/local/etc/ca-certificates/cert.pem", "/usr/local/etc/openssl@3/cert.pem"]
    try:
        import certifi
        candidates.append(certifi.where())
    except ImportError:
        pass
    for c in candidates:
        if c and os.path.exists(c):
            try:
                ctx.load_verify_locations(c)
            except (OSError, ssl.SSLError):
                pass
    return ctx


SSL_CTX = _ssl_context()


def log(msg):
    with _lock:
        print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def fetch(url, timeout, token=None):
    headers = {"User-Agent": "chicago-fee-class-project/1.0"}
    if token:
        headers["X-App-Token"] = token
    last = None
    for i, wait in enumerate(BACKOFF):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            body = e.read()[:300].decode("utf-8", "replace")
            last = f"HTTP {e.code}: {body}"
            if e.code in (400, 401, 403, 404):  # a bad request won't fix itself
                break
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                raise RuntimeError("this Python can't verify the site's certificate. "
                                   "Run the script with /usr/bin/python3 instead.") from None
            last = f"URLError: {e.reason}"
        except Exception as e:  # timeouts, dropped connections
            last = f"{type(e).__name__}: {e}"
        if i < len(BACKOFF) - 1:
            time.sleep(wait)
    raise RuntimeError(last)


def soda_url(dataset, params):
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="$")
    return f"{PORTAL}/{dataset}.csv?{q}"


def day_where(d, extra):
    w = (f"trip_start_timestamp >= '{d.isoformat()}T00:00:00' "
         f"and trip_start_timestamp < '{(d + timedelta(days=1)).isoformat()}T00:00:00'")
    return f"{w} and {extra}" if extra else w


def count_rows(text):
    return max(sum(1 for _ in csv.reader(io.StringIO(text))) - 1, 0)


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def record(out, job, day, path, rows, seconds, source):
    man = out / "_manifest.csv"
    with _lock:
        new = not man.exists()
        with man.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["job", "day", "file", "rows", "seconds", "source", "pulled_at_utc"])
            w.writerow([job, day, str(path.relative_to(out)), rows, round(seconds, 1), source,
                        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")])

# ---------- daily jobs ----------


def pull_day(job, d, out, token):
    path = out / job.name / f"{d.isoformat()}.csv"
    if path.exists():
        return job.name, d, "skip", count_rows(path.read_text(encoding="utf-8"))
    ds = job.dataset(d)
    t0 = time.time()
    base = {"$where": day_where(d, job.where)}
    if job.select:
        base["$select"] = job.select
    if job.group:
        base["$group"] = job.group

    pages, offset = [], 0
    order = job.order
    while True:
        params = dict(base, **{"$limit": PAGE, "$offset": offset})
        if order:
            params["$order"] = order
        text = fetch(soda_url(ds, params), job.timeout, token)
        n = count_rows(text)
        if not order and n >= PAGE and offset == 0:
            # Too big for one page: start over with a stable sort so pages don't overlap.
            order = job.group or "trip_start_timestamp"
            continue
        pages.append(text if not pages else text.split("\n", 1)[1] if "\n" in text else "")
        if n < PAGE:
            break
        offset += PAGE

    body = "".join(p if p.endswith("\n") or not p else p + "\n" for p in pages)
    rows = count_rows(body)
    write_atomic(path, body)
    record(out, job.name, d.isoformat(), path, rows, time.time() - t0, f"{PORTAL}/{ds}")
    return job.name, d, "ok", rows

# ---------- one-off files ----------


def pull_static(name, out, token, census_key):
    combined = out / "combined"
    t0 = time.time()
    if name == "community_areas":
        csv_path = combined / "community_areas.csv"
        if not csv_path.exists():
            text = fetch(soda_url(AREAS, {"$select": "area_numbe, community", "$limit": 100}), 120, token)
            write_atomic(csv_path, text)
            record(out, name, "", csv_path, count_rows(text), time.time() - t0, f"{PORTAL}/{AREAS}")
        geo = out / "tableau" / "community_areas.geojson"
        if not geo.exists():
            text = fetch(f"{PORTAL}/{AREAS}.geojson?%24limit=100", 120, token)
            write_atomic(geo, text)
        return f"{count_rows(csv_path.read_text())} areas (+ map file for Tableau)"

    if name == "weather":
        path = combined / "weather_ohare.csv"
        if not path.exists():
            url = ("https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries"
                   f"&stations={OHARE}&startDate=2024-11-01&endDate=2026-03-31"
                   "&dataTypes=TMAX,TMIN,PRCP,SNOW,SNWD&units=standard&format=csv")
            text = fetch(url, 120)
            write_atomic(path, text)
            record(out, name, "", path, count_rows(text), time.time() - t0, "NOAA NCEI daily-summaries")
        return f"{count_rows(path.read_text())} days"

    if name == "census":
        path = combined / "acs_tracts.csv"
        if path.exists():
            return f"{count_rows(path.read_text())} tracts"
        if not census_key:
            return "SKIPPED: set CENSUS_API_KEY (free at api.census.gov/data/key_signup.html) and re-run"
        last = None
        for year in (2024, 2023):  # newest 5-year release first
            url = (f"https://api.census.gov/data/{year}/acs/acs5?get=NAME,B19013_001E,B01003_001E"
                   f"&for=tract:*&in=state:17%20county:031&key={census_key}")
            try:
                text = fetch(url, 120)
                if text.lstrip().startswith("<"):  # Census answers a bad or unactivated key with an HTML page
                    raise RuntimeError("Census rejected the key. Click the activation link in the email, "
                                       "then check the key has no spaces or extra quotes")
                rows = json.loads(text)
            except Exception as e:
                last = e
                continue
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(rows[0] + ["acs_year"])
            for r in rows[1:]:
                w.writerow(r + [year])
            write_atomic(path, buf.getvalue())
            record(out, name, "", path, len(rows) - 1, time.time() - t0, f"Census ACS {year} 5-year")
            return f"{len(rows) - 1} tracts (ACS {year})"
        raise RuntimeError(last)

# ---------- combine day files into one upload file per job ----------


def combine(job, out):
    day_files = [out / job.name / f"{d.isoformat()}.csv" for d in job.days()]
    missing = [p.stem for p in day_files if not p.exists()]
    if missing:
        return f"not combined, {len(missing)} day(s) missing"
    target = out / "combined" / f"{job.name}.csv"
    if target.exists() and target.stat().st_mtime >= max(p.stat().st_mtime for p in day_files):
        return "combined (up to date)"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    header = None
    with tmp.open("w", encoding="utf-8") as f:
        for p in day_files:
            with p.open(encoding="utf-8") as src:
                first = src.readline()
                if header is None:
                    header = first
                    f.write(first)
                elif first != header:
                    raise RuntimeError(f"{p.name} has different columns from the first day")
                for line in src:
                    f.write(line)
    tmp.replace(target)
    return "combined"

# ---------- main ----------


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--with-prev", action="store_true", help="also pull the year-earlier winter (slow)")
    ap.add_argument("--only", help="comma-separated job names, e.g. fee_check,weather")
    ap.add_argument("--test", action="store_true", help="one day per job, saved to data_test/")
    ap.add_argument("--workers", type=int, default=3, help="requests at once (default 3; be polite)")
    ap.add_argument("--out", help="output folder (default: bi-project/data or data_test)")
    args = ap.parse_args()

    project = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else project / ("data_test" if args.test else "data")
    token = os.environ.get("CHICAGO_APP_TOKEN")
    census_key = os.environ.get("CENSUS_API_KEY")
    if not token:
        log("WARNING: CHICAGO_APP_TOKEN is not set. The portal will be slower and may refuse requests.")

    only = set(args.only.split(",")) if args.only else None
    jobs = [j for j in JOBS if (args.with_prev or not j.prev) and (not only or j.name in only)]
    static = [s for s in STATIC if not only or s in only]
    if only:
        unknown = only - {j.name for j in JOBS} - set(STATIC)
        if unknown:
            sys.exit(f"Unknown job(s): {', '.join(sorted(unknown))}")
    log(f"Saving to {out}")

    for name in static:
        try:
            log(f"{name}: {pull_static(name, out, token, census_key)}")
        except Exception as e:
            log(f"{name}: FAILED: {e}")

    tasks = [(j, d) for j in jobs for d in (list(j.days())[:1] if args.test else j.days())]
    results = {j.name: {"ok": 0, "rows": 0, "failed": []} for j in jobs}
    log(f"{len(tasks)} day-requests across {len(jobs)} jobs, {args.workers} at a time")
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(pull_day, j, d, out, token): (j, d) for j, d in tasks}
        for fut in as_completed(futures):
            j, d = futures[fut]
            done += 1
            try:
                _, _, status, rows = fut.result()
                results[j.name]["ok"] += 1
                results[j.name]["rows"] += rows
                if status == "ok":
                    log(f"[{done}/{len(tasks)}] {j.name} {d}: {rows:,} rows")
            except Exception as e:
                results[j.name]["failed"].append(d.isoformat())
                log(f"[{done}/{len(tasks)}] {j.name} {d}: FAILED: {e}")

    print("\nSummary")
    print(f"{'job':<20}{'days':>10}{'rows':>14}  status")
    for j in jobs:
        r = results[j.name]
        total = 1 if args.test else sum(1 for _ in j.days())
        status = "not combined in test mode" if args.test else combine(j, out)
        print(f"{j.name:<20}{r['ok']:>4}/{total:<5}{r['rows']:>14,}  {status}")
        if r["failed"]:
            print(f"{'':<20}failed days: {', '.join(sorted(r['failed']))}  (re-run to retry)")
    print(f"\nUpload everything in {out / 'combined'} to /Volumes/group_04/bronze/raw/")
    incomplete = any(results[j.name]["failed"] for j in jobs) or (
        not args.test and any(not (out / "combined" / f"{j.name}.csv").exists() for j in jobs))
    sys.exit(1 if incomplete else 0)  # lets overnight.sh know whether to retry


if __name__ == "__main__":
    main()
