# Utveckling

För dig som vill ändra i koden. Arbetsregler för Claude Code-sessioner
finns i [CLAUDE.md](../CLAUDE.md); skrivna planer i [plans/](plans/), var
och en med en statusrad.

## Arkitektur

![RDS Guards arkitektur](architecture/rds-guard.architecture.svg)

```
 Satellit (utan gränssnitt, valfritt antal)              Aggregator (en)
 receivers.yml ─┬─ dongel A: rtl_sdr → Channelizer → redsea ×N ┐
                └─ dongel B: rtl_sdr → Channelizer → redsea    ┤
                                                               ▼
   regelmotor → satellite.db (händelser + utkorg) → uplink ──HTTP(S)──→ :8081 ingest
   inspelare → /data/spool/*.ogg ─────────────────┘                     │
   gain/ppm-kalibrering · health.json (Docker)    slå ihop till sändningar ▼
                                              transkription → karta → Trafikverket
                                              → larm / push / MQTT
                                              :8080 webbgränssnitt (arkiv, karta, Admin)
```

- **Satellit:** för varje dongel tar `rtl_sdr` emot 2,4 MHz rå IQ (en
  Airspy: `airspy_rx`, 3 MS/s på en Mini, 2,5 MS/s på en R2);
  `Channelizer` (numpy) skär ut varje station och demodulerar den; en
  `redsea` per station avkodar RDS, och inspelaren tar samma ljud under en
  händelse. En ensam station tas emot 250 kHz från mitten, bort från
  dongelns DC-spik.
- **Regelmotor:** TA på startar en `traffic`-händelse, TA av avslutar den,
  och RadioText under tiden läggs till; PTY Alarm startar en
  `emergency`-händelse. Händelsen läggs i kö (utkorgen) och skickas direkt;
  inspelningen följer när den är slut. Medan aggregatorn inte nås väntar
  allt i kön (i upp till `UPLINK_MAX_AGE_HOURS`, 7 dagar som standard).
- **Aggregator:** se [aggregator/README.md](../aggregator/README.md).

En [interaktiv version](architecture/rds-guard.architecture.html) av
diagrammet (ladda ner och öppna i en webbläsare) länkar varje komponent
till koden den beskriver; se [architecture/](architecture/README.md).
Protokollet mellan satellit och aggregator finns i
[uplink-protocol.md](uplink-protocol.md).

## Filstruktur

```
rds-guard/
├── Dockerfile                    # Satellitens image
├── docker-compose.yml            # Satellit + aggregator på en dator
├── docker-compose.satellite.yml  # Bara satellit
├── receivers.example.yml         # Donglar och deras stationer
├── .env.example                  # Gemensam .env
├── .env.satellite.example        # En satellit på egen hand
├── entrypoint.sh                 # Satellitens startskript
├── satellite/            # Satelliten (kopieras platt till /app i imagen)
│   ├── rds_guard.py          # Regelmotor, stationer, städning
│   ├── config.py             # Satellitens inställningar
│   ├── receivers.py          # receivers.yml: donglar, stationer, kontroller
│   ├── dongles.py            # Anslutna donglar, serienummer, gain-steg
│   ├── sdr.py                # RTL-SDR- och Airspy-indata
│   ├── pipeline.py           # En rtl_sdr + Channelizer + redsea per dongel
│   ├── channelizer.py        # Bredbandig IQ → en FM-demodulerad ström per station (numpy)
│   ├── audio_tee.py          # Ljud till redsea och inspelaren
│   ├── audio_recorder.py     # Inspelningar (OGG/Opus via ffmpeg) till /data/spool
│   ├── gain_tuner.py         # Gain- och ppm-kalibrering per dongel
│   ├── dongle_check.py       # Startkontroll att en dongel hör något
│   ├── event_store.py        # satellite.db: händelser, utkorg, kalibrering
│   ├── uplink.py             # Satellit → aggregator: anslutning, utkorg, heartbeat
│   └── satellite_health.py   # Dockers hälsokontroll
├── aggregator/           # Aggregatorn (egen image, se dess README)
│   ├── app.py, api.py, ingest.py, store.py, pipeline.py, …  # Server, API, databas
│   ├── transcriber.py        # Tal till text
│   ├── geolocate.py, gazetteer.py, roads.py, geo_service.py  # Kartan
│   ├── trafikverket.py       # Trafikverkets avvikelser
│   ├── notify_rules.py       # Pushregler
│   ├── geodata/              # Ortnamn och vägar
│   └── static/               # Webbgränssnittet (static/shared/: stilar, ikoner, vendor-skript)
├── tools/                # Bygga geodata, mäta kartan, KB-Whisper-konvertering, e2e
├── docs/                 # Dokumentation, arkitektur, protokoll, planer, release notes
└── tests/                # pytest
```

Inga Python-moduler i repots rot (`tests/test_layout.py` kontrollerar det).

## Tester

```bash
pip install -r requirements-dev.txt && python -m pytest -q
```

CI kör dem på Python 3.12. Testerna laddar aldrig Whisper eller PyAV.
Tester från början till slut utan radio, med en låtsas-Airspy som sänder
syntetiska FM-stationer, finns i [tools/e2e](../tools/e2e/README.md).
Kartans träffsäkerhet mäts med verktygen i
[Kartan: Mät hur bra det blir](karta.md#mät-hur-bra-det-blir).

## Release

Ändra `RELEASE_VERSION` till den nya versionen (t.ex. `v1.2.0`) i en pull
request och merga den, eller kör Actions → **Release** → *Run workflow*
med en version. Workflowen `Release` taggar då `master`, publicerar en
GitHub-release med genererade release notes och bygger båda imagerna för
den versionen (`X.Y.Z`, `X.Y` och `latest`, för amd64 och arm64).

Handskrivna release notes, t.ex. uppgraderingssteg, läggs i
`docs/release-notes/<version>.md` i samma pull request. De hamnar ovanför
de genererade. En notes-fil som läggs till senare för en release som redan
finns läggs överst i den releasens text en gång, när den når `master`.
Hela processen står i [CLAUDE.md](../CLAUDE.md#releasing).
