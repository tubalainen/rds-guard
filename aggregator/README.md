# RDS Guard Aggregator

Aggregatorn tar emot trafikmeddelanden och VMA från en eller flera
[RDS Guard](../README.md)-satelliter, transkriberar ljudet, placerar
meddelandena på en karta, skickar push och MQTT, och har webbgränssnittet.
Satelliterna kan stå hos dig eller hos vänner på andra orter, var och en
med sin egen RTL-SDR och sin lokala P4-station.

![RDS Guards arkitektur: satelliter skickar händelser och ljud över HTTPS genom din reverse proxy till aggregatorns ingest-API, som sparar dem, transkriberar ljudet och publicerar MQTT-larm](../docs/architecture/rds-guard.architecture.svg)

Diagrammet visar en satellit; hur många som helst kan rapportera till samma
aggregator. En [interaktiv version](../docs/architecture/README.md) länkar
varje komponent till dess källkod.

Satelliterna skickar bara rådata: händelsens metadata (station,
RadioText, tider), det inspelade ljudet (OGG/Opus) och en statusrapport.
Satelliterna har inget eget webbgränssnitt, ingen transkription och ingen
MQTT: allt sådant gör aggregatorn. Protokollet finns i
[docs/uplink-protocol.md](../docs/uplink-protocol.md).

## Vad den gör

- Tar emot händelser, ljud och status från valfritt antal satelliter,
  var och en med sin egen token som kan återkallas när som helst. En ny
  satellit ber om att få ansluta och du godkänner den (eller så godkänner
  en gemensam `JOIN_KEY` den direkt).
- En sändning som hörs av flera satelliter blir **en händelse**:
  transkriberad en gång (den längsta inspelningen), larmad och pushad en
  gång, med varje nod som hörde den och var och ens egen inspelning.
- Transkriberar allt ljud centralt med ElevenLabs Scribe, med den svenska
  KB-Whisper-modellen som följer med som reserv (eller en Whisper-server
  någon annanstans).
- Webbgränssnittet på ditt LAN (på svenska): arkiv, sökning, karta och ett
  lösenordsskyddat **Admin** med pushregler, karta, noder och stationer
  (se [Webbgränssnittet](../docs/webbgranssnitt.md)).
- Ett MQTT-larm per händelse, med transkriptionen, och pushnotiser enligt
  regler, som också kan begränsas till vissa noder (se
  [Push och MQTT](../docs/push-och-mqtt.md)).
- En karta över incidenterna alla noders meddelanden nämnt, med hur säker
  varje plats är och vilken riktning som påverkas (se
  [Kartan](../docs/karta.md)).
- Ett läs-API för andra program.
- Sparar 90 dagars händelser som standard.

## På samma dator som din satellit

