# RDS Guards uplink-protokoll, version 2

Så här rapporterar en **satellit** till en **aggregator**. Satelliten gör
bara utgående HTTPS-anrop, så den fungerar bakom NAT. Inget på satelliten
behöver nås från internet.

Satelliten skickar bara rådata:

- **händelser**: trafikmeddelanden och VMA, med sitt RDS-sammanhang och
  sina tider
- **ljud**: inspelningen av varje händelse, som OGG/Opus
- **heartbeat**: status för stationer och mottagare var 10:e sekund

Version 2 (v1.0.0) lade till **anslutning**: en satellit utan inställd token
gör en egen och ber om att få ansluta, och aggregatorns ägare godkänner
den. Den lade också till en händelses `receiver`. En aggregator svarar 426
på varje anrop med en annan protokollversion, så satelliter och
aggregatorer uppdateras tillsammans.

Transkriptioner skickas aldrig. Aggregatorn transkriberar ljudet själv.

En satellit med `ALSO_REPORT_TO` talar det här protokollet med var och en
av de aggregatorerna också, som en separat nod: egen token och eget
join-id per aggregator, egen kö, och samma händelser, ljud och heartbeats.
Den skickar `join_key` bara till sin egen aggregator (`AGGREGATOR_URL`) och
kör bara dennas `commands`.

## Gemensamma regler

| | |
|---|---|
| Bassökväg | `{AGGREGATOR_URL}/api/v1/ingest` |
| Autentisering | `Authorization: Bearer <nodtoken>` på varje anrop |
| Protokollheader | `X-RDS-Guard-Protocol: 2` på varje anrop **och varje svar från aggregatorn, även fel** |
| User agent | `rds-guard/<version>` |
| Tider | UTC, ISO 8601 med `Z` (`2026-11-25T10:00:00Z`), eller `null` |
| Omdirigeringar | Följs inte |

Aggregatorn tar alltid med protokollheadern i sina svar. En satellit
behandlar varje svar *utan* den som att det kommer från något annat än
aggregatorn, till exempel en reverse proxy, en felsida från Cloudflare
eller en felaktig adress. Den behåller då posten i kön och försöker igen;
den slänger aldrig data på grund av ett sådant svar.

### Statuskoder

| Status | Betydelse | Satellitens åtgärd |
|---|---|---|
| 2xx | Mottaget | Ta bort posten ur kön |
| 401 | Token saknas eller är okänd | Behåll kön, pausa 5 min, visa "bad token" |
| 403 | Noden avstängd av aggregatorns ägare | Som 401 |
| 404 | Okänd händelse (ljuduppladdning, radering) | Radering: lyckad. Ljud: släng posten |
| 408, 425, 429, 5xx | Tillfälligt | Behåll kön, försök igen med backoff 5 s → 5 min |
| 426 | Protokollheadern saknas eller versionen stöds inte | Behåll kön, pausa 5 min, visa "update needed" |
| Övriga 4xx (409, 413, 415, 422 …) | Posten nekas för gott | Släng posten, logga svarets kropp |

Felkroppar är JSON: `{"error": "<kod>", "detail": "<text>"}`.

### Leverans och ordning

Satelliten lägger varje relevant ändring av en händelse i en lokal utkorg,
i samma databastransaktion som ändringen. Två arbetare skickar den: en för
händelseögonblicksbilder och raderingar, en för ljud, var och en äldst
först, och var och en försöker med sin första post tills den får ett svar.
En ny sändning rapporteras därför medan en tidigare inspelning fortfarande
laddas upp. En väntan inför nytt försök avbryts när något nytt köas.
Följder:

- En händelses ögonblicksbild skickas alltid före händelsens ljud: en
  ljudpost väntar medan en ögonblicksbild eller radering av dess händelse
  ligger före i kön.
- En köad post som är äldre än `UPLINK_MAX_AGE_HOURS` (standard 168) slängs.
- Inget skickas förrän satelliten anslutits; händelser köas under tiden.
- Flera köade ändringar av samma händelse slås ihop till en
  ögonblicksbild, läst från databasen när den skickas.

Alla anrop är idempotenta och säkra att upprepa.

## `POST /join`

