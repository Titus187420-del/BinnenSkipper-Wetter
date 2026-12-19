#!/usr/bin/env python3
"""UV-Index-Vorhersage von TEMIS (KNMI/ESA) fuer EINEN See -> uv-temis.json.

Quelle: Weltdatei uvief_fc.nc (netCDF4, ~28 MB, taeglich neu, 9 Vorhersagetage),
Gruppe PRODUCT, Variable uvi_clear = UV-Index bei WOLKENLOSEM Himmel (Tageshoechst-
wert mittags), Raster 0,25 Grad. Die naechste Zelle zum Seepunkt wird genommen.

Pflicht-Quellenangabe (steht in der Datei und in der App):
  "Copyright (c) KNMI/ESA; https://www.temis.nl/"
Hinweis, den die App zeigt: gilt bei wolkenlosem Himmel; Wolken senken den Wert.

Laeuft NUR fuer Seen, die das wollen (Matrix-Feld uv: temis in wetter.yml).
Aufruf wie build_weather.py ueber Umgebungsvariablen:
  LAKE_LAT, LAKE_LON   Seepunkt                                   [Pflicht]
  WEATHER_OUT_DIR      Ausgabeordner                              [Standard dist]
  UV_NC_DATEI          lokale Kopie der .nc statt Download (Test) [optional]
Fehlende/maskierte Werte werden null. Bei Fehler: Rueckgabe 1, KEINE Datei
schreiben -- die alte Datei auf dem Server bleibt, die App behandelt Alter selbst.
"""
from __future__ import annotations
import datetime as dt
import json
import logging
import os
import sys
import tempfile
import time
import urllib.request

URL = "https://d1qb6yzwaaq4he.cloudfront.net/uvradiation/UVI/uvief_fc.nc"
QUELLE = "Copyright © KNMI/ESA; https://www.temis.nl/"
log = logging.getLogger("uv-temis")


def herunterladen(ziel: str) -> None:
    letzter = None
    for versuch, warten in enumerate((0, 20, 60), 1):
        time.sleep(warten)
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "BinnenSkipper-Wetter/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r, open(ziel, "wb") as f:
                while True:
                    block = r.read(1 << 20)
                    if not block:
                        break
                    f.write(block)
            return
        except Exception as e:  # noqa: BLE001
            letzter = e
            log.warning("Download Versuch %d fehlgeschlagen: %s", versuch, e)
    raise RuntimeError(f"Download fehlgeschlagen: {letzter}")


def baue(nc_pfad: str, lat: float, lon: float) -> dict:
    import netCDF4  # erst hier, damit --help ohne Paket geht
    import numpy as np

    with netCDF4.Dataset(nc_pfad) as d:
        g = d["PRODUCT"]
        lats = np.asarray(g["latitude"][:], dtype=float)
        lons = np.asarray(g["longitude"][:], dtype=float)
        i = int(np.abs(lats - lat).argmin())
        j = int(np.abs(lons - lon).argmin())
        daten = [str(s) for s in g["date_string"][:]]
        werte = g["uvi_clear"][:, i, j]
        tage = []
        for k, ds in enumerate(daten):
            datum = f"{ds[0:4]}-{ds[4:6]}-{ds[6:8]}"
            v = werte[k]
            if np.ma.is_masked(v) or not np.isfinite(float(v)):
                uv = None
            else:
                uv = round(float(v), 1)
            tage.append({"datum": datum, "uv": uv})
        return {
            "quelle": QUELLE,
            "hinweis": "UV-Index bei wolkenlosem Himmel (Tageshoechstwert); Wolken senken ihn.",
            "zelle": {"lat": round(float(lats[i]), 3), "lon": round(float(lons[j]), 3)},
            "erzeugt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tage": tage,
        }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        lat = float(os.environ["LAKE_LAT"])
        lon = float(os.environ["LAKE_LON"])
    except (KeyError, ValueError):
        log.error("LAKE_LAT / LAKE_LON fehlen oder sind keine Zahlen")
        return 1
    out_dir = os.environ.get("WEATHER_OUT_DIR", "dist")
    nc = os.environ.get("UV_NC_DATEI")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            if not nc:
                nc = os.path.join(tmp, "uvief_fc.nc")
                herunterladen(nc)
            doc = baue(nc, lat, lon)
    except Exception as e:  # noqa: BLE001
        log.error("UV-Datei nicht gebaut: %s", e)
        return 1
    if not any(t["uv"] is not None for t in doc["tage"]):
        log.error("Kein einziger UV-Wert an der Zelle -- Datei wird nicht geschrieben")
        return 1
    os.makedirs(out_dir, exist_ok=True)
    pfad = os.path.join(out_dir, "uv-temis.json")
    tmp_pfad = pfad + ".tmp"
    with open(tmp_pfad, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp_pfad, pfad)
    log.info("geschrieben: %s (Zelle %s)", pfad, doc["zelle"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
