# Satelliter och mottagare

Satelliten är RDS Guards mottagare: den kör RTL-SDR-donglar eller Airspy,
avkodar RDS, känner igen trafikmeddelanden (TA) och VMA (PTY Alarm),
spelar in dem och skickar allt till aggregatorn. Den har inget eget
webbgränssnitt.

- [Donglar: `receivers.yml`](#donglar-receiversyml)
- [Airspy Mini och R2](#airspy-mini-och-r2)
- [Gain och frekvenskorrigering](#gain-och-frekvenskorrigering)
- [En satellit på en annan dator](#en-satellit-på-en-annan-dator)
- [Rapportera till flera aggregatorer](#rapportera-till-flera-aggregatorer)
- [Fungerar det?](#fungerar-det)
- [Inställningar](#inställningar)

## Donglar: `receivers.yml`

Radion ställs in på ett enda ställe: `rds-data/receivers.yml`, en post per
mottagare med dess serienummer (krävs alltid) och dess stationer. Saknas
filen skriver satelliten den själv (samma innehåll som
[receivers.example.yml](../receivers.example.yml)) med de anslutna
donglarna bortkommenterade, och väntar tills den är ifylld: ta bort `#`
framför raderna för din mottagare och ange frekvenserna. En satellit som
väntar läser filen inom en minut; en som redan kör behöver
`docker compose restart rds-guard`.

En komplett fil:

```yaml
receivers:
  - serial: "00000101"          # krävs
    name: tak                   # valfritt, visas i aggregatorn
    frequencies: [103.5M, 102.9M]
  - serial: "00000102"
    frequencies: [99.1M]
    gain: 19.7                  # fast: ingen gain-kalibrering för den här
```

En dongel känns alltid igen på sitt **serienummer**, aldrig på sin plats på
USB-bussen (den ändras när du kopplar om). Lista de anslutna donglarna:

```bash
docker compose exec rds-guard python3 -m dongles
```

- Alla RTL2832U-donglar fungerar, även RTL-SDR Blog V4: imagen använder
  RTL-SDR Blogs drivrutin.
- Många donglar har samma serienummer från fabrik (`00000001`). Två sådana
  går inte att skilja åt, och satelliten stoppar med ett meddelande som
  visar hur du ger den ena ett nytt nummer med
  `rtl_eeprom -d <index> -s <nytt>` (kör det med bara den dongeln i bruk,
  och koppla sedan om den).
- Upp till 4 stationer per dongel, alla inom 2 MHz från varandra.
- Dongeln ställs in så att ingen station hamnar på en annans spegel: varje
  mottagare lämnar en svag spegelbild av varje station på andra sidan
  mittfrekvensen, och en svag eller saknad stations kanal skulle annars
  avkoda grannens spegel (samma PI och PS på båda). Stationer som inte går
  att hålla isär på det sättet ger en varning i loggen.
- Samma frekvens på två donglar är tillåtet (en varning): aggregatorn slår
  ihop det båda hör till en händelse.
- En ansluten dongel som inte finns i filen lämnas i fred. En som finns i
  filen men saknas rapporteras i loggen och på nodkortet, och de andra
  fortsätter.

Från v1.1 används inte `FM_FREQUENCY`, `FM_FREQUENCIES` och
`RTL_DEVICE_SERIAL` i `.env`. En satellit som fortfarande har dem men ingen
`receivers.yml` flyttar dem till en ny `receivers.yml` en gång, vid första
starten, och fortsätter köra; ta sedan bort dem ur `.env`. Med flera
donglar krävs `RTL_DEVICE_SERIAL` för det; utan den skriver satelliten
mallen och väntar.

## Airspy Mini och R2

En Airspy används som en dongel: en post i `receivers.yml`, med sitt
serienummer, som är 64 bitar hex så som `python3 -m dongles` listar det:

```yaml
receivers:
  - serial: "0x644064DC2B1C2E4F"  # en Airspy Mini eller R2
    name: mast
    frequencies: [103.5M, 102.9M]
```

- Inget mer att ställa in: satelliten ser själv om det är en Mini (tas
  emot med 3 MS/s) eller en R2 (2,5 MS/s) och för ner den till samma
  171 kHz-multiplex som en RTL-SDR, så avkodning, inspelning och
  aggregatorn fungerar som vanligt. RTL-SDR och Airspy kan blandas på samma
  dator.
- Ingen förberedelse av värddatorn (ingen DVB-drivrutin att svartlista);
  samma `/dev/bus/usb` i compose-filen ger containern tillgång till den.
- Dess gain är "linearity"-gain, 0–21, och kalibreras på samma sätt som en
  dongels (`gain: 10` låser den); nodkortet visar steget som gain. Den har
  inget ppm-steg: klockan är en TCXO, och `ppm:` ignoreras.
- Kontrollera en gång att I/Q ligger rätt, med satelliten stoppad:
  `docker compose run --rm rds-guard python3 iq_side.py 103.5M --serial 0x…`
  (ett normalt resultat är det satelliten förväntar sig).
- **Bredare: `sample_rate:` (valfritt).** Som standard täcker en Airspy
  2 MHz, som en dongel. Med `sample_rate: 10M` (R2) eller
  `sample_rate: 6M` (Mini) får stationerna ligga upp till 7,8 respektive
  4,6 MHz isär, och vara upp till 8 stycken:

  ```yaml
    - serial: "0x62CC68FF3584805B"
      sample_rate: 10M
      frequencies: [99.5M, 102.8M, 106.9M]
  ```

  Vid de takterna delar alla stationer en FFT: på en testmaskin tog
  satellitens egen bearbetning av 10 MS/s med fyra stationer ungefär halva
  tiden mot en RTL-SDR:s 2,4 MS/s, utan att räkna `airspy_rx` själv och de
  40 MB/s som går över USB och pipen. Hinner datorn inte med säger loggen
  det (`Streaming at … MSPS, not 10: samples are lost`). Ändras
  `sample_rate:` kalibreras mottagaren om.
- **LNA, Mixer och VGA för hand (valfritt).** Varje linearity-steg är en
  fast kombination av de tre (med båda AGC:erna av), t.ex. är steg 8 LNA 3,
  Mixer 0, VGA 10. Vill du sätta dem själv, lägg till någon av `lna:`
  (0–14), `mixer:` (0–15) och `vga:` (0–15):

  ```yaml
    - serial: "0x62CC68FF3584805B"
      frequencies: [102.8M]
      lna: 4
      mixer: 3
      vga: 9
  ```

  Med alla tre satta blir det ingen gain-kalibrering. Med en eller två
  satta ligger de fast och kalibreringen sveper de andra längs
  linearity-stegen. Satelliten stänger av Airspyns LNA- och Mixer-AGC
  innan den startar: tunern minns dem mellan program, så en AGC som SDR++
  eller SDR# lämnat på skulle annars styra över LNA och Mixer. Loggen visar
  vad som körs (`gain LNA 4, Mixer 3, VGA 9 (by hand)`).
- `python3 -m dongles` kan inte lista en Airspy som satelliten kör (den kan
  bara öppnas en gång): stoppa satelliten för att se den.
- Bias tee är alltid av.

## Gain och frekvenskorrigering

FM-stationer är starka, och dongelns egen automatiska gain (och de flesta
fasta värden) överstyr förstärkaren: intermodulation förstör då RDS på
alla stationer, även när inget syns klippa. Därför hittar satelliten gain
själv, för varje dongel och för alla dess stationer tillsammans:

1. **Ett snabbt svep** över dongelns alla gain-steg, ungefär en sekund
   vardera: ADC-klippning och signal/brus för varje stations 19 kHz-pilot
   och 57 kHz RDS-bärvåg.
2. **Frekvenskorrigering (ppm)**, mätt på vägen: hur långt varje bärvåg
   ligger från sin nominella frekvens, på varje steg som inte klipper och
   varje station med tydlig pilot. Medianen av alla.
3. **En kontroll med riktig avkodning** av de fyra bästa stegen, 8 s per
   station, med den korrigeringen: RDS-grupper per sekund och blockfel.
4. **Valet:** steget där den *sämsta* stationen avkodar bäst, så att ingen
   station offras för en annan; inom 5 % väljs lägre gain, för marginal.
   En station som inte avkodar på något steg (för långt bort, för svag)
   lämnas utanför valet och rapporteras, så den inte drar ner de andra.
   Utan någon RDS alls (ingen antenn?) används högsta gain som inte
   klipper, och loggen säger det.

En Airspy sveps på samma sätt över sin linearity-gain 0–21, utan ppm-steg.

Det tar ungefär två minuter per dongel, och bara den dongeln pausar. Det
körs

- vid första starten, och när en dongels stationer ändras
- när en station avkodar under 60 % så bra som vid kalibreringen i
  15 minuter (högst var 6:e timme)
- från **Admin → Noder → Kalibrera om** i aggregatorn

och aldrig under ett trafikmeddelande eller VMA på den dongeln: den väntar
tills sändningen är slut. Resultatet sparas i `satellite.db` och visas på
nodkortet (gain, ppm, när, och varje stations kvalitet). `gain:` och `ppm:`
i `receivers.yml` låser dem i stället.

Prova för hand utan att ändra något (stoppa satelliten först, den behöver
dongeln):

```bash
docker compose stop rds-guard
docker compose run --rm rds-guard python3 -m gain_tuner --serial 00000101
docker compose start rds-guard
```

Den skriver en rad per steg och tabellen den valde ur; `--save` sparar
resultatet.

## En satellit på en annan dator

På en dator som rapporterar till en aggregator någon annanstans (din egen
på LAN:et, eller en väns över HTTPS) kör du bara satelliten. Förbered
värddatorn som i README:ns [Krav](../README.md#krav), och:

```bash
mkdir rds-guard && cd rds-guard && mkdir rds-data
curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/tubalainen/rds-guard/master/docker-compose.satellite.yml
curl -fsSLo .env https://raw.githubusercontent.com/tubalainen/rds-guard/master/.env.satellite.example
```

Sätt i `.env` (bara satellitens inställningar):

```bash
AGGREGATOR_URL=https://rds.example.com # Från aggregatorns ägare
NODE_NAME=Kalle, Karlstad              # Visas i aggregatorn
NODE_LOCATION=Karlstad, Värmlands län  # Förslag till aggregatorn för kartan
# JOIN_KEY=...                         # Bara mot din egen aggregator
```

Starta med `docker compose up -d` och fyll sedan i `rds-data/receivers.yml`,
som satelliten skriver med din dongel i (se
[Donglar](#donglar-receiversyml)). Utan `JOIN_KEY` ber satelliten om att få
ansluta och väntar; loggen visar en kod som `K7Q-3PD`:

```bash
docker compose logs rds-guard | grep -i -E "join|code|approved"
```

Aggregatorns ägare ser samma kod under **Admin → Noder → Väntar på
godkännande** och godkänner den där (eller med
`python3 -m aggregator.nodes approve K7Q-3PD`). Tills dess spelar
satelliten in som vanligt och köar allt i upp till `UPLINK_MAX_AGE_HOURS`
(7 dagar). Inga portar behöver öppnas i routern: satelliten gör bara
utgående anrop.

Det här skickas: varje trafikmeddelande och VMA (station, frekvens,
programtyp, RadioText, start och slut), dess inspelning (ungefär 0,7 MB per
2 minuter), och en statusrapport var 10:e sekund (stationer,
avkodningstakt, gain, ppm, version, kölängd). Inget annat lämnar ditt
nätverk.

## Rapportera till flera aggregatorer

En satellit kan rapportera till mer än en aggregator: din egen och en
väns. Din egen står i `AGGREGATOR_URL` (den gemensamma compose-filen sätter
den); de andra läggs i `ALSO_REPORT_TO`, kommaseparerade:

```bash
ALSO_REPORT_TO=https://rds.example.com # En väns aggregator
```

Varje aggregator får varje meddelande, inspelning och statusrapport, och
visar satelliten som en vanlig nod. Var och en har sin egen kö, så en som
ligger nere håller aldrig upp en annan; en inspelning sparas på satelliten
tills alla aggregatorer har den (eller `UPLINK_MAX_AGE_HOURS` ger upp).
Var och en har också sin egen identitet: satelliten ber om att få ansluta
med en egen kod (i loggen, med aggregatorns adress), och den aggregatorns
ägare godkänner. `JOIN_KEY` och `UPLINK_TOKEN` skickas bara till din egen
aggregator, och bara din egen kan kalibrera om mottagarna. Tas en adress
bort ur `ALSO_REPORT_TO` slängs det som fortfarande låg i kö till den.

Vill du köra en aggregator för vänners satelliter, se
[aggregator/README.md](../aggregator/README.md): den läggs bakom din egen
HTTPS-reverse proxy eller en Cloudflare Tunnel.

## Fungerar det?

Satelliten har ingen webbsida; tre ställen berättar:

- `docker compose ps` visar den som `healthy` när minst en dongel tar
  emot. Hälsokontrollen skriver varför inte:

  ```bash
  docker compose exec rds-guard python3 -m satellite_health
  ```

- Loggen (`docker compose logs -f rds-guard`): anslutningskoden,
  `approved by the aggregator`, varje dongels kalibrering och en rad per
  händelse. Ungefär 5 sekunder efter att en mottagare startat säger en
  **dongle check** om den verkligen tar emot:

  | Loggrad | Betydelse |
  |---|---|
  | `dongle check: OK: … level −23 dBFS, 103.5M pilot 50 dB; heard 103.5M` | Data i full takt, och dess stationer hörs |
  | `dongle check: no FM station heard on … at gain …` | Den kör, men ingen av dess stationer syns över bruset vid den här gain. En varning: kalibreringen provar ändå alla gain, och nodkortet visar det |
  | `dongle check: too little data from the dongle (x of y MS/s)` | Ett fel: mottagaren stoppas och provas igen om en stund. USB, ström eller en för upptagen dator |
  | `dongle check: the dongle's samples do not change` | Ett fel: tunern eller dess drivrutin ger ingenting |

- Aggregatorns **Admin → Noder**: online eller inte, varje dongels läge,
  gain och ppm, varje stations PS, PI och avkodningstakt (över 5 grp/s är
  bra), och kölängden.

Satelliten sparar levererade inspelningar i `SATELLITE_KEEP_DAYS` (7) dagar
i `rds-data/spool/` och raderar dem sedan; aggregatorn har en egen kopia.

## Inställningar

Satellitens inställningar ligger i `.env` (se
[.env.example](../.env.example) eller, för en satellit på egen hand,
[.env.satellite.example](../.env.satellite.example)):

| Variabel | Standard | Beskrivning |
|----------|---------|-------------|
| `AGGREGATOR_URL` (eller `UPLINK_URL`) | | Aggregatorns adress. Krävs; den gemensamma compose-filen sätter den |
| `JOIN_KEY` | | Samma hemlighet som aggregatorns godkänner satelliten direkt |
| `UPLINK_TOKEN` | | En nodtoken från aggregatorn (*Lägg till nod*, eller importen). Tom = satelliten gör en egen och ber om att få ansluta |
| `ALSO_REPORT_TO` | | Fler aggregatorer att rapportera till, kommaseparerade (se [ovan](#rapportera-till-flera-aggregatorer)) |
| `NODE_NAME` | | Visas i aggregatorn |
| `NODE_LOCATION` | | Var mottagaren står, som `Ort, Län`; ett förslag, aggregatorns Admin har sista ordet |
| `RECEIVERS_FILE` | `/data/receivers.yml` | Mottagarna och deras stationer |
| `RECORD_EVENT_TYPES` | `traffic,emergency` | Händelsetyper som spelas in |
| `MAX_RECORDING_SEC` | `600` | Säkerhetsgräns för en inspelning (högst 1200) |
| `SATELLITE_KEEP_DAYS` | `7` | Dagar att spara levererade inspelningar och händelser |
| `UPLINK_HEARTBEAT_SEC` | `10` | Sekunder mellan statusrapporter |
| `UPLINK_MAX_AGE_HOURS` | `168` | Oskickat som är äldre än så slängs |

Radion ställs inte in i `.env` längre (se [Donglar](#donglar-receiversyml)).
Inställningar som bara den gamla satelliten använde (`RTL_GAIN`,
`PPM_CORRECTION`, `RTL_DEVICE_INDEX`, `PUBLISH_MODE`, `AUDIO_FORMAT`,
`LOCAL_PROCESSING`, …) ignoreras, med en rad i loggen. Transkription,
karta och MQTT ställs in i aggregatorn.