Skickas av en satellit som saknar inställd token (`UPLINK_TOKEN` tom). En
gång gör den en egen token (minst 32 tecken) och ett `join_id` (ett UUID
med gemener) och sparar båda. Sedan skickar den det här anropet med
`Authorization: Bearer <sin egen token>`, var 15:e sekund tills den
godkänts. Aggregatorn sparar bara en hash av token; att godkänna
förfrågan gör den hashen till nodens token. Inget hemligt skickas tillbaka,
så ett svar som försvinner på vägen betyder bara att den frågar igen.

Kropp (JSON, högst 64 KiB):

| Fält | Typ | Begränsning |
|---|---|---|
| `join_id` | sträng | UUID med gemener, samma i varje anrop |
| `node_name` | sträng eller null | ≤ 64 tecken, ett förslag på nodens namn |
| `version` | sträng eller null | ≤ 64 tecken |
| `suggested_location` | sträng eller null | ≤ 80 tecken, "Ort, Län" |
| `stations` | array | ≤ 32 poster: `frequency`, `pi`, `ps` (visas för ägaren) |
| `join_key` | sträng | Valfri: godkänner direkt när den är lika med aggregatorns `JOIN_KEY` |

Svar:

- `202 {"status": "pending", "verify": "K7Q-3PD"}`: väntar på ägaren.
  `verify` härleds ur `join_id` (SHA-256, de sex första byten mappade till
  `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, som `XXX-XXX`); satelliten loggar
  samma kod, så att ägaren godkänner rätt satellit.
- `200 {"status": "approved", "node": "<namn>"}`: token är nu en nods
  token, påslagen. Också svaret på varje senare join med den token.
- `403 {"error": "rejected"}`: ägaren avvisade förfrågan, eller `join_key`
  stämmer inte (medvetet samma svar), eller noden är avstängd
  (`node_disabled`).
- `409`: `join_id` skickades först med en annan token.
- `401`: ingen token, eller en kortare än 32 tecken.
- `422`: valideringen misslyckades.
- `429`: för många anrop från den här adressen eller totalt
  (`JOIN_RATE_PER_MIN`), eller för många väntande satelliter
  (`JOIN_MAX_PENDING`).

Väntande och avvisade förfrågningar som inte upprepas på
`JOIN_PENDING_HOURS` (standard 24) glöms bort. En nod som ägaren tagit bort
svarar 401 till sin satellit, som då ber om att få ansluta igen.

## `PUT /events/{event_uid}`

Skapar eller ersätter aggregatorns kopia av en händelse. `event_uid` är ett
UUID med gemener som satelliten skapat.

Kropp (JSON, högst 64 KiB):

| Fält | Typ | Begränsning |
|---|---|---|
| `rev` | heltal | ≥ 0. Ökar vid varje ändring på satelliten |
| `type` | sträng | `traffic` eller `emergency` |
| `state` | sträng | `start`, `update`, `active` eller `end` |
| `pi` | sträng | 1–16 tecken, t.ex. `0xE824` |
| `station_ps` | sträng eller null | ≤ 64 tecken |
| `long_ps` | sträng eller null | ≤ 64 tecken |
| `frequency` | sträng eller null | ≤ 16 tecken, t.ex. `103.3M` |
| `prog_type` | sträng eller null | ≤ 64 tecken |
| `radiotext` | array av strängar | ≤ 50 poster, var och en ≤ 128 tecken |
| `started_at` | tid eller null | |
| `ended_at` | tid eller null | |
| `duration_sec` | heltal eller null | 0–86400 |
| `sent_at` | tid | Satellitens klocka när den skickades |
| `receiver` | sträng eller null | ≤ 32 tecken, vilken av satellitens mottagare (donglar) som hörde den: dess `name` från `receivers.yml`, eller dess serienummer |

Okända fält ignoreras.

Varje `event_uid` är en nods **mottagning**. Aggregatorn slår ihop
mottagningar av samma sändning till en händelse: samma `type` och `pi`,
med start inom `MATCH_WINDOW_SEC` (30) eller medan den pågår, på
aggregatorns klocka (varje nods uppmätta klockavvikelse räknas in). Den
händelsen behåller sin första mottagnings `event_uid`. `409` returneras när
`event_uid` tillhör en annan nod.

Svar:

- `200 {"status": "stored"}`: ögonblicksbilden sparades.
- `200 {"status": "stale"}`: aggregatorn har redan denna `rev` eller en
  nyare, så inget ändrades.
- `409`: `event_uid` tillhör en annan nod.
- `413`: kroppen är större än 64 KiB.
- `422`: valideringen misslyckades.

## `PUT /events/{event_uid}/audio`

Laddar upp en händelses inspelning. Kropp: råa OGG/Opus-byte,
`Content-Type: audio/ogg`, högst 8 MiB. En ny uppladdning ersätter filen.

Svar:

- `200 {"status": "stored"}`
- `404`: ingen sådan händelse för den här noden.
- `413`: filen är för stor.
- `415`: kroppen är inte OGG, dvs. börjar inte med `OggS`.

## `DELETE /events/{event_uid}`

Skickas när satelliten slänger en händelse som för kort (under 10
sekunder), eftersom aggregatorn redan kan ha fått dess start. Lokal
städning, som rensningen efter lagringstiden, skickas **inte** vidare.

Svar:

- `200 {"status": "deleted"}`
- `404`: okänd händelse, vilket satelliten räknar som lyckat.

## `POST /heartbeat`

Skickas var `UPLINK_HEARTBEAT_SEC`:e sekund (standard 10), och tre sekunder
efter start.

Kropp (JSON, högst 64 KiB):

| Fält | Typ | Begränsning |
|---|---|---|
| `node_name` | sträng | ≤ 64 tecken, fritext som satellitens ägare valt |
| `version` | sträng | ≤ 64 tecken |
| `sent_at` | tid | |
| `uptime_sec` | heltal eller null | |
| `receivers` | array | ≤ 8 poster, en per dongel (se nedan) |
| `pipeline` | objekt | `{"state": sträng, "error": sträng eller null}`, var och en ≤ 256 tecken: den sämsta av mottagarna |
| `stations` | array | ≤ 32 poster: `frequency`, `pi`, `ps`, `long_ps`, `prog_type`, `radiotext` (≤ 64 tecken, det som sänds nu; null när stationen varit tyst i `RADIOTEXT_STALE_SEC`, 60 s), `tp`, `ta`, `groups_per_sec`, `groups_total`, alla mottagare tillsammans |
| `queue_depth` | heltal eller null | Poster som väntar i satellitens utkorg |
| `suggested_location` | sträng eller null | ≤ 80 tecken, satellitens `NODE_LOCATION` som "Ort, Län" (t.ex. `Karlstad, Värmlands län`). Aggregatorn placerar nodens meddelanden där om inte ägaren satt en annan plats i Admin. Valfri (`location` läses också) |

Varje post i `receivers`:

| Fält | Typ | Begränsning |
|---|---|---|
| `id` | sträng | ≤ 32 tecken, den `receiver` dess händelser bär |
| `serial` | sträng | ≤ 32 tecken, dongelns serienummer |
| `name` | sträng eller null | ≤ 32 tecken, från `receivers.yml` |
| `state` | sträng | ≤ 32 tecken: `not_started`, `starting`, `running`, `paused` (kalibrerar), `error`, `stopped` |
| `error` | sträng eller null | ≤ 256 tecken |
| `gain`, `ppm` | tal eller null | Används nu |
| `gain_mode`, `ppm_mode` | sträng | `auto` (kalibrerat) eller `manual` (låst i `receivers.yml`) |
| `calibrated_at` | tid eller null | Senaste kalibrering |
| `calibration` | sträng eller null | ≤ 64 tecken: vad kalibreringen gör, eller varför den misslyckades |
| `quality` | objekt | ≤ 8 poster, frekvens → RDS-grupper per sekund vid kalibreringen |
| `stations` | array | ≤ 8 poster (4 på en dongel, 8 på en Airspy med bred `sample_rate:`), som `stations` ovan |

`pipeline` och `stations` upprepar det `receivers` innehåller, för nodkort
som läser den platta formen. Okända fält ignoreras och de valfria kan
saknas.

Svar: `200 {"server_time": "<tid>"}`. Aggregatorn jämför `sent_at` med sin
egen klocka för att visa varje nods klockavvikelse.

Svaret kan också innehålla `commands`, en array med det nodens ägare bett
om i Admin. Varje kommando skickas en gång och glöms sedan av aggregatorn;
satelliten kör varje `id` högst en gång och ignorerar typer den inte
känner till.

| `type` | Fält | Vad satelliten gör |
|---|---|---|
| `recalibrate` | `id` (heltal), `receiver` (dess `id` eller `serial`) | Kalibrerar den mottagarens gain och ppm så snart ingen sändning pågår där; resultatet syns i en senare heartbeat |
