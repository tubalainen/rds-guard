# Drift och felsökning

- [Uppdatera](#uppdatera)
- [Låsa en version](#låsa-en-version)
- [Bygga själv](#bygga-själv)
- [Säkerhetskopiera](#säkerhetskopiera)
- [Felsökning](#felsökning)
- [Uppgradera till v1.0 från en äldre installation](#uppgradera-till-v10-från-en-äldre-installation)
- [Importera en äldre installations historik](#importera-en-äldre-installations-historik)

## Uppdatera

I mappen med `docker-compose.yml`:

```bash
docker compose pull && docker compose up -d && docker compose logs -f
```

`.env`, `rds-data` och `aggregator-data` behålls. `pull` byter inte ut
`docker-compose.yml`; när en release ändrar compose-filen står det i dess
release notes hur du hämtar den nya.

Efter en ändring i `.env`, kör `docker compose up -d --force-recreate` så
att containrarna läser den (`docker compose restart` gör det inte).

## Låsa en version

`:latest` följer `master`. Vill du stanna på en release, sätt båda
imagerna till samma version, t.ex. `ghcr.io/tubalainen/rds-guard:1.1.4` och
`ghcr.io/tubalainen/rds-guard-aggregator:1.1.4` (eller `:1.1` för att få
patchreleaser). Satelliten och aggregatorn måste tala samma protokoll; en
äldre eller nyare satellit loggar `Uplink incompatible` och behåller sin
kö. Imagerna finns för amd64 och arm64.

## Bygga själv

Klona repot, kopiera `.env.example` till `.env`, byt `image:`-raderna i
`docker-compose.yml` mot `build:`-raderna och kör
`docker compose up -d --build`. För att uppdatera: `git pull`, sedan
`docker compose up -d --build`.

## Säkerhetskopiera

Allt sparat ligger i två mappar bredvid `docker-compose.yml`:

- `aggregator-data/`: databasen (händelser, transkriptioner, karta,
  pushregler, noder), ljudet och nedladdade Whisper-modeller.
- `rds-data/`: satellitens `receivers.yml`, `satellite.db` (identitet, kö,
  kalibrering) och inspelningar som ännu inte levererats.

Stoppa containrarna och kopiera mapparna, tillsammans med `.env`.

## Felsökning

| Symptom | Trolig orsak | Åtgärd |
|---------|-------------|-----|
| Satelliten stoppar direkt: `RDS Guard needs an aggregator` | `AGGREGATOR_URL` är tom | Använd den gemensamma `docker-compose.yml`, eller sätt `AGGREGATOR_URL` |
| `No RTL-SDR or Airspy with serial number … is connected` | Dongeln sitter inte i, eller når inte containern | Kontrollera `devices: /dev/bus/usb` i compose-filen och `python3 -m dongles` |
| `usb_open error` i loggen | DVB-drivrutinen i kärnan är fortfarande laddad | Kör `sudo modprobe -r dvb_usb_rtl28xxu` på värddatorn (och svartlista den, se README:ns [Krav](../README.md#krav)) |
| Två donglar med samma serienummer | Fabriksvärdet `00000001` | Ge den ena ett nytt nummer med `rtl_eeprom`, som loggen visar |
| `docker compose ps` visar `unhealthy` | Ingen dongel tar emot | `docker compose exec rds-guard python3 -m satellite_health` säger varför; loggen har detaljerna |
| Låg avkodningstakt (< 5 grp/s) | Svag signal, fel frekvens eller gain | **Admin → Noder → Kalibrera om**; kontrollera antennen och att frekvensen hör till en närliggande P4-sändare |
| Kalibreringen säger `no station decoded at any gain` | Ingen antenn, eller ingen station på frekvensen | Kontrollera antennen och `frequencies` |
| Kalibreringen säger `no FM station heard on this dongle` | Ingen FM på dongeln vid någon gain: en antenn för ett annat band, ett FM-spärrfilter (vanligt på flyg- och ADS-B-antenner) eller en glapp kabel | Prova en FM-antenn eller en annan dongel. Nodkortet visar *ingen FM-signal hörs*, och satelliten försöker igen om 3 timmar |
| `unhealthy`: `no RDS from any station for over 5 minutes` | Dongeln kör men inget avkodas | Som ovan |
| Kalibreringen säger `<frekvens>: no RDS at any gain` | Den stationen är för svag på den här antennen | De andra får ändå sin bästa gain; ta bort den, eller ge den en egen dongel och antenn |
| Loggen: `Uplink pending: waiting for approval (code …)` | Aggregatorn har inte godkänt satelliten | Godkänn den under **Admin → Noder**, eller ge båda samma `JOIN_KEY` |
| Loggen: `Uplink rejected` | Avvisad i Admin, eller olika `JOIN_KEY` | Kontrollera att båda har samma `JOIN_KEY` |
| Loggen: `Uplink incompatible` | Satelliten och aggregatorn talar olika protokollversioner | Uppdatera båda: `docker compose pull && docker compose up -d` |
| Loggen: `Uplink unauthorized … check UPLINK_TOKEN` | `UPLINK_TOKEN` i `.env` har bytts ut, eller noden tagits bort | Ta bort `UPLINK_TOKEN` ur `.env` och låt den ansluta igen |
| Kön växer på nodkortet | Satelliten kan inte leverera | Se loggraderna ovan; det som är äldre än `UPLINK_MAX_AGE_HOURS` slängs |
| MQTT publicerar inget | MQTT avstängt eller brokern nås inte | Sätt `MQTT_ENABLED=true` och `MQTT_HOST`; `docker compose logs aggregator \| grep -i mqtt` |
| Ingen transkription från ElevenLabs | Nyckeln saknas eller fungerar inte | `docker compose logs aggregator \| grep -i elevenlabs`; utan fungerande nyckel transkriberas lokalt |

Fler kontroller av satelliten finns i
[Satelliter: Fungerar det?](satelliter.md#fungerar-det), och av
aggregatorns HTTPS-uppsättning i
[aggregator/README.md](../aggregator/README.md#kontrollera-att-det-fungerar).

## Uppgradera till v1.0 från en äldre installation

Från v1.0 är `rds-guard`-imagen bara en satellit: dess webbgränssnitt (port
8022), MQTT, push och transkription är borta, och den behöver en
aggregator. Release notes,
[docs/release-notes/v1.0.0.md](release-notes/v1.0.0.md), går igenom det
steg för steg, för en dator och för en satellit på egen hand. Kortfattat,
på en dator:

1. Byt `docker-compose.yml` mot den nya (behåll `.env`, `rds-data` och
   `aggregator-data`).
2. Ta in historiken i aggregatorn först, om du inte redan gjort det (se
   nästa avsnitt).
3. `docker compose pull && docker compose up -d`. Satelliten flyttar sin
   identitet och sin oskickade kö från `events.db` till nya `satellite.db`
   av sig själv; `events.db` och `audio/` lämnas orörda.
4. Peka bokmärken och reverse proxy mot port 8080 i stället för 8022.

MQTT: bara aggregatorn publicerar, under `MQTT_TOPIC_PREFIX` (`rds` i den
gemensamma `.env`). `rds/alert`, `rds/notify/…`, `rds/{pi}/traffic/ta` och
`rds/{pi}/{typ}/transcription` behåller namn och fält, med tre skillnader:
`event_id` är ett text-id (händelsens uid) i stället för ett nummer, tider
slutar på `Z`, och larmet har även `node`, `nodes` (vilka som hörde det)
och kartans `locations`. Den gamla satellitens övriga ämnen
(`rds/{pi}/programme/rt`, `station/pty`, `traffic/tp`, `eon/…`,
`system/status`) finns inte längre.

## Importera en äldre installations historik

En fristående RDS Guard (till och med v0.10) har sina händelser, ljud,
transkriptioner, karta och pushregler i `rds-data/events.db` och
`rds-data/audio/`. Aggregatorn kan importera dem som en nods händelser;
inget transkriberas eller pushas igen. Prova först med `--dry-run`:

```bash
docker compose exec aggregator python3 -m aggregator.import_satellite /import/events.db /import/audio --node "Hemma" --dry-run
```

```bash
docker compose exec aggregator python3 -m aggregator.import_satellite /import/events.db /import/audio --node "Hemma"
```

Den gemensamma `docker-compose.yml` monterar satellitens datamapp skrivskyddat
på `/import`. Kommandot skriver en rad per händelse och nodens
`UPLINK_TOKEN=…`; lägg den raden i `.env` så fortsätter satelliten som samma
nod. Det kan köras igen när som helst och hoppar över det som redan finns.
Aggregatorn sparar `AGGREGATOR_RETENTION_DAYS` (standard 90) dagar;
importen hoppar över äldre händelser och säger hur många.

De importerade incidenterna är äldre än 12 timmar, så kartan visar dem bara
med **Visa historiska händelser** ikryssat. **Admin → Karta → Bygg om
kartan** placerar alla meddelanden igen, med vägarna och Trafikverkets
platser.
