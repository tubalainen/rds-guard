# Plan: Python-filerna ut ur roten

Status 2026-11-28: godkänd och byggd (gren claude-/python-files-root-54d157), alla förslag i frågorna nedan valda. Avvikelser: aggregatorns Dockerfile kopierar `aggregator/*.py`, `aggregator/static/` och `aggregator/geodata/` var för sig i stället för hela `aggregator/` (då behövs ingen `.dockerignore` för Dockerfile, compose och README). Den egna routen `/static/shared/` är borttagen. `tests/test_satellite.py` kör sina underprocesser i `satellite/`. Imagerna kontrolleras av `.github/workflows/image-check.yml` med `.github/image_smoke.py`. Ej släppt. Fråga 5 (egen patchversion eller nästa release) är inte avgjord.

## Bakgrund

RDS Guard började (2026-02-09) som ett enda program med alla moduler platt i
roten. När satelliten och aggregatorn delades upp fick den nya aggregatorkoden
en egen mapp, `aggregator/`, som ett paket med relativa importer. Modulerna som
redan låg i roten flyttades aldrig. I dag ligger 22 `.py`-filer i roten:

- **Satelliten (14):** `rds_guard`, `pipeline`, `channelizer`, `sdr`,
  `dongles`, `receivers`, `uplink`, `config`, `event_store`, `audio_tee`,
  `audio_recorder`, `satellite_health`, `gain_tuner`, `dongle_check`.
- **Aggregatorn, fast utanför `aggregator/` (8):** `transcriber`,
  `geolocate`, `gazetteer`, `roads`, `geo_service`, `trafikverket`,
  `notify_rules`, `admin_auth`. Ingen satellitmodul importerar någon av dem
  (kontrollerat med grep 2026-11-28).

Dessutom ligger följande i roten men används bara av aggregatorn:

- `geodata/`, som `gazetteer.py` och `roads.py` läser relativt `__file__`.
- `static/shared/`. Den delades en gång med satellitens webbgränssnitt, men
  satelliten har inget webbgränssnitt längre. `aggregator/api.py` pekar dit med
  `parent.parent / "static" / "shared"`.
- `transcoding.md` (67 kB), planen för inspelning och transkribering från
  februari, som hör hemma i `docs/plans/`.

Problemen med detta:

- Aggregatorns kod finns på två ställen.
- `config.py` och `pipeline.py` finns både i roten (satelliten) och i
  `aggregator/`.
- Båda Dockerfilerna kopierar fil för fil. En ny modul som glöms bort på
  `COPY`-raden ger en image som saknar den (en fallgrop som CLAUDE.md
  varnar för).

## Mål

```
Dockerfile, docker-compose*.yml, README.md, RELEASE_VERSION, .env*.example,
receivers.example.yml, requirements*.txt, pytest.ini, entrypoint.sh
satellite/        de 14 satellitmodulerna
aggregator/       paketet + de 8 modulerna, geodata/, static/shared/
tools/  tests/  docs/
```

## Förslag

### 1. Satelliten: `satellite/`, platta moduler (inget paket)

- `git mv` de 14 filerna till `satellite/`.
- Importerna ändras inte (`import dongles`, `from config import …`).
- Dockerfilen kopierar `COPY satellite/*.py /app/`, så imagen ser ut som i
  dag. `python3 -m dongles`, `python3 -m gain_tuner --serial …`,
  `/app/iq_side.py`, hälsokontrollen `python3 -m satellite_health` och
  `entrypoint.sh` fungerar som förut. README:s kommandon för värden ändras
  inte.
- Globben gör att en ny satellitmodul inte längre kan glömmas bort på
  `COPY`-raden.
- `pytest.ini`: `pythonpath = . satellite`, så att testerna kan importera
  `dongles` som i dag.

Alternativet, ett riktigt paket (`satellite.dongles`), är renare men ändrar
alla kommandon på värden (`python3 -m satellite.gain_tuner`) och README. Jag
tycker inte att det är värt det.

### 2. Aggregatorn: de 8 modulerna in i paketet `aggregator`

- `git mv` de 8 filerna till `aggregator/`, `geodata/` till
  `aggregator/geodata/` och `static/shared/` till `aggregator/static/shared/`.
- Importerna i `aggregator/*.py` blir relativa:
  - `import trafikverket` blir `from . import trafikverket`;
  - `import gazetteer as gz` blir `from . import gazetteer as gz`;
  - `from transcriber import create_transcriber` blir
    `from .transcriber import create_transcriber`.
  - Inne i modulerna: `gazetteer` → `roads`, `geolocate` → `gazetteer` och
    `roads`, `geo_service` → `gazetteer` och `geolocate`, `trafikverket` →
    `gazetteer`.
- Sökvägen till `geodata` i `gazetteer.py` och `roads.py` (relativt
  `__file__`) fungerar oförändrad, eftersom mappen följer med.
