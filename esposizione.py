"""Esposizione e soleggiamento di un edificio, facciata per facciata e piano per piano.

Per ogni facciata (lato del poligono dell'edificio) e per ogni piano calcola, giorno tipo per giorno tipo
(il 15 di ogni mese, ogni 10 minuti):
  - se il sole è sopra l'orizzonte del terreno (montagne, colline) in quella direzione;
  - se batte sulla facciata (angolo tra sole e normale della facciata < 90°);
  - se non è coperto dagli edifici vicini (prismi 2,5D con quota della base e altezza).
Ne ricava le ore di sole diretto teoriche (cielo sempre sereno). Moltiplicate per la frazione di cielo sereno
del mese e dell'ora (clima-portale, ERA5) diventano ore di sole "reali" medie.

Le coordinate di lavoro sono metri in un piano locale centrato sull'edificio (x = est, y = nord).
Tutte le funzioni sono indipendenti dalla fonte dei dati: edifici, terreno e clima vengono passati come
argomenti.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.strtree import STRtree

R_TERRA = 6371000.0
ALTEZZA_PIANO = 3.0
SETTORI = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]


# ---------------------------------------------------------------- posizione del sole

def posizione_sole(t_utc, lat, lon):
    """(azimut, elevazione) in gradi; azimut da nord in senso orario. Algoritmo NOAA, errore < 0,1°."""
    g = 2 * math.pi / 365 * (t_utc.timetuple().tm_yday - 1 + (t_utc.hour - 12 + t_utc.minute / 60) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    tst = t_utc.hour * 60 + t_utc.minute + t_utc.second / 60 + eqt + 4 * lon
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cos_zen = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    elev = 90 - math.degrees(zen)
    if elev > -0.575:  # rifrazione atmosferica (formula di Bennett, approssimata)
        elev += 1.02 / math.tan(math.radians(elev + 10.3 / (elev + 5.11))) / 60
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(decl) * math.cos(la))) + 180
    return az % 360, elev


# ---------------------------------------------------------------- geometria locale

def proiezione_locale(lat0, lon0):
    """Funzione (lat, lon) -> (x, y) in metri attorno a (lat0, lon0); precisa entro pochi km."""
    k = math.cos(math.radians(lat0))

    def f(lat, lon):
        return (math.radians(lon - lon0) * R_TERRA * k, math.radians(lat - lat0) * R_TERRA)
    return f


@dataclass
class Edificio:
    poligono: Polygon          # coordinate locali in metri
    altezza: float             # metri dalla base alla gronda
    quota_base: float = 0.0    # metri sul livello del mare
    id: str = ""


@dataclass
class Facciata:
    indice: int
    a: tuple
    b: tuple
    lunghezza: float
    azimut_normale: float      # direzione verso cui guarda la facciata (gradi da nord)
    esposizione: str = field(init=False)

    def __post_init__(self):
        self.esposizione = SETTORI[int((self.azimut_normale + 22.5) // 45) % 8]


def facciate(poligono, lunghezza_minima=2.0):
    """Lati esterni del poligono con la direzione verso cui guardano (normale uscente)."""
    p = poligono if poligono.exterior.is_ccw else Polygon(list(poligono.exterior.coords)[::-1])
    punti = list(p.exterior.coords)[:-1]
    out = []
    for i in range(len(punti)):
        a, b = punti[i], punti[(i + 1) % len(punti)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        lung = math.hypot(dx, dy)
        if lung < lunghezza_minima:
            continue
        # poligono antiorario: la normale esterna è il lato ruotato di -90° (dx, dy) -> (dy, -dx)
        nx, ny = dy / lung, -dx / lung
        az = math.degrees(math.atan2(nx, ny)) % 360
        out.append(Facciata(i, a, b, lung, az))
    return out


def unisci_facciate_allineate(lista, tolleranza=10.0):
    """Esposizioni prevalenti dell'edificio, pesate sulla lunghezza delle facciate."""
    peso = {}
    for f in lista:
        peso[f.esposizione] = peso.get(f.esposizione, 0) + f.lunghezza
    tot = sum(peso.values()) or 1
    return sorted(((k, v / tot) for k, v in peso.items()), key=lambda x: -x[1])


# ---------------------------------------------------------------- orizzonte del terreno

def orizzonte(quota_dem, x0, y0, z0, passo_az=2.0, distanza_max=30000.0, passo_min=30.0):
    """Profilo dell'orizzonte: per ogni azimut, l'angolo (gradi) della cresta più alta vista da (x0, y0, z0).

    quota_dem(x, y) -> quota in metri (accetta array). I passi lungo il raggio crescono con la distanza
    (30 m vicino, ~300 m a 30 km). Tiene conto della curvatura terrestre e della rifrazione (k = 0,13).
    """
    distanze = []
    d = passo_min
    while d <= distanza_max:
        distanze.append(d)
        d += max(passo_min, d * 0.01)
    distanze = np.array(distanze)
    curvatura = distanze ** 2 * (1 - 0.13) / (2 * R_TERRA)
    azimut = np.arange(0, 360, passo_az)
    angoli = np.empty(len(azimut))
    for k, az in enumerate(azimut):
        r = math.radians(az)
        xs, ys = x0 + distanze * math.sin(r), y0 + distanze * math.cos(r)
        z = np.asarray(quota_dem(xs, ys), dtype=float) - curvatura
        a = np.degrees(np.arctan2(z - z0, distanze))
        angoli[k] = np.nanmax(a) if np.any(~np.isnan(a)) else 0.0
    return azimut, angoli


