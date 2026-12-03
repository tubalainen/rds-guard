# Plan: leveranssäkerhet för VMA och trafikmeddelanden

Status 2026-12-03: godkänd med förslagen i frågorna 1–5, byggd i en PR som release v1.1.6.
Avvikelse i steg 2: nodens senare slut får flytta sluttiden, eftersom det
nu är det riktiga (satelliten avslutar med `alive_at`), så inget extra fält
behövs på händelsen. Steg 4 lade till pushstatusen `expired` ("För sent –
inte skickad"). Testat med pytest i CI; e2e-scenariot för steg 1 återstår.

## Bakgrund

En genomgång av hela kedjan (satellit, uplink, ingest, aggregatorns lager,
push och webb) 2026-12-03 hittade fyra ställen där ett VMA eller ett
trafikmeddelande kan tappa sitt ljud, sin push eller fastna som pågående.
Allt är läst ur koden, inget är reproducerat: loggarna på docker01 (12 h,
3 trafikmeddelanden, inget VMA) visar inget av det. Därför börjar varje
steg med ett test som fallerar på dagens kod.

Utanför planen, enligt beslut 2026-12-03: att inspelningen buffras som rå
PCM i RAM (342 kB/s per station, cirka 205 MB vid `MAX_RECORDING_SEC=600`)
ändras inte. En satellit hör i praktiken högst 2–3 regionala P4-stationer,
så ett rikstäckande VMA ger högst några hundra MB.

Protokollet ändras inte (fortfarande version 2), så satellit och aggregator
kan uppdateras var för sig.

## Steg 1: VMA och trafikmeddelande delar inte längre inspelningen

**Problemet.** Varje station har en `AudioRecorder`, som både
trafikmeddelandet och VMA:t använder (`satellite/rds_guard.py`,
`RulesEngine._record` och `_stop_recording`):

- TA på, sedan PTY Alarm: `start()` för VMA:t avslutar trafikljudet och
  börjar om. När TA slås av anropar `on_ta_change` `_stop_recording()`, som
  stoppar inspelaren, och då stoppas VMA:ts inspelning fast VMA:t pågår.
- PTY Alarm, sedan TA: trafikmeddelandets `start()` avslutar VMA:ts
  inspelning efter några sekunder. Den är under 10 s och kastas, så VMA:t
  får inget ljud alls.

Inget test täcker TA och Alarm samtidigt.

**Förslaget.** En inspelning per station med flera ägare
(`satellite/audio_recorder.py`):

- `start(event_id)` lägger till en ägare och minns var i bufferten den
  började (byteposition). Pågår redan en inspelning fortsätter den, inget
  avslutas.
- `stop(event_id)` tar bort just den ägaren och sparar
  `buffer[dess start:nu]` som dess klipp (`{event_id}.ogg`, som i dag). När
  ingen ägare är kvar släpps bufferten.
- `RulesEngine` anropar `stop(ann["event_id"])` respektive
  `stop(em["event_id"])` i stället för ett `stop()` utan ägare.
- Taket `MAX_RECORDING_SEC` räknas från den äldsta ägarens start. När det
  nås sparas alla ägares klipp, som i dag.
- Ett klipp under 10 s kastas per ägare, som i dag.

Resultat: trafikmeddelandet får sitt ljud när TA slås av, och VMA:t får hela
sitt eget, i båda ordningarna. RAM-behovet är detsamma som i dag (en buffert
per station).

**Tester** (`tests/test_rules_lifecycle.py` med en falsk inspelare som
registrerar klippens längd och ägare, utan ffmpeg):

- TA på → Alarm → TA av → Alarm av: båda händelserna får ljud, VMA:ts
  klipp täcker hela VMA:t.
- Alarm → TA på → TA av → Alarm av: samma sak.
- Ett kort TA (under 10 s) inne i ett VMA: TA-händelsen raderas, VMA:ts
  inspelning fortsätter.
- `tools/e2e`: ett nytt scenario "VMA under trafikmeddelande" som
  kontrollerar att båda händelserna har ljud i aggregatorns API.

## Steg 2: en sändning blir inte öppen för alltid

**Problemet.** `store.close_lingering_broadcasts` stänger bara en sändning
där minst en mottagning redan har slutat. Hör bara en nod sändningen och
den noden dör mitt i den, är sändningen aktiv för alltid:

- `alert_candidates` kräver `state = 'end'`, så ingen alert och ingen
  trafikpush går ut;
- TA-flaggan i MQTT (`<pi>/traffic/ta`, retain) står kvar på aktiv;
- `_find_broadcast` kan inte slå ihop nästa sändning med den, men den syns
  som pågående i webben.

Dessutom: när satelliten väl startar om, sätter `close_stale_events` slutet
till tiden för omstarten. Det kan ge en varaktighet på flera timmar, och
eftersom `_recompute` tar det senaste slutet flyttas sändningens slut dit.

**Förslaget, aggregatorn** (`aggregator/store.py`, `aggregator/pipeline.py`):

- `close_lingering_broadcasts` stänger också en sändning där varje öppen
  mottagning kommer från en nod som inte hörts av på
  `BROADCAST_NODE_SILENT_SEC` (förslag 600 s, se frågorna). Sluttiden blir
  den tid noden senast hördes av (`last_seen_at`), dock aldrig före
  starten.
- Det loggas en rad per stängd sändning ("ended: node X silent since …"),
  och TA-flaggan nollställs som för de som stängs i dag.
- Alerten går sedan den vanliga vägen: utan ljud väntar den
  `ALERT_AUDIO_WAIT_SEC` och publiceras som `none`.
- Kommer nodens slut senare: sändningen är redan slut och förblir det. Det
  sena slutet får inte flytta `ended_at` framåt för en sändning som
  stängdes på grund av tystnad (fältet `ended_by_silence` på händelsen, eller
  motsvarande, så att `_recompute` vet det).

**Förslaget, satelliten** (`satellite/rds_guard.py`,
`satellite/event_store.py`):

- Var 10:e sekund skriver `_housekeeping` tiden i inställningen
  `alive_at` (en rad, en skrivning per 10 s).
- `close_stale_events` använder `alive_at` som sluttid i stället för tiden
  för omstarten, och sätter `duration_sec`.

**Tester:**

- Aggregatorn: en nod startar en sändning och tystnar. Före
  `BROADCAST_NODE_SILENT_SEC` är den öppen, efter är den slut med sluttiden
  `last_seen_at`. En alert publiceras efter `ALERT_AUDIO_WAIT_SEC`.
- Aggregatorn: nodens sena slut flyttar inte sluttiden.
- Aggregatorn: två noder, den ena tystnar och den andra sänder fortfarande:
  sändningen förblir öppen.
- Satelliten: `close_stale_events` med `alive_at` satt ger den sluttiden och
  rätt `duration_sec`.

## Steg 3: RadioText-listan håller sig inom protokollets gränser

**Problemet.** `RulesEngine.on_radiotext` jämför en ny RadioText bara mot
den senaste, så två texter som växlar läggs till varje gång. Listan har
inget tak. Ingest svarar 422 vid fler än 50 poster, uplinken tolkar det som
nekat för gott (DROP), och då når inte heller slutet aggregatorn. Det leder
till steg 2:s problem, fast noden lever. I dag syns högst 2 texter per
meddelande i loggen, så felet är latent.

**Förslaget:**

- Satelliten lägger bara till en RadioText som inte redan finns i listan
  (ordningen behålls).
- Blir listan ändå längre än 50 behålls de 50 senaste, och det loggas en
  gång per händelse (se frågorna).
- `uplink.build_event_payload` håller sig till protokollets gränser för
  varje fält (radiotext ≤ 50 × 128 tecken, `duration_sec` ≤ 86400, längden
  på strängarna), så att en snapshot aldrig nekas med 422 på grund av
  satellitens egna data.

**Tester:**

- A, B, A, B … under ett TA ger `["A", "B"]`.
- 60 olika texter ger 50 och en loggrad.
- `build_event_payload` med för långa fält ger en payload som
  `ingest.validate_event` godtar (test som använder båda modulerna).

## Steg 4: en push som misslyckas försöks igen

Rättelse mot genomgången: pushen går själv via MQTT
(`notify/<topic>`), så att trafikpushen väntar på MQTT är inget fel i sig.
Felet är ett annat:

**Problemet.** Ett VMA pushas en gång, när starten kommer in
(`notifier.dispatch_async`). Är MQTT inte anslutet just då returnerar
`publish` False, raden loggas som `failed`, och den försöks aldrig igen.
`_notify_after_alert` hoppar sedan över VMA:t eftersom
`store.has_notification` räknar även misslyckade rader. Ett VMA under en
MQTT-omanslutning får alltså ingen push alls. Samma sak för ett
trafikmeddelande om MQTT faller mellan alerten och pushen.

**Förslaget** (`aggregator/notifier.py`, `aggregator/pipeline.py`,
`aggregator/store.py`):

- `has_notification` räknar bara `sent`, `no_match` och `mqtt_off`.
- Sveparen (var 5:e sekund) försöker igen för varje (händelse, regel) som
  bara har `failed`: ett VMA så länge det pågår och 30 minuter efter slutet,
  ett trafikmeddelande inom `ALERT_MAX_DELAY_MIN`. Varje försök loggas med
  en rad; ett lyckat försök loggas som `sent` i push-loggen.
- Samma regel pushas aldrig två gånger för samma händelse (det kontrolleras
  mot `sent` före varje försök).

**Tester:**

- MQTT nere när ett VMA startar: push-loggen får `failed`, och när MQTT är
  uppe igen går pushen ut en gång och loggas som `sent`.
- Ett VMA som pushats (`sent`) pushas inte igen när det slutar.
- Ett försök efter fönstret görs inte.

## Release

Förslag: en PR med alla fyra stegen och en release (nästa lediga
patchversion när det är dags). Båda imagerna ändras. Inga ändringar i
`.env`, `receivers.yml` eller compose, utöver den nya valfria
`BROADCAST_NODE_SILENT_SEC` i aggregatorn. Testnivå: pytest för alla steg,
e2e för steg 1.

## Frågor

1. **Sätter SR TA under ett VMA, och i vilken ordning?** Steg 1 klarar båda
   ordningarna, så svaret ändrar inte lösningen, bara vilket e2e-scenario
   som är viktigast.
2. **Hur länge ska en nod få vara tyst innan dess sändning stängs?**
   Förslag 600 s. Kortare stänger ett meddelande under ett nätverksavbrott
   på några minuter; längre låter TA-flaggan stå kvar längre när en nod
   faktiskt dör.
3. **RadioText över 50 (efter att dubletter tagits bort): de 50 senaste
   eller de 50 första?** Förslag: de senaste. Det borde inte inträffa efter
   att dubletterna tas bort.
4. **Hur länge ska en misslyckad VMA-push försökas igen?** Förslag: så länge
   VMA:t pågår och 30 minuter efter slutet.
5. **En PR och en release, eller en per steg?** Förslag: en.
