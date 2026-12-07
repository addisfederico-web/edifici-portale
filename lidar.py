"""Altezze degli edifici dal LiDAR del Piano Straordinario di Telerilevamento Ambientale (PST) del Ministero
dell'Ambiente e della Sicurezza Energetica (MASE), rilievi 2008-2014 a 1 m (alcuni a 0,5 m), licenza CC BY 4.0.

I file si ottengono dal portale https://sim.mase.gov.it/pst/ (download banca dati PST): si chiede un insieme
di riquadri ("tavole" di 0,01 x 0,01 gradi del grigliato 1x1), il server prepara i file e ne restituisce i link.

Uso:
  python lidar.py prova                  scarica DSM e DTM di un riquadro di Roma e ne mostra il contenuto
  python lidar.py elenco                 elenco dei riquadri con rilievo -> lavoro/tavole_pst.csv
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
from urllib.parse import urlparse

import requests

PORTALE = "https://sim.mase.gov.it"
DOWNLOAD = f"{PORTALE}/core/api/esri/api/v1/downloads"
GRIGLIA = ("https://gis.platform.sim.mase.gov.it/portalgis/rest/services/Hosted/Grigliato_lidar/"
           "FeatureServer/2/query")
PRODOTTI = {"dsm": "dsm_first_1x1", "dtm": "dtm_1x1"}

s = requests.Session()
s.headers["User-Agent"] = "edifici-portale (GitHub Actions)"


def elenco(uscita="lavoro/tavole_pst.csv") -> list[dict]:
    """Tutti i riquadri del grigliato 1x1 con un rilievo (campo pst valorizzato)."""
    righe, offset = [], 0
    campi = "fid,tavola,regione,contratto,data,pst,risoluzion,x1,y1,x3,y3"
    while True:
        r = s.get(GRIGLIA, params={"where": "pst <> ' '", "outFields": campi, "returnGeometry": "false",
                                   "orderByFields": "fid", "resultOffset": offset, "resultRecordCount": 2000,
                                   "f": "json"}, timeout=120)
        j = r.json()
        f = [x["attributes"] for x in j.get("features", [])]
        righe += f
        if not j.get("exceededTransferLimit") and len(f) < 2000:
            break
        offset += len(f)
    os.makedirs(os.path.dirname(uscita), exist_ok=True)
    with open(uscita, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campi.split(","))
        w.writeheader()
        w.writerows(righe)
    print(f"{len(righe)} riquadri con rilievo LiDAR -> {uscita}")
    return righe


def richiedi(prodotto: str, tavole: list[dict]) -> str | None:
    """Chiede al portale i file di un prodotto per un gruppo di riquadri; restituisce l'id della sessione."""
    corpo = {"canale": "PST2", "prodotto": "LIDAR_2014", "layer": PRODOTTI[prodotto],
             "tileList": [{"fid": str(t["fid"]), "tavola": t["tavola"], "regione": t["regione"],
                           "contratto": str(t["contratto"])} for t in tavole],
             "metadataList": []}
    for tentativo in range(5):
        try:
            r = s.post(DOWNLOAD, json=corpo, timeout=120)
            j = r.json()
            if j.get("reason") == "OK" and j.get("idSessione"):
                return j["idSessione"]
            print(f"  richiesta {prodotto}: {r.status_code} {str(j)[:300]}")
        except (requests.RequestException, ValueError) as e:
            print(f"  richiesta {prodotto}: {e}")
        time.sleep(20 * (tentativo + 1))
    return None


def attendi(sessione: str, massimo=1800) -> list[str]:
    """Attende che i file della sessione siano pronti; restituisce i link (riportati sul dominio pubblico)."""
    inizio = time.time()
    while time.time() - inizio < massimo:
        try:
            j = s.get(f"{DOWNLOAD}/{sessione}", timeout=60).json()
        except (requests.RequestException, ValueError):
            j = {}
        if j.get("status") == "ready":
            return [f"{DOWNLOAD}{urlparse(u).path.split('/api/v1/downloads', 1)[1]}" for u in j.get("urls", [])]
        if j.get("status") == "error":
            print(f"  sessione {sessione}: errore {j.get('reason')}")
            return []
        time.sleep(10)
    print(f"  sessione {sessione}: non pronta dopo {massimo} s")
    return []


def scarica(url: str, cartella: str) -> str | None:
    os.makedirs(cartella, exist_ok=True)
    with s.get(url, stream=True, timeout=(30, 600)) as r:
        if r.status_code != 200:
            print(f"  {url}: HTTP {r.status_code}")
            return None
        cd = r.headers.get("content-disposition", "")
        nome = cd.split("filename=")[-1].strip('"; ') if "filename=" in cd else url.rsplit("/", 1)[-1]
        percorso = os.path.join(cartella, nome)
        with open(percorso, "wb") as f:
            for parte in r.iter_content(1 << 20):
                f.write(parte)
    s.post(url.rsplit("/file/", 1)[0] + "/ack", timeout=30)
    return percorso


def prova() -> int:
    roma = {"fid": 207862, "tavola": "D41881247_0101", "regione": "Lazio", "contratto": "140"}
    for prodotto in PRODOTTI:
        t0 = time.time()
        sid = richiedi(prodotto, [roma])
        print(f"{prodotto}: sessione {sid}")
        for u in attendi(sid) if sid else []:
            p = scarica(u, f"prova/{prodotto}")
            print(f"  {p}: {os.path.getsize(p) / 1e6:.1f} MB in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else "prova"
    sys.exit({"prova": prova, "elenco": lambda: (elenco(), 0)[1]}[comando]())