- `SHARED_DIR` i `api.py` blir `parent / "static" / "shared"`. Mappen ligger
  då inne i `STATIC_DIR`, så den egna routen `/static/shared/` kan tas bort
  (`/static/` täcker den). URL:en `/static/shared/…` ändras inte. Cache-headers
  och `?v=`-omskrivningen kontrolleras av `test_agg_api.py` och
  `test_agg_static_cache.py`, och filerna av bildkontrollen. Ingen
  Playwright-körning, eftersom inget i gränssnittet ändras.
- Aggregatorns Dockerfile: raderna för `transcriber`, `notify_rules`,
  `admin_auth`, geo-modulerna, `geodata/` och `static/shared/` försvinner.
  Kvar blir `COPY aggregator/ /app/aggregator/` (med `.dockerignore` för
  Dockerfile, compose och `__pycache__`), och `/app/tools/` för
  mätverktygen. Inget kan längre glömmas bort.
- Kommandona i imagen ändras inte: `python -m aggregator.retranscribe`,
  `python -m aggregator.import_satellite`.

### 3. Verktyg och tester

- `tools/eval_geolocation.py` och `tools/measure_geolocation.py`:
  `import geolocate` blir `from aggregator import geolocate` (de lägger
  redan `/app` och repots rot i `sys.path`). Det gäller både i repot och i
  imagen under `/app/tools/`.
- `tools/build_gazetteer.py`, `build_roads.py` och
  `build_roads_trafikverket.py` skriver till `aggregator/geodata/`.
- Testerna (39 importer av de 8 modulerna i `tests/` och `tools/`) blir
  `from aggregator import geolocate` osv. Strängar i `mock.patch(...)` som
  pekar på modulerna ses över (grep hittar inga i dag, men jag
  kontrollerar `monkeypatch.setattr` med strängar också).
- Satellittesterna ändras inte tack vare `pythonpath`.
- `tests/` delas inte upp i `tests/satellite/`, eftersom det inte behövs för
  att det ska fungera. Se fråga 3.

### 4. Övrigt

- `transcoding.md` flyttas till `docs/plans/transcoding.md` och får en
  statusrad ("historisk: byggd, ersatt av aggregatorns transcriber").
- README, CLAUDE.md (layoutstycket och raden om `COPY`), `tools/e2e/README.md`
  och sökvägar i `docs/plans/` som pekar på filerna i roten uppdateras.
- `git mv` behåller historiken. `git log --follow` och `git blame` på en
  flyttad fil fungerar. Raderna ändras bara där importerna skrivs om.

## Det som talar emot

- **En stor PR (~70 filer) med konflikter för parallella grenar.** Alla
  grenar som rör en av de 22 filerna måste rebasas. Git klarar ofta en flytt
  med ändring i samma fil, men inte alltid. Den bör göras när inga andra
  sessioner har öppna PR:er, och de andra sessionerna bör få veta det först.
- **Imagen ändras på insidan.** Aggregatorns moduler hamnar i
  `/app/aggregator/` i stället för `/app/`. Den som kört
  `docker exec … python3 -c "import geolocate"` för hand får byta till
  `from aggregator import geolocate`. Mätverktygen i `/app/tools/` uppdateras
  i samma PR.
- **Nyttan är bara ordning.** Ingen funktion blir bättre. Den konkreta vinsten,
  förutom en renare rot, är att `COPY`-fallgropen försvinner.

## Verifiering

1. `pytest` i CI (Python 3.12) ska vara grön. Inget körs lokalt.
2. Ett nytt test som kontrollerar att varje `.py` i `satellite/` och
   `aggregator/` hamnar i respektive image enligt Dockerfilen. Med
   globbarna är det mest ett skydd mot att någon går tillbaka till fil för
   fil.
3. Före merge: bygg båda imagerna från grenen och kör `find /app -name
   '*.py'` samt `python3 -m satellite_health`, `python3 -m dongles --help`
   och `python -c "import aggregator.app"`. Var det görs (CI-jobb eller
   docker01) beror på fråga 4.
4. Efter release på docker01: `docker compose pull && docker compose up -d`,
   loggarna och att kartan, transkriberingen och Trafikverket fungerar.
   Compose-filen och `.env` ändras inte.

## Frågor

1. **Satelliten platt i `satellite/` (mitt förslag), eller som ett paket**
   med nya kommandon på värden?
2. **`static/shared/` och `geodata/` in i `aggregator/`?** Eller vill du ha
   dem kvar i roten för att de är data och inte kod?
3. **Ska `tests/` delas upp i `tests/satellite/` och `tests/aggregator/`**
   för symmetrins skull, i samma PR eller inte alls?
4. **Kontrollen av imagerna före merge:** ett nytt CI-jobb som bygger båda
   imagerna (amd64) i PR:en, eller en gren som byggs på docker01 i
   `/usr/share/dockers/rds-guard`? Jag föreslår CI-jobbet: det fångar en
   felaktig `COPY` i varje framtida PR, och docker01 slipper byggen.
5. **Release:** en patchversion direkt efter merge, så att det testas på
   docker01, eller följer det med nästa vanliga release?