def angolo_orizzonte(profilo, az):
    azimut, angoli = profilo
    passo = azimut[1] - azimut[0]
    i = az / passo
    i0 = int(math.floor(i)) % len(azimut)
    i1 = (i0 + 1) % len(azimut)
    f = i - math.floor(i)
    return angoli[i0] * (1 - f) + angoli[i1] * f


# ---------------------------------------------------------------- ombre degli edifici vicini

class Ostacoli:
    def __init__(self, edifici, raggio=300.0):
        self.edifici = edifici
        self.raggio = raggio
        self.albero = STRtree([e.poligono for e in edifici])
        self.cima = max((e.quota_base + e.altezza for e in edifici), default=0.0)

    def coperto(self, x, y, z, az, elev, escludi=None):
        """True se il raggio verso il sole (az, elev) da (x, y, z) è bloccato da un edificio."""
        if elev <= 0:
            return True
        r = math.radians(az)
        # oltre la distanza in cui il raggio supera l'edificio più alto non serve cercare
        dist = min(self.raggio, max(0.0, (self.cima - z)) / math.tan(math.radians(elev)) + 1)
        if dist <= 0.5:
            return False
        raggio = LineString([(x + 0.05 * math.sin(r), y + 0.05 * math.cos(r)),
                             (x + dist * math.sin(r), y + dist * math.cos(r))])
        tan_e = math.tan(math.radians(elev))
        for i in self.albero.query(raggio):
            e = self.edifici[i]
            if e is escludi:
                continue
            inter = raggio.intersection(e.poligono)
            if inter.is_empty:
                continue
            # punto d'ingresso nell'edificio: il più vicino all'origine
            d_in = min(math.hypot(px - x, py - y) for g in getattr(inter, "geoms", [inter])
                       for px, py in g.coords)
            if e.quota_base + e.altezza > z + d_in * tan_e:
                return True
        return False


# ---------------------------------------------------------------- soleggiamento

def giorni_tipo(anno=2026):
    return [datetime(anno, m, 15, tzinfo=timezone.utc) for m in range(1, 13)]


def soleggiamento(edificio, vicini, lat, lon, profilo=None, piani=None, passo_min=10, anno=2026):
    """Minuti di sole diretto (cielo sereno) per facciata, piano, mese e ora del giorno UTC.

    Ritorna {(indice_facciata, piano): array 12 x 24 di minuti}. Il punto di calcolo è il centro
    della facciata, a metà altezza del piano, 0,3 m davanti al muro.
    """
    lista = facciate(edificio.poligono)
    n_piani = max(1, int(round(edificio.altezza / ALTEZZA_PIANO)))
    piani = piani if piani is not None else list(range(n_piani))
    ostacoli = Ostacoli([edificio] + list(vicini))
    risultato = {}
    passi = [timedelta(minutes=k) for k in range(0, 24 * 60, passo_min)]
    soli = [[posizione_sole(g + dt, lat, lon) for dt in passi] for g in giorni_tipo(anno)]
    for f in lista:
        mx, my = (f.a[0] + f.b[0]) / 2, (f.a[1] + f.b[1]) / 2
        rn = math.radians(f.azimut_normale)
        px, py = mx + 0.3 * math.sin(rn), my + 0.3 * math.cos(rn)
        for piano in piani:
            z = edificio.quota_base + (piano + 0.5) * ALTEZZA_PIANO
            minuti = np.zeros((12, 24))
            for m in range(12):
                for k, (az, elev) in enumerate(soli[m]):
                    if elev <= 0:
                        continue
                    diff = abs((az - f.azimut_normale + 180) % 360 - 180)
                    if diff >= 90:
                        continue  # il sole è dietro la facciata
                    if profilo is not None and elev <= angolo_orizzonte(profilo, az):
                        continue  # dietro le montagne
                    if ostacoli.coperto(px, py, z, az, elev):
                        continue  # dietro un edificio (anche un'ala dello stesso edificio)
                    minuti[m, (k * passo_min) // 60] += passo_min
            risultato[(f.indice, piano)] = minuti
    return lista, risultato


def ore_reali(minuti, frazione_sereno):
    """Ore di sole medie reali al giorno per mese: minuti teorici (12x24, ora UTC) per la frazione di cielo
    sereno (12x24, da 0 a 1, es. radiazione diretta reale / a cielo sereno per mese e ora)."""
    return (minuti * frazione_sereno).sum(axis=1) / 60
