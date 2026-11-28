# Tester från början till slut, utan radio

De riktiga satellit- och aggregatorimagerna, med en låtsas-Airspy som
sänder syntetiska FM-stationer med RDS (pilot, PS, PI, PTY, TA, RadioText),
i takt med väggklockan. Ett scenarioskript ändrar vad stationerna sänder
och kontrollerar aggregatorns API.

- `rds_signal.py`: RDS-gruppkodning (CRC, offsetord, RDS-teckenuppsättningen),
  bifas på 57 kHz, FM-modulering med en offset i komplext basband.
- `fake_airspy_rx`, `fake_airspy_info`: ersättare för Airspy-verktygen. Vad
  varje station sänder läses från en JSON-styrfil var 50:e ms.
- `libairspy_stub.c`: satelliten öppnar en Airspy bara för att stänga av
  dess AGC:er (LNA/Mixer/VGA för hand); bygg med
  `gcc -shared -fPIC -o libairspy.so.0`.
- `scenarios.py`: helt meddelande, enstaka trasiga TA-grupper, PI-byte i
  början/mitten/slutet, båda stationerna samtidigt, VMA, tystnad,
  aggregatorn nere, satellitomstart, längre än `MAX_RECORDING_SEC`, och
  (med `--speech`) transkription.

Ersättarna monteras över imagens egna filer, så imagerna som testas är
oförändrade:

```yaml
  rds-guard:
    image: ghcr.io/tubalainen/rds-guard:latest
    environment:
      E2E_CONTROL: /e2e-run/control.json
    volumes:
      - ./rds-data:/data                      # med en receivers.yml
      - <repo>/tools/e2e:/e2e:ro
      - ./run:/e2e-run
      - <repo>/tools/e2e/fake_airspy_rx:/usr/bin/airspy_rx:ro
      - <repo>/tools/e2e/fake_airspy_info:/usr/bin/airspy_info:ro
      - ./libairspy.so.0:/usr/lib/x86_64-linux-gnu/libairspy.so.1.0.11:ro
```

Använd `TRANSCRIPTION_ENGINE=local` och `GEO_ENGINE=rules`, så kostar en
körning ingenting. Sedan:

```
python3 tools/e2e/scenarios.py --control run/control.json --api http://127.0.0.1:18080
```
