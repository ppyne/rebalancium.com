import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from scripts import fetch_prices as f


def fixture(pair, interval, missing=(), duplicate=False):
    start = f.epoch_month(pair)
    end = f.epoch_month(f.next_month(*pair))
    factor = 1_000_000 if pair[0] >= 2025 else 1000
    rows = []
    for i, t in enumerate(range(start, end, f.INTERVALS[interval])):
        if i not in missing:
            row = f"{t*factor},100,110,90,105.25,1,0,0,0,0,0,0\n"
            rows.append(row)
            if duplicate and i == 0:
                rows.append(row)
    buf = io.BytesIO()
    name = f"BTCUSDC-{interval}-{f.month_name(pair)}.csv"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, "".join(rows))
    return buf.getvalue()


class FetchTests(unittest.TestCase):
    def test_two_months_and_cache(self):
        old = fixture((2024, 12), "1d")
        new = fixture((2025, 1), "1d")
        def fake(url):
            raw = old if "2024-12" in url else new
            return hashlib.sha256(raw).hexdigest().encode() if url.endswith(".CHECKSUM") else raw
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            out = root / "prices.csv"
            with patch.object(f, "fetch", side_effect=fake) as mock:
                self.assertEqual(f.build_csv("BTCUSDC", "1d", (2024,12), (2025,1), root/"cache", out), (62,0))
                self.assertEqual(mock.call_count, 4)
                self.assertEqual(f.build_csv("BTCUSDC", "1d", (2024,12), (2025,1), root/"cache", out), (62,0))
                self.assertEqual(mock.call_count, 4)
            lines = out.read_text().splitlines()
            self.assertEqual(lines[1], "2024-12-02T00:00:00Z,105.25")
            self.assertEqual(lines[-1], "2025-02-01T00:00:00Z,105.25")

    def test_gap_and_atomic_output(self):
        raw = fixture((2025,1), "1d", missing=(0, 5, 30))
        with tempfile.TemporaryDirectory() as d, patch.object(f, "verified_archive", return_value=raw):
            root = Path(d)
            out = root/"prices.csv"
            out.write_text("original")
            with self.assertRaisesRegex(ValueError, "Missing"):
                f.build_csv("BTCUSDC", "1d", (2025,1), (2025,1), root, out)
            self.assertEqual(out.read_text(), "original")
            self.assertEqual(f.build_csv("BTCUSDC", "1d", (2025,1), (2025,1), root, out, True), (28,3))

    def test_duplicate(self):
        raw = fixture((2025,1), "1d", duplicate=True)
        with tempfile.TemporaryDirectory() as d, patch.object(f, "verified_archive", return_value=raw):
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                f.build_csv("BTCUSDC", "1d", (2025,1), (2025,1), Path(d), Path(d)/"out.csv", True)

    def test_bad_checksum(self):
        with tempfile.TemporaryDirectory() as d, patch.object(f, "fetch", side_effect=[b"0"*64, b"wrong"]):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                f.verified_archive(Path(d), "BTCUSDC", "1d", (2025,1))
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
