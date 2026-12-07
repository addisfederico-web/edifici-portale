"""Prove del motore di esposizione su casi costruiti a mano."""
import math
import os
import sys
from datetime import datetime, timezone

import numpy as np
from shapely.geometry import box

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import esposizione as E  # noqa: E402


def test_sole_roma():
    # Roma (41.9, 12.5): al mezzogiorno solare d'estate il sole è a ~71,5°, d'inverno a ~24,7°, sempre a sud
    best = max((E.posizione_sole(datetime(2026, 6, 21, h, m, tzinfo=timezone.utc), 41.9, 12.5)
                for h in range(9, 14) for m in range(0, 60, 2)), key=lambda x: x[1])
    assert abs(best[1] - 71.5) < 0.5 and abs(best[0] - 180) < 3, best
    best = max((E.posizione_sole(datetime(2026, 12, 21, h, m, tzinfo=timezone.utc), 41.9, 12.5)
                for h in range(9, 14) for m in range(0, 60, 2)), key=lambda x: x[1])
    assert abs(best[1] - 24.7) < 0.5, best


def test_facciate():
    lista = E.facciate(box(0, 0, 20, 10))
    esp = sorted(f.esposizione for f in lista)
    assert esp == ["E", "N", "O", "S"], esp


def test_isolato_roma():
    ed = E.Edificio(box(-10, -5, 10, 5), 12, 20)
    lista, ris = E.soleggiamento(ed, [], 41.9, 12.5, piani=[0])
    ore = {f.esposizione: ris[(f.indice, 0)].sum(axis=1) / 60 for f in lista}
    print("Roma isolato, ore teoriche di sole per mese:", {k: np.round(v[[0, 5]], 1).tolist() for k, v in ore.items()})
    assert ore["S"][0] > 8 and ore["N"][0] == 0      # dicembre/gennaio: sud tutto il giorno, nord mai
    assert ore["N"][5] > 2                           # giugno: nord prende sole al mattino presto e alla sera
    assert ore["S"][5] < ore["S"][0]                 # d'estate il sole sorge a nord-est: meno ore sulla facciata sud


def test_palazzo_davanti():
    ed = E.Edificio(box(-10, -5, 10, 5), 12, 20)
    davanti = E.Edificio(box(-15, -40, 15, -15), 12, 20)  # 12 m di altezza, a 10 m dalla facciata sud
    lista, ris = E.soleggiamento(ed, [davanti], 41.9, 12.5, piani=[0, 3])
    s = next(f for f in lista if f.esposizione == "S")
    gen_terra = ris[(s.indice, 0)][0].sum() / 60
    gen_quarto = ris[(s.indice, 3)][0].sum() / 60
    print(f"Facciata sud con palazzo di 12 m davanti, gennaio: piano terra {gen_terra:.1f} h, 4° piano {gen_quarto:.1f} h")
    assert gen_terra < 1.5 and gen_quarto > 8


def test_montagna():
    # Valle alpina (46.0 N): cresta di 1.400 m più alta del paese a 3 km verso sud -> angolo ~25°
    quota = lambda x, y: np.where(np.asarray(y) < -3000, 1900.0, 500.0)
    profilo = E.orizzonte(quota, 0, 0, 505, distanza_max=8000)
    a_sud = E.angolo_orizzonte(profilo, 180)
    assert 24 < a_sud < 26, a_sud
    ed = E.Edificio(box(-10, -5, 10, 5), 6, 500)
    lista, ris = E.soleggiamento(ed, [], 46.0, 8.0, profilo=profilo, piani=[0])
    s = next(f for f in lista if f.esposizione == "S")
    ore = ris[(s.indice, 0)].sum(axis=1) / 60
    print("Paese in valle con montagna a sud, ore di sole sulla facciata sud per mese:", np.round(ore, 1).tolist())
    assert ore[11] == 0 and ore[0] == 0 and ore[5] > 5  # dicembre e gennaio senza sole, giugno sì


def test_ore_reali():
    minuti = np.zeros((12, 24)); minuti[0, 11] = 60
    frazione = np.full((12, 24), 0.4)
    assert abs(E.ore_reali(minuti, frazione)[0] - 0.4) < 1e-9


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
