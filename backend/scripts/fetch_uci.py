"""Download the public UCI 'Diabetes 130-US hospitals' dataset into backend/data.

Run:  python -m scripts.fetch_uci
Source: https://archive.ics.uci.edu/dataset/296 (CC BY 4.0). If your network blocks the download,
fetch the zip manually and extract diabetic_data.csv into backend/data/.
"""
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

from app.core.config import settings

URL = "https://archive.ics.uci.edu/static/public/296/diabetes+130-us+hospitals+for+years+1999-2008.zip"


def main():
    out = Path(settings.DATA_DIR)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "diabetic_data.csv").exists():
        print("diabetic_data.csv already present")
        return
    try:
        raw = urllib.request.urlopen(URL, timeout=120).read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            z.extractall(out)
    except Exception as e:  # noqa: BLE001
        print(f"Download failed ({e}). Download the zip manually from {URL} and extract it into {out}", file=sys.stderr)
        sys.exit(1)
    print("Downloaded UCI dataset to", out)


if __name__ == "__main__":
    main()
