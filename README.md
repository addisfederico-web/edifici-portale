# edifici-portale

Edifici italiani con forma, altezza ed esposizione al sole, per la visualizzazione 3D e il calcolo della luce naturale di ogni facciata e di ogni piano.

## Esposizione e soleggiamento (`esposizione.py`)

Per ogni facciata di un edificio (lato del poligono) e per ogni piano calcola, nel giorno tipo di ogni mese e ogni 10 minuti:

- la **posizione del sole** (algoritmo NOAA, con rifrazione atmosferica);
- se il sole è **sopra l'orizzonte del terreno** in quella direzione. Il profilo dell'orizzonte si calcola dal modello del terreno fino a 30 km, tenendo conto della curvatura terrestre, così montagne e colline lontane fanno ombra;
- se il sole **batte sulla facciata**, cioè se sta davanti e non dietro;
- se è **coperto da edifici vicini**, compresi altri corpi dello stesso edificio (prismi con quota della base e altezza).

Il risultato sono le ore di sole diretto a cielo sereno per facciata, piano, mese e ora. Moltiplicate per la frazione di cielo sereno di quel mese e di quell'ora (dati climatici ERA5 di `clima-portale`), danno le ore di sole medie reali.

Prove su casi costruiti a mano: `python test/test_esposizione.py`. Per esempio, a Roma una facciata sud isolata riceve 9,5 ore di sole a gennaio; con un palazzo di 12 m a 10 m di distanza il piano terra ne riceve 1, il 4° piano 9. In un paese di valle alpina con una cresta di 1.400 m a 3 km verso sud, il sole non arriva da dicembre a gennaio.

## In preparazione

- Impronte e altezze di tutti gli edifici italiani (EU Digital Building Stock Model R2025 del JRC, con impronte catastali; integrazione con OpenStreetMap dove ci sono altezze o numero di piani).
- Tasselli vettoriali per la mappa 3D e facciate generate in base a numero di piani, epoca di costruzione e uso.
