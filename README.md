# <img src="aggregator/static/shared/icons/favicon.svg" width="40" height="40" alt="" align="top"> RDS Guard

RDS Guard lyssnar på Sveriges Radio P4 och fångar varje trafikmeddelande
och VMA (Viktigt meddelande till allmänheten). Ljudet spelas in,
transkriberas till text, placeras på en karta och kan skickas som
pushnotis till mobilen. Allt sparas i ett sökbart arkiv i webbläsaren.

Det behövs en billig RTL-SDR-dongel (eller en Airspy), en FM-antenn och en
Linuxdator med Docker. Allt går lokalt på CPU, utan betaltjänster.
ElevenLabs och Claude är valfria tillägg som gör transkriptionen och kartan
bättre för några ören per meddelande.

![Arkivet: kalender, statistik och dagens trafikmeddelanden med ljud och transkription](docs/screenshots/arkiv.png)

## Vad den gör

- **Hör** trafikmeddelanden (TA) och VMA (PTY Alarm) via RDS, på upp till
  fyra P4-stationer per dongel, och spelar in dem.
- **Transkriberar** ljudet med en svensk Whisper-modell (KB-Whisper) som
  följer med, eller med ElevenLabs om du har en nyckel.
- **Placerar** varje meddelande på en karta utifrån vad som sades ("E18 vid
  Bergviksmotet, i riktning mot Grums"), med Trafikverkets data som
  tillval.
- **Skickar push** via MQTT enligt regler du ställer in i webbgränssnittet:
  till exempel VMA alltid, men trafik bara på vardagsmorgnar när
  "Essingeleden" nämns. Fungerar direkt med Home Assistant.
- **Samlar** flera mottagare: dina egna eller vänners på andra orter, i ett
  gemensamt arkiv.

![Kartan: incidenter med osäkerhetscirklar, historik och Trafikverkets händelser](docs/screenshots/karta.png)

## Hur det hänger ihop

RDS Guard består av två containrar:

- **Satelliten** (`ghcr.io/tubalainen/rds-guard`) sitter vid antennen. Den
  kör donglarna, hittar bästa gain själv, avkodar RDS, spelar in och
  skickar varje händelse vidare. Den har inget eget gränssnitt.
- **Aggregatorn** (`ghcr.io/tubalainen/rds-guard-aggregator`) tar emot från
  en eller flera satelliter, transkriberar, ritar kartan, skickar push och
  har webbgränssnittet på port 8080.

För en mottagare hemma kör du båda på samma dator med en enda
`docker-compose.yml`. Fler satelliter kan rapportera till samma aggregator,
på LAN:et eller över internet.

![RDS Guards arkitektur: satelliter avkodar P4 med RTL-SDR och skickar händelser och ljud till aggregatorn, som sparar, transkriberar, placerar på kartan och skickar larm](docs/architecture/rds-guard.architecture.svg)

## Videor

En videoserie på YouTube ([hela
spellistan](https://www.youtube.com/playlist?list=PLPbRGEipL71g)):

1. [Introduktion](https://www.youtube.com/watch?v=ikr6DpZHCD8) (4:27): vad
   RDS Guard gör och varför.
2. [Installationsbeskrivning](https://www.youtube.com/watch?v=mPjfJpnZpHo)
   (5:59): från antenn och dongel till en installation som kör.
3. [Arkitektur och avancerade
   inställningar](https://www.youtube.com/watch?v=x1siTRxt8_w) (17:02):
   satelliter, gain, transkription, kartan och nycklarna till ElevenLabs,
   Claude och Trafikverket.
4. [Pushnotifieringar och regelverk](https://www.youtube.com/watch?v=VBbgXQJlK5k)
   (11:09): pushregler, MQTT och notiser i Home Assistant.

## Krav

- En Linuxdator med Docker och Docker Compose (Raspberry Pi 4, NAS,
  server; amd64 eller arm64)
- En eller flera RTL-SDR-donglar (RTL2832U, även RTL-SDR Blog V4) och/eller
  en Airspy Mini eller R2
- En FM-antenn som når en P4-sändare

Med RTL-SDR: stäng av kärnans DVB-drivrutin så att containern kan använda
dongeln (behövs inte för Airspy):

```bash
echo "blacklist dvb_usb_rtl28xxu" | sudo tee /etc/modprobe.d/blacklist-rtlsdr.conf
sudo modprobe -r dvb_usb_rtl28xxu
```

## Kom igång

Det här kör satelliten och aggregatorn på samma dator. Du behöver inte
klona repot: imagerna hämtas färdiga.

**1. Hämta compose-filen och inställningarna:**

```bash
mkdir rds-guard && cd rds-guard && mkdir rds-data
curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/tubalainen/rds-guard/master/docker-compose.yml
curl -fsSLo .env https://raw.githubusercontent.com/tubalainen/rds-guard/master/.env.example
```

**2. Fyll i `.env`.** Minst var mottagaren står, ett namn på den och ett
lösenord till Admin:

```bash
NODE_LOCATION=Karlstad, Värmlands län  # Ort, Län: placerar meddelandena på kartan
NODE_NAME=Hemma
ADMIN_PASSWORD=välj-ett
```

**3. Lägg till en gemensam hemlighet**, så att satelliten godkänns direkt:

```bash
echo "JOIN_KEY=$(openssl rand -hex 16)" >> .env
```

**4. Starta:**

```bash
docker compose pull
docker compose up -d
```

**5. Välj station.** Vid första starten skriver satelliten
`rds-data/receivers.yml` med din dongels serienummer i, bortkommenterat,
och väntar. Ta bort `#` framför din mottagares två rader och sätt din
lokala P4-frekvens (se [P4:s frekvenser](#p4s-frekvenser)):

```yaml
receivers:
  # --- This RTL-SDR dongle (connected now) ---
  - serial: "00000001"
    frequencies: [103.5M]
```

Satelliten läser filen inom en minut (`docker compose logs rds-guard` säger
till). Flera donglar, Airspy och andra inställningar beskrivs i
[Satelliter och mottagare](docs/satelliter.md).

**6. Öppna webbgränssnittet** på **http://din-dator:8080**. Under
**Admin → Noder** blir satelliten grön inom en minut. Vid första starten
kalibrerar den dongeln i ungefär två minuter; sedan kommer RDS.

Det var allt. Trafikmeddelanden dyker upp i **Arkiv** när P4 sänder dem.

### Sedan, om du vill

- **Bättre transkription:** sätt `ELEVENLABS_API_KEY`
  ([elevenlabs.io](https://elevenlabs.io), ungefär 2–3 öre per
  meddelande). Utan nyckel transkriberas allt lokalt.
- **Bättre karta:** sätt `ANTHROPIC_API_KEY` (Claude, ungefär 1–3 öre per
  meddelande) och/eller en gratis `TRAFIKVERKET_API_KEY`
  ([data.trafikverket.se](https://data.trafikverket.se/)). Se
  [Kartan](docs/karta.md).
- **Pushnotiser och Home Assistant:** sätt `MQTT_ENABLED=true` och
  `MQTT_HOST`, och ställ in reglerna under **Admin → Aviseringar**. Se
  [Push och MQTT](docs/push-och-mqtt.md).
- **Länkar i pusharna:** sätt `AGGREGATOR_WEB_UI_URL` till adressen du
  når webbgränssnittet på.

Efter en ändring i `.env`: `docker compose up -d --force-recreate`
(`docker compose restart` läser inte om `.env`).

**Uppdatera** senare med `docker compose pull && docker compose up -d` i
samma mapp. `.env`, `rds-data` och `aggregator-data` behålls.

## Fungerar det?

- `docker compose ps` visar satelliten som `healthy` när minst en dongel
  tar emot. Om inte:
  `docker compose exec rds-guard python3 -m satellite_health` säger varför.
- **Admin → Noder** visar varje dongel och station med avkodningstakt
  (över 5 grp/s är bra), gain och kölängd.
- Loggarna: `docker compose logs -f rds-guard aggregator`.

Vanliga problem och lösningar finns i [Drift och
felsökning](docs/drift.md#felsökning).

## Vad det kostar

| Nivå | Per meddelande | Inställning |
|---|---|---|
| Allt lokalt (KB-Whisper + regelmotor för kartan) | 0 kr | Inga nycklar |
| + ElevenLabs (transkription) | ungefär 2–3 öre | `ELEVENLABS_API_KEY` |
| + Claude Haiku (rättar felhörda ord, hittar platser) | ungefär 1–3 öre | `ANTHROPIC_API_KEY` |
| + Trafikverket (exakta platser och uppdateringar) | 0 kr | `TRAFIKVERKET_API_KEY` |

Varje betaltjänst faller tillbaka på den lokala vägen när nyckeln saknas
eller anropet misslyckas.

## P4:s frekvenser

P4 är Sveriges kanal för trafikmeddelanden och VMA, med 25
regionala stationer. Sätt `frequencies:` i `rds-data/receivers.yml` till
din lokala station:

| Station | Ort | Frekvens |
|---------|-----|----------|
| P4 Stockholm | Stockholm | 103,3 MHz |
| P4 Göteborg | Göteborg | 101,9 MHz |
| P4 Malmöhus | Malmö | 102,0 MHz |
| P4 Uppland | Uppsala | 107,3 MHz |
| P4 Västmanland | Västerås | 100,5 MHz |
| P4 Örebro | Örebro | 102,8 MHz |
| P4 Östergötland | Norrköping | 94,8 MHz |
| P4 Sörmland | Eskilstuna | 98,3 MHz |
| P4 Jönköping | Jönköping | 100,8 MHz |
| P4 Halland | Halmstad | 97,3 MHz |
| P4 Norrbotten | Luleå | 96,9 MHz |
| P4 Västerbotten | Umeå | 103,6 MHz |
| P4 Jämtland | Östersund | 100,4 MHz |
| P4 Västernorrland | Sundsvall | 102,8 MHz |
| P4 Gävleborg | Gävle | 102,0 MHz |
| P4 Dalarna | Falun | 100,2 MHz |
| P4 Värmland | Karlstad | 103,5 MHz |
| P4 Väst | Uddevalla | 103,3 MHz |
| P4 Sjuhärad | Borås | 102,9 MHz |
| P4 Skaraborg | Skövde | 100,3 MHz |
| P4 Kronoberg | Växjö | 100,2 MHz |
| P4 Kalmar | Kalmar | 95,6 MHz |
| P4 Blekinge | Ronneby | 87,8 MHz |
| P4 Kristianstad | Kristianstad | 101,4 MHz |
| P4 Gotland | Visby | 102,8 MHz |

Frekvensen kan skilja sig vid andra sändare (relästationer). I `receivers.yml`
skrivs den med punkt: `103.5M`.

## Mer dokumentation

| Sida | Innehåll |
|---|---|
| [Satelliter och mottagare](docs/satelliter.md) | `receivers.yml`, flera donglar, Airspy, gain-kalibrering, satellit på en annan dator, flera aggregatorer, satellitens inställningar |
| [Webbgränssnittet](docs/webbgranssnitt.md) | Arkiv, Sök, Karta, Admin, Stationer |
| [Kartan](docs/karta.md) | Hur meddelanden placeras, Trafikverket, kostnader, mätverktyg, transkribera om, ortnamn och vägar |
| [Push och MQTT](docs/push-och-mqtt.md) | Pushregler, meddelandeformat, MQTT-ämnen, Home Assistant |
| [Drift och felsökning](docs/drift.md) | Uppdatera, låsa version, säkerhetskopiera, felsökning, uppgradera från före v1.0, importera historik |
| [Aggregatorn](aggregator/README.md) | En aggregator för vänners satelliter över HTTPS, alla inställningar, API |
| [Utveckling](docs/utveckling.md) | Arkitektur, filstruktur, tester, release |

## Licens

MIT
