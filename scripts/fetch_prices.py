#!/usr/bin/env python3
"""Download verified Binance spot candle archives into Rebalancium CSV files."""
import argparse
import calendar
import csv
import hashlib
import io
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

BASE = "https://data.binance.vision/data/spot/monthly/klines"
INTERVALS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


def month(value):
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value):
        raise argparse.ArgumentTypeError("Expected YYYY-MM")
    year, m = map(int, value.split("-"))
    if year < 2017 or year >= 9999:
        raise argparse.ArgumentTypeError("Year must be between 2017 and 9998")
    return year, m


def next_month(y, m):
    return (y + 1, 1) if m == 12 else (y, m + 1)


def month_name(pair):
    return f"{pair[0]:04d}-{pair[1]:02d}"


def months(start, end):
    while start <= end:
        yield start
        start = next_month(*start)


def epoch_month(pair):
    return calendar.timegm((*pair, 1, 0, 0, 0))


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Rebalancium/0.2.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def checksum(text):
    fields = text.decode("ascii").split()
    if not fields or not re.fullmatch(r"[0-9a-fA-F]{64}", fields[0]):
        raise ValueError("Invalid archive checksum")
    return fields[0].lower()


def verified_archive(path, symbol, interval, pair, refresh=False):
    date = month_name(pair)
    name = f"{symbol}-{interval}-{date}.zip"
    url = f"{BASE}/{symbol}/{interval}/{name}"
    archive = path / name
    sidecar = path / (name + ".CHECKSUM")
    if not refresh and archive.is_file() and sidecar.is_file():
        try:
            expected = checksum(sidecar.read_bytes())
            raw = archive.read_bytes()
            if hashlib.sha256(raw).hexdigest() == expected:
                return raw
        except (ValueError, UnicodeError):
            pass
        print(f"Invalid cached archive, downloading again: {name}", file=sys.stderr)
    print(f"Downloading {name}", file=sys.stderr)
    receipt = fetch(url + ".CHECKSUM")
    expected = checksum(receipt)
    raw = fetch(url)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {name}")
    path.mkdir(parents=True, exist_ok=True)
    atomic_bytes(archive, raw)
    atomic_bytes(sidecar, receipt)
    return raw


def atomic_bytes(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".partial-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def epoch_seconds(raw):
    value = int(raw)
    # Spot archives switched from milliseconds to microseconds in 2025.
    factor = 1_000_000 if value >= 100_000_000_000_000 else 1000
    seconds, remainder = divmod(value, factor)
    if remainder or seconds < 0:
        raise ValueError("Unexpected candle opening timestamp")
    return seconds


def candles(raw, expected_name, interval, pair):
    begin = epoch_month(pair)
    end = epoch_month(next_month(*pair))
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = [x for x in archive.namelist() if not x.endswith("/")]
        if members != [expected_name]:
            raise ValueError(f"Unexpected archive members: {members}")
        with archive.open(expected_name) as binary:
            with io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as stream:
                for line, row in enumerate(csv.reader(stream), 1):
                    if line == 1 and row and row[0].strip().lower() in {"open_time", "open time", "opentime"}:
                        continue
                    if not row:
                        continue
                    if len(row) != 12:
                        raise ValueError(f"Invalid candle at line {line}")
                    opening = epoch_seconds(row[0])
                    price = Decimal(row[4])
                    if not price.is_finite() or price <= 0:
                        raise ValueError(f"Invalid closing price at line {line}")
                    if opening < begin or opening >= end or (opening - begin) % interval:
                        raise ValueError(f"Out-of-range or misaligned candle at line {line}")
                    # The close becomes observable only at the end of the candle.
                    yield opening, format(price, "f")


def build_csv(symbol, interval, start, end, cache, output, allow_gaps=False, refresh=False):
    seconds = INTERVALS[interval]
    wanted = epoch_month(start)
    stop = epoch_month(next_month(*end))
    missing = count = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".partial-", dir=output.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["timestamp", "price"])
            for pair in months(start, end):
                name = f"{symbol}-{interval}-{month_name(pair)}.csv"
                raw = verified_archive(cache, symbol, interval, pair, refresh)
                for opening, price in candles(raw, name, seconds, pair):
                    if opening < wanted:
                        raise ValueError(f"Duplicate or out-of-order candle: {opening}")
                    if opening > wanted:
                        gap = (opening - wanted) // seconds
                        if not allow_gaps:
                            raise ValueError(f"Missing {gap} candle(s) before {opening}; use --allow-gaps to accept incomplete data")
                        missing += gap
                    close = datetime.fromtimestamp(opening + seconds, timezone.utc)
                    writer.writerow([close.strftime("%Y-%m-%dT%H:%M:%SZ"), price])
                    count += 1
                    wanted = opening + seconds
            if wanted < stop:
                gap = (stop - wanted) // seconds
                if not allow_gaps:
                    raise ValueError(f"Missing {gap} candle(s) at end of requested range")
                missing += gap
            if count < 2:
                raise ValueError("At least two candles are required")
        os.replace(tmp, output)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"Wrote {count} quotes to {output} ({missing} missing candles)", file=sys.stderr)
    return count, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, help="Spot trading pair, e.g. BTCUSDC")
    parser.add_argument("--interval", choices=INTERVALS, default="1h")
    parser.add_argument("--from", dest="start", type=month, required=True, help="First month (YYYY-MM)")
    parser.add_argument("--to", dest="end", type=month, required=True, help="Last month (YYYY-MM), inclusive")
    parser.add_argument("--cache", type=Path, default=Path(".cache/binance"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--allow-gaps", action="store_true", help="Accept missing candles; never fabricate prices")
    parser.add_argument("--refresh", action="store_true", help="Re-download even previously verified archives")
    args = parser.parse_args()
    args.symbol = args.symbol.upper()
    if not re.fullmatch(r"[A-Z0-9]{3,30}", args.symbol):
        parser.error("Invalid trading pair")
    if args.start > args.end:
        parser.error("--from must precede or equal --to")
    output = args.output or Path("data/downloads") / (
        f"{args.symbol}-{args.interval}-{month_name(args.start)}_{month_name(args.end)}.csv")
    try:
        build_csv(args.symbol, args.interval, args.start, args.end, args.cache,
                  output, args.allow_gaps, args.refresh)
    except (OSError, ValueError, ArithmeticError, zipfile.BadZipFile, RuntimeError) as error:
        print(f"Download failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