För en mottagare hemma behöver du inte den här mappen: repots
`docker-compose.yml` kör satelliten och aggregatorn tillsammans, utan
reverse proxy. Se [Kom igång](../README.md#kom-igång) i huvud-README:n.
Stegen nedan gäller en aggregator på en egen dator som vänners satelliter
rapporterar till över internet.

| Var satelliten står | Dess adress till aggregatorn | Hur den godkänns |
|---|---|---|
| Samma dator (`docker-compose.yml`) | `http://aggregator:8081` på compose-nätverket (sätts åt dig) | Den gemensamma `JOIN_KEY` i `.env`, direkt |
| En annan dator på ditt LAN | `http://<aggregatorns IP>:8081` (i den gemensamma `docker-compose.yml`: avkommentera port 8081) | I **Admin → Noder** (eller `JOIN_KEY`) |
| Över internet | `https://rds.example.com`, via reverse proxy eller tunnel | I **Admin → Noder** |

## Kom igång

Du behöver en Linuxdator med Docker och ett sätt att publicera en port över
HTTPS: en reverse proxy du redan kör (Nginx Proxy Manager, Caddy, Traefik
…) eller en Cloudflare Tunnel.

1. Hämta de två filerna. Du behöver inte klona repot: `docker-compose.yml`
   använder den färdiga imagen
   `ghcr.io/tubalainen/rds-guard-aggregator:latest`.

   ```bash
   mkdir rds-guard-aggregator && cd rds-guard-aggregator
   curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/tubalainen/rds-guard/master/aggregator/docker-compose.yml
   curl -fsSLo .env https://raw.githubusercontent.com/tubalainen/rds-guard/master/aggregator/.env.example
   ```

2. Fyll i `.env`. Det här är inställningarna att titta på; resten har
   fungerande standardvärden (se [Inställningar](#inställningar)):

   | Inställning | Värde |
   |---|---|
   | `ADMIN_PASSWORD` | Lösenordet till Admin. Tomt = Admin är avstängt |
   | `PUBLIC_URL` | Adressen satelliterna ska använda, t.ex. `https://rds.example.com`. Den måste börja med `https://`: satelliter följer inte omdirigeringar |
   | `ELEVENLABS_API_KEY` | Din ElevenLabs-nyckel. Tom = allt ljud transkriberas lokalt |
   | `MQTT_ENABLED`, `MQTT_HOST` … | Bara om du vill ha larm på MQTT (Home Assistant m.fl.) |

3. Hämta imagen och starta. Det är en enda container:

   ```bash
   docker compose pull
   docker compose up -d
   ```

4. Lägg ingest-API:t, port **8081**, på internet (se
   [Publicera ingest-API:t](#publicera-ingest-apit)) och
   [kontrollera att det fungerar](#kontrollera-att-det-fungerar).

5. Öppna webbgränssnittet på **http://din-dator:8080**, logga in under
   **Admin** och skicka adressen till dina vänner (se
   [Lägga till en satellit](#lägga-till-en-satellit)).

Databas, ljud och nedladdade modeller sparas i mappen `aggregator-data`
bredvid `docker-compose.yml`.

Uppdatera senare med `docker compose pull && docker compose up -d` i samma
mapp. `.env` och `aggregator-data` behålls.

Vill du bygga imagen själv i stället behöver du hela repot, eftersom bygget
använder filer utanför den här mappen:
`git clone https://github.com/tubalainen/rds-guard.git`, sedan i
`rds-guard/aggregator`: kopiera `.env.example` till `.env`, avkommentera
`build:` i `docker-compose.yml` och kör `docker compose up -d --build`.

## Publicera ingest-API:t

Aggregatorn lyssnar på två portar, båda vanlig HTTP:

| Port | Vad | Nås från |
|---|---|---|
| `8081` | Ingest-API för satelliter. Svarar bara på `/api/v1/ingest/*`; varje anrop kräver en nodtoken | Internet, via HTTPS |
| `8080` | Webbgränssnitt och läs-API **utan inloggning**; pushregler och noder bakom `ADMIN_PASSWORD` | Bara ditt LAN |

Peka din proxy eller tunnel mot port **8081** och aldrig mot 8080. Inget
extra filter behövs framför: webbgränssnittet och admin-API:t finns inte på
port 8081.

### Alternativ A: en reverse proxy du redan kör

Varje proxy som avslutar HTTPS och skickar vidare till
`http://<docker-dator>:8081` fungerar. Stegen nedan gäller **Nginx Proxy
Manager** med domänen hos Cloudflare; `rds.example.com` står för ditt eget
värdnamn.

**1. Nginx Proxy Manager:** lägg till en **Proxy Host**.

| Flik | Fält | Värde |
|---|---|---|
| Details | Domain Names | `rds.example.com` |
| Details | Scheme | `http` |
| Details | Forward Hostname / IP | Docker-datorns LAN-adress, t.ex. `192.168.1.50` |
| Details | Forward Port | `8081` (aldrig `8080`: det är webbgränssnittet, som saknar inloggning) |
| Details | Cache Assets, Block Common Exploits, Websockets Support | Av; inget av dem behövs |
| SSL | SSL Certificate | Ett certifikat för `rds.example.com`, utfärdat som för dina andra proxy hosts (Let's Encrypt eller ett Cloudflare origin-certifikat) |
| SSL | Force SSL | På |
| SSL | HTTP/2 Support | Valfritt |

Inga custom locations och ingen avancerad konfiguration behövs.

Kör Nginx Proxy Manager i Docker på samma dator är forward-adressen
datorns LAN-adress, inte `127.0.0.1`. Eller lägg båda containrarna i samma
Docker-nätverk och skicka till `rds-guard-aggregator:8081`.

**2. Cloudflare:**

| Var | Inställning |
|---|---|
| DNS | En `A`- eller `CNAME`-post för `rds` som pekar dit dina andra Nginx Proxy Manager-värdar pekar, satt till **Proxied** |
| SSL/TLS | Krypteringsläge **Full (strict)** |
| Bots | Får satelliterna HTTP 403 från Cloudflare, se [Bot-skydd](#bot-skydd) |
| Rate limiting | Valfritt, se [Begränsa anrop](#begränsa-anrop) |

Inget mer behövs: inga page rules, inga cache-inställningar och ingen
tunnel.

På en server med publik adress skulle port 8081 också nås direkt, utan
HTTPS. Stäng den i brandväggen, eller sätt `INGEST_API_BIND` i `.env` till
en adress som bara din proxy når.

### Alternativ B: Cloudflare Tunnel

Inga öppna portar i routern och ingen publik IP-adress behövs.

1. I Cloudflares dashboard: **Zero Trust → Networks → Tunnels → Create a
   tunnel**, typen *Cloudflared*, och kopiera tunnelns token.
2. Lägg till ett **public hostname** på tunneln:
   - Hostname: t.ex. `rds.example.com`
   - Path: `api/v1/ingest/*` (valfritt)
   - Service: `HTTP`, URL `aggregator:8081`
3. Kör `cloudflared`. Kör du inte redan en, lägg till den i
   `docker-compose.yml` under `services:` och lägg
   `CLOUDFLARE_TUNNEL_TOKEN=...` i `.env`:

   ```yaml
     cloudflared:
       image: cloudflare/cloudflared:latest
       restart: unless-stopped
       command: tunnel --no-autoupdate run
       environment:
         - TUNNEL_TOKEN=${CLOUDFLARE_TUNNEL_TOKEN}
   ```

### Kontrollera att det fungerar

Från valfri dator på internet:

```bash
curl -i https://rds.example.com/api/v1/ingest/heartbeat
```

Rätt svar är **HTTP 426** med headern `X-RDS-Guard-Protocol: 2` och
kroppen `{"error": "unsupported_protocol", …}`. Det betyder att anropet
nådde hela vägen till ingest-porten, som vägrade eftersom `curl` inte är en
satellit.

| Svar | Betydelse |
|---|---|
| 426 med `X-RDS-Guard-Protocol: 2` | Allt är anslutet |
| 404 utan den headern, och `https://rds.example.com/` visar webbgränssnittet | Proxyn skickar till port 8080. Ändra till `8081` direkt: webbgränssnittet saknar inloggning |
| 502 eller 504 | Proxyn når inte aggregatorn: kontrollera forward-adress och port, och att containern kör (`docker compose ps`) |
| 403 från Cloudflare | Se [Bot-skydd](#bot-skydd) |
| 521, 525 eller 526 från Cloudflare | Cloudflare når inte proxyn över HTTPS: kontrollera DNS-posten, att port 443 når proxyn, och dess certifikat |

Lägg sedan till en satellit (se [Lägga till en satellit](#lägga-till-en-satellit)).
När dess ägare startat satelliten blir noden grön inom en minut.

### Begränsa anrop

Aggregatorn begränsar anrop per nod (`INGEST_RATE_PER_MIN`). Anrop utan
giltig token avvisas direkt, men begränsas inte per klientadress. Vill du
sätta tak även för dem, lägg en rate limiting-regel för `/api/v1/ingest/`
i Cloudflare eller i din reverse proxy.

### Bot-skydd

Satelliter är program, inte webbläsare. Visar en satellit `uplink offline`
med HTTP 403 från Cloudflare i loggen blockerar Cloudflares bot-skydd den.
Stäng av **Bot Fight Mode** för zonen, eller, på planer som stöder det,
lägg till en WAF-regel som hoppar över bot-kontroller för sökvägar som
börjar med `/api/v1/ingest/`. Satelliter slänger aldrig data på grund av
sådana svar; de behåller den i kön och försöker igen.

## Lägga till en satellit

En satellit behöver bara aggregatorns adress. Den ber om att få ansluta,
och du godkänner:

1. Skicka din vän adressen (`PUBLIC_URL`) och en länk till
   [En satellit på en annan dator](../docs/satelliter.md#en-satellit-på-en-annan-dator).
   Kortfattat lägger de till i sin `.env`:

   ```bash
   AGGREGATOR_URL=https://rds.example.com
   NODE_NAME=Kalle, Karlstad
   NODE_LOCATION=Karlstad, Värmlands län
   ```

2. När satelliten startar dyker den upp under **Admin → Noder → Väntar på
   godkännande**, med sina stationer, föreslagen plats och en kod som
   `K7Q-3PD`. Deras logg visar samma kod: jämför dem, och välj sedan
   **Godkänn** (välj namn och plats) eller **Avvisa**. **Ersätt befintlig
   nod** ger en befintlig nod den nya satellitens token och behåller dess
   historik (t.ex. efter en ominstallation).

3. Inom en minut blir noden grön. Tills du godkänner spelar satelliten in
   som vanligt och köar allt i upp till `UPLINK_MAX_AGE_HOURS` (7 dagar).

**Från kommandoraden** (även när Admin är avstängt, `ADMIN_PASSWORD` tomt):

```bash
docker compose exec aggregator python3 -m aggregator.nodes pending
```

```bash
docker compose exec aggregator python3 -m aggregator.nodes approve K7Q-3PD --name "Kalle" --location "Karlstad, Värmlands län"
```

`reject K7Q-3PD` avvisar en. En förfrågan som inte upprepas på 24 timmar
glöms bort.

**`JOIN_KEY`:** en satellit som skickar samma hemlighet som aggregatorns
`JOIN_KEY` godkänns direkt. Använd den för dina egna satelliter (huvudrepots
`docker-compose.yml` delar en `.env`); ge den inte till någon du inte ändå
skulle godkänna.

**En token i stället:** *Admin → Noder → Lägg till nod* (eller `nodes add
"Kalle, Karlstad"`) skapar en nod med en token, som visas en gång, för
`UPLINK_TOKEN` på satelliten. Andra kommandon: `list`, `rotate`,
`disable`, `enable`, `remove`. Bara en hash av varje token sparas.

`NODE_LOCATION` ("Ort, Län") är hur aggregatorn vet var en nods meddelanden
kommer ifrån; utan den placeras de inte på kartan. Du kan
sätta eller rätta platsen själv under **Admin → Noder → Ändra plats**; den
vinner över den plats noden föreslår.

## En sändning, flera satelliter

När flera satelliter (eller mottagare) hör samma sändning skickar var och
en sin egen mottagning, och aggregatorn slår ihop dem till en händelse:
samma typ och PI, med start inom `MATCH_WINDOW_SEC` (30 s) eller medan den
pågår, på aggregatorns klocka (varje nods klockavvikelse räknas in).

- **En transkription:** när varje mottagning skickat sin inspelning,
  eller `BEST_AUDIO_WAIT_SEC` (10 s) efter den första, transkriberas den
  längsta. Med en mottagning väntar den inte. Varje nods inspelning kan
  spelas upp i händelsens vy (*Hörd av*).
- **Ett larm och en push.** `node` i larmet är noden vars inspelning
  transkriberades, och `nodes` listar varje nod som hörde den. Pushregler
  begränsade till en nod, och sökningens nodfilter, matchar varje sändning
  den noden hörde.
- **Inga sändningar som hänger kvar:** den slutar när alla mottagningar
  slutat, eller `BROADCAST_END_GRACE_SEC` (120 s) efter att en gjorde det,
  om en annan nod tystnat. Har ingen mottagning slutat och alla dess noder
  varit tysta i `BROADCAST_NODE_SILENT_SEC` (600 s), till exempel för att
  satelliten dog mitt i sändningen, slutar den när noden senast hördes av.
  Skickar noden sitt slut senare gäller det i stället.
- Tas en nod bort behålls de sändningar som andra noder också hörde.

## Inställningar

Alla inställningar finns i `.env`; se [.env.example](.env.example). I den
gemensamma `.env` (repots `docker-compose.yml`) har några ett
`AGGREGATOR_`-namn: `AGGREGATOR_UI_PORT` och `AGGREGATOR_UI_BIND` i stället
för `WEB_UI_PORT`/`WEB_UI_BIND`, `AGGREGATOR_WEB_UI_URL` för `WEB_UI_URL`,
`AGGREGATOR_RETENTION_DAYS` för `EVENT_RETENTION_DAYS`, och
`AGGREGATOR_MQTT_TOPIC_PREFIX`, som går före `MQTT_TOPIC_PREFIX`.

| Variabel | Standard | Beskrivning |
|---|---|---|
| `PUBLIC_URL` | | Adressen satelliterna använder; visas i deras inställningsrader |
| `WEB_UI_URL` | | Webbgränssnittets adress på ditt nätverk. När den är satt länkar pushmeddelanden till händelsen |
| `NOTIFY_TIMEZONE` | `Europe/Stockholm` | Tidszon för dagar och tider i pushregler |
| `ADMIN_PASSWORD` | *(tom)* | Lösenord till **Admin**. Tomt stänger av Admin, och reglerna kan inte ändras |
| `WEB_UI_BIND` / `WEB_UI_PORT` | `0.0.0.0` / `8080` | Var webbgränssnittet publiceras på datorn. Använd `127.0.0.1` på en server med publik adress |
| `INGEST_API_BIND` / `INGEST_API_PORT` | `0.0.0.0` / `8081` | Var ingest-API:t publiceras på datorn: adressen och porten din reverse proxy skickar till |
| `PUID` / `PGID` | `10001` / `10001` | Användare och grupp som äger filerna i `aggregator-data` och som servern kör som |
| `EVENT_RETENTION_DAYS` | `90` | Radera händelser och ljud äldre än så |
| `TRANSCRIPTION_ENGINE` | `elevenlabs` | `elevenlabs` (lokal reserv; kör som `local` utan `ELEVENLABS_API_KEY`), `local`, `remote` eller `none` |
| `TRANSCRIPTION_LANGUAGE` | `sv` | Whispers språk |
| `TRANSCRIPTION_MODEL` | *(auto)* | Lokal modell; tom = medföljande KB-Whisper small (strict) för svenska, annars `small` |
| `TRANSCRIPTION_PROMPT` | | Valfri ordlista till Whisper (ortnamn, vägnummer) |
| `TRANSCRIPTION_BEAM_SIZE` | `5` | Beam-bredd; `1` går fortare på CPU |
| `TRANSCRIPTION_CPU_THREADS` | `0` | CPU-trådar, `0` = automatiskt |
| `TRANSCRIPTION_DEVICE` | `cpu` | `cpu` eller `cuda` |
| `ELEVENLABS_API_KEY` / `ELEVENLABS_MODEL` / `ELEVENLABS_KEYTERMS` | / `scribe_v3` / | ElevenLabs Scribe för `elevenlabs` |
| `TRANSCRIPTION_FALLBACK` | `local` | Vid fel från ElevenLabs: `local` eller `none` |
| `WHISPER_REMOTE_URL` | | ASR-server för `remote` |
| `GEO_ENGINE` | `claude` | Kartmotor: `claude` (regler som reserv; kör som `rules` utan nyckel), `rules` (lokal, gratis) eller `none` |
| `ANTHROPIC_API_KEY` | | Claude-nyckel till kartmotorn |
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Claude-modell |
| `TRANSCRIPTION_PLACE_NAMES` | `true` | Ge transkriberingen nodens lokala ortnamn (ElevenLabs keyterms, ungefär 20 % mer per klipp; Whisper-prompt) |
| `TRAFIKVERKET_API_KEY` | | Valfri, gratis nyckel till Trafikverkets öppna API, används runt varje nod med plats: exakta platser, tidslinje och push-uppdateringar för incidenter radion talat om, och ett kartlager för resten (se [Trafikverket](../docs/karta.md#trafikverket)) |
| `TRAFIKVERKET_RADIUS_KM`, `TRAFIKVERKET_POLL_SEC` | `150`, `60` | Avstånd runt varje nod, sekunder mellan anrop |
| `MQTT_ENABLED` | `false` | Publicera på MQTT |
| `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASSWORD` | | Broker |
| `MQTT_TOPIC_PREFIX` | `rds-aggregator` | Prefix för alla ämnen (den gemensamma `.env` sätter `rds`) |
| `ALERT_AUDIO_WAIT_SEC` | `90` | När en händelse slutat, vänta så länge på dess ljud |
| `ALERT_TRANSCRIPTION_WAIT_SEC` | `300` | När ljudet kommit, vänta så länge på transkriptionen |
| `ALERT_MAX_DELAY_MIN` | `60` | Händelser som slutade längre sedan (levererade sent efter ett avbrott) sparas men larmas inte |
| `NODE_OFFLINE_SEC` | `120` | En nod räknas som offline efter så lång tid utan heartbeat |
| `INGEST_RATE_PER_MIN` / `INGEST_BURST` | `120` / `60` | Anropsbudget per nod |
| `JOIN_KEY` | | En satellit med samma `JOIN_KEY` godkänns direkt. Tom: varje ny satellit väntar på godkännande |
| `JOIN_RATE_PER_MIN` / `JOIN_MAX_PENDING` / `JOIN_PENDING_HOURS` | `12` / `20` / `24` | Anslutningsförfrågningar per adress (och totalt) per minut, högst antal väntande satelliter, timmar en förfrågan sparas |
| `TRUSTED_PROXIES` | | Din reverse proxys adress(er), kommaseparerade: då anger `X-Forwarded-For` klienten för anslutningsgränsen |
| `MATCH_WINDOW_SEC` | `30` | Mottagningar som startar så nära varandra är en sändning (se [ovan](#en-sändning-flera-satelliter)) |
| `BEST_AUDIO_WAIT_SEC` | `10` | Vänta så länge på fler inspelningar av en sändning innan den längsta transkriberas |
| `BROADCAST_END_GRACE_SEC` | `120` | En sändning slutar så länge efter att en av dess mottagningar slutat |
| `BROADCAST_NODE_SILENT_SEC` | `600` | En sändning som bara hålls öppen av noder som tystnat slutar när ingen av dem hörts av på så här länge |

Den svenska KB-Whisper-modellen följer med i imagen, så lokal
transkription kräver ingen nedladdning. En modell du anger med
`TRANSCRIPTION_MODEL` laddas ner en gång till datamappen.

I början av loggen står om ElevenLabs-nyckeln fungerar, och varje
transkription anger motorn som gjorde den:
`docker compose logs aggregator | grep -i elevenlabs`.

## MQTT-ämnen

```
rds-aggregator/alert                         # Ett meddelande per färdig händelse (se nedan)
rds-aggregator/notify/{ämne}                 # Pushmeddelanden från dina regler
rds-aggregator/trafikverket/update           # Trafikverkets uppdatering av en incident radion talat om
rds-aggregator/{pi}/traffic/ta               # TA aktiv true/false (retained)
rds-aggregator/{pi}/{typ}/transcription      # Senaste transkription per station (retained)
rds-aggregator/nodes/{nod}/status            # Nod online/offline (retained)
rds-aggregator/aggregator/status             # Aggregatorn online/offline (retained, last will)
```

`rds-aggregator` är `MQTT_TOPIC_PREFIX`. `alert` har fälten `event_type`
(`traffic_announcement` eller `emergency_broadcast`), `state`, `station`,
`frequency`, `started`, `ended`, `duration_sec`, `radiotext`,
`audio_available`, `transcribed_text`, `transcription_status`, `event_id`,
`timestamp`, `locations` (kartans platser), `node.name` (vars inspelning
transkriberades) och `nodes` (varje nod som hörde den). Det publiceras en
gång per händelse, när transkriptionen är klar eller väntetiderna ovan
gått ut, och aldrig två gånger, även över omstarter. `{nod}` är nodens namn
med små bokstäver, å/ä/ö som a/a/o och andra tecken som `-`. Pushformatet
och exempel för Home Assistant finns i
[Push och MQTT](../docs/push-och-mqtt.md).

## Läs-API (LAN)

| Endpoint | Beskrivning |
|---|---|
| `GET /api/v1/events` | Händelser, nyast först. Parametrar: `type`, `pi`, `node`, `since`, `q` (ord i RadioText/transkription), `from`/`to` (starttid UTC), `active` (`1`/`0`), `limit` (≤ 200), `offset` |
| `GET /api/v1/calendar` | Lätta rader för hela lagringsperioden |
| `GET /api/v1/events/active` | Pågående händelser |
| `GET /api/v1/events/{event_uid}` | En händelse, med `nodes` och `receptions` (varje nods start, slut och inspelning) |
| `GET /api/v1/audio/{event_uid}.ogg` | Ljud (den transkriberade inspelningen) |
| `GET /api/v1/audio/reception/{uid}.ogg` | En nods egen inspelning av en sändning |
| `GET /api/v1/stations` | Stationer som hörts, med noderna som rapporterat dem |
| `GET /api/v1/incidents` | Incidenter för kartan, med noderna som hört dem. Parametrar: `hours` (standard 12), `history=1` (alla sparade, plus hur långt placeringen av äldre meddelanden kommit) |
| `POST /api/v1/incidents/backfill` | Placera meddelanden som sparades innan kartan fanns (en gång, i bakgrunden; JSON-kropp `{}`). Meddelanden från noder utan `NODE_LOCATION` väntar tills noden rapporterar en |
| `GET /api/v1/incidents/{id}` | En incident |
| `GET`\|`POST /api/v1/incidents/rebuild` | Om kartan kan byggas om, och bygg om den (*Bygg om kartan*; kräver Admin-inloggning) |
| `PATCH /api/v1/station-settings` | En stations namn och område (*Admin → Stationer*; kräver Admin-inloggning) |
| `GET /api/v1/trafikverket` | Trafikverkets avvikelser nära noderna, med deras versioner. Parametrar: `hours` (standard 12), `layer=1` (bara kartlagrets) |
| `GET /api/v1/status` | Aggregatorns status |
| `GET /api/v1/admin/session`, `POST /api/v1/admin/login`\|`logout` | Admin-inloggning (sessionscookie) |
| `GET /api/v1/nodes` | Noder med status (kräver Admin-inloggning, liksom alla `/api/v1/nodes*`) |
| `POST /api/v1/nodes` | `{"name": "…"}` → nod, token och inställningsrader |
| `POST /api/v1/nodes/{id}/rotate` | Ny token |
| `POST /api/v1/nodes/{id}/recalibrate` | Kalibrera om en mottagare (*Kalibrera om*), skickas med nästa heartbeat |
| `PATCH /api/v1/nodes/{id}` | `{"enabled": true\|false}` och/eller `{"location": "Ort, Län"\|null}` |
| `GET /api/v1/nodes/pending` | Satelliter som väntar på godkännande |
| `POST /api/v1/nodes/pending/{id}/approve`\|`reject` | `{"name", "location", "replace_node_id"}` (alla valfria) |
| `DELETE /api/v1/nodes/{id}` | Ta bort nod och dess händelser |
| `GET /api/v1/notify` | Pushregler och MQTT-anslutningen (kräver Admin-inloggning, liksom alla `/api/v1/notify*`) |
| `POST /api/v1/notify/rules`, `PUT`/`DELETE /api/v1/notify/rules/{id}` | Ändra pushregler |
| `POST /api/v1/notify/preview` | Prova en regel mot den sparade historiken |
| `POST /api/v1/notify/test` | Skicka ett testmeddelande |
| `GET /api/v1/notify/log` | Senaste pushmeddelanden |

Skrivande anrop måste skicka `Content-Type: application/json` och, från en
webbläsare, komma från samma origin.

## Säkerhet

- Bara port 8081 är tänkt för internet, och den svarar bara på
  `/api/v1/ingest/*`. Varje anrop där kräver en nodtoken, och en nod kan
  bara ändra sina egna händelser.
- Allt en satellit skickar valideras och längdbegränsas; ljud måste vara
  OGG, högst 8 MiB, och sparas under ett namn aggregatorn väljer.
- Admin (pushregler, karta, noder, stationer) ligger bakom ett lösenord,
  `ADMIN_PASSWORD`. Arkivet, sökningen och läs-API:t har **ingen
  inloggning**. Håll port 8080 på ditt LAN.
- Servern kör som en oprivilegierad användare. Containern startar som root
  bara för att göra mappen `aggregator-data` skrivbar för den användaren,
  och släpper root innan den öppnar databasen eller lyssnar på en port.

## Importera en satellits historik

En RDS Guard till och med v0.10 (dess `events.db`): dess händelser, ljud,
transkriptioner, karta och pushregler kan kopieras in i aggregatorn, som en
nods händelser:

```bash
docker compose exec aggregator python3 -m aggregator.import_satellite /import/events.db /import/audio --node "Kalle, Karlstad"
```

Montera satellitens datamapp skrivskyddat på `/import` (huvudrepots
`docker-compose.yml` gör det). Noden skapas om den inte finns, och dess
inställningsrader skrivs ut. Inget transkriberas eller pushas igen;
händelser aggregatorn redan har (t.ex. från uplinken) hoppas över, så det
kan köras igen; `--dry-run` visar vad det skulle göra. Mer i
[Drift och felsökning](../docs/drift.md#importera-en-äldre-installations-historik).

## Transkribera arkivet igen

```bash
docker compose exec aggregator python3 -m aggregator.retranscribe
```

visar hur många inspelningar det finns och vad det skulle kosta; `--yes`
gör det, äldst först, med aggregatorns motor och varje nods ortnamn
(`--limit 5`, `--since 2026-11-20`, `--node "Kalle"`, `--engine local`).
ElevenLabs kostar ungefär 2–3 öre per meddelande; lokalt är gratis. Den
skriver en rad per meddelande. Bygg sedan om kartan: **Admin → Karta →
Bygg om kartan**.

## Drift

```bash
docker compose logs -f aggregator                      # loggar
docker compose pull && docker compose up -d            # uppdatera
docker compose exec aggregator python3 -m aggregator.nodes list
```

Data (databas, ljud, nedladdade Whisper-modeller) ligger i mappen
`aggregator-data` bredvid `docker-compose.yml`. Säkerhetskopiera genom att
stoppa containern och kopiera mappen.

### Uppgradera från v0.2.3 eller äldre

Till och med v0.2.3 startade compose-filen också nginx (och eventuellt
`cloudflared`), och data låg i en Docker-volym. Så här går du över till
uppsättningen med en container:

1. I mappen du kör aggregatorn från, byt `docker-compose.yml` mot den nya
   (behåll `.env`):
   `curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/tubalainen/rds-guard/master/aggregator/docker-compose.yml`.
   Är mappen en klon av repot gör `git pull` samma sak. I `.env` används
   inte längre `NGINX_BIND` / `NGINX_PORT`.
2. Stoppa aggregatorn och ta bort nginx- och `cloudflared`-containrarna:
   `docker compose down --remove-orphans`. Datavolymen behålls.
3. Kopiera data från volymen till mappen. Volymen heter normalt
   `aggregator_aggregator-data`; kontrollera med `docker volume ls`:

   ```bash
   mkdir -p aggregator-data
   docker run --rm -v aggregator_aggregator-data:/from -v "$PWD/aggregator-data":/to alpine cp -a /from/. /to/
   ```

4. Starta igen: `docker compose pull && docker compose up -d`. Noder,
   tokens och händelser behålls.
5. Peka din reverse proxy eller tunnel mot aggregatorns port `8081` i
   stället för nginx (se [Publicera ingest-API:t](#publicera-ingest-apit)).
   En tunnel som pekade på `nginx:8080` behöver nu en egen `cloudflared`
   (alternativ B) och service-URL:en `aggregator:8081`.
6. När allt fungerar, ta bort den gamla volymen:
   `docker volume rm aggregator_aggregator-data`
