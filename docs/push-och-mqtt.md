# Push, MQTT och Home Assistant

Bara aggregatorn publicerar på MQTT. Den skickar dels färdiga
pushmeddelanden enligt regler du ställer in i webbgränssnittet, dels
händelser och status för egna automationer.

- [Pushnotiser](#pushnotiser)
- [Meddelandet](#meddelandet)
- [Home Assistant: pushnotis till mobilen](#home-assistant-pushnotis-till-mobilen)
- [MQTT-ämnen](#mqtt-ämnen)
- [Home Assistant: sensorer och larm](#home-assistant-sensorer-och-larm)

Ställ in brokern i `.env` och starta om containrarna så att de läser den:

```bash
MQTT_ENABLED=true
MQTT_HOST=192.168.1.100
# MQTT_PORT=1883
# MQTT_USER=
# MQTT_PASSWORD=
MQTT_TOPIC_PREFIX=rds
```

```bash
docker compose up -d --force-recreate
```

## Pushnotiser

Varje färdig händelse provas mot reglerna under **Admin → Aviseringar**.
För varje regel som matchar publiceras ett färdigt meddelande på
`rds/notify/<regelns ämne>`, som Home Assistant, Node-RED eller liknande
kan skicka vidare till en mobil.

En regel läses som en mening: *när* ett trafikmeddelande och/eller VMA
sänds på *de här stationerna* (eller hörs av *de här noderna*), *och*
texten nämner *något av de här orden*, *de här dagarna* och *mellan de här
tiderna*, *skicka* till det här ämnet med den här prioriteten. Orden söks i
RadioText och transkriptionen. Varje ändring provas direkt mot den sparade
historiken ("regeln skulle ha skickat 31 pushar de senaste 30 dagarna"),
och *Skicka test* skickar ett påhittat meddelande. En sökning under **Sök**
kan göras om till en regel med ett klick (*Bevaka*).

- Trafikmeddelanden provas när sändningen är slut och transkriptionen är
  klar (eller har tagit för lång tid), så nyckelord matchar även det som
  sades.
- VMA pushas så fort sändningen börjar.
- En push som inte gick fram (brokern inte ansluten just då) skickas igen
  när brokern är tillbaka, en gång per regel: ett VMA så länge det pågår och
  30 minuter efter, ett trafikmeddelande inom `ALERT_MAX_DELAY_MIN`. Är det
  för sent står den som *För sent – inte skickad* i loggen.
- En ny installation börjar med två regler: **VMA** (`rds/notify/vma`,
  kritisk) och **Trafik** (`rds/notify/trafik`, alla trafikmeddelanden).
- Reglerna sparas i aggregatorns databas (`aggregator-data/aggregator.db`);
  brokern ställs in i `.env`. Utan MQTT skickas inget, men regler kan ändå
  skapas och provas.
- Dagar och tider i reglerna gäller `NOTIFY_TIMEZONE`
  (`Europe/Stockholm`).

## Meddelandet

```json
{
  "title": "Trafik: Kö Essingeleden norrut",
  "message": "Två bilar har kört ihop vid Stora Essingen. Ett körfält är avstängt.",
  "priority": "normal",
  "event_type": "traffic",
  "rule": {"id": 3, "name": "Pendling"},
  "matched_keywords": ["Essingeleden"],
  "station": {"pi": "0xE203", "ps": "P4 Sthlm", "name": "P4 Stockholm"},
  "frequency": "103.3M",
  "started": "2026-11-24T16:12:04Z",
  "duration_sec": 64,
  "event_id": "4f0c2a9e-…",
  "url": "https://rds.example.se/#/event/4f0c2a9e-…",
  "audio_url": "https://rds.example.se/api/v1/audio/4f0c2a9e-….ogg",
  "test": false,
  "timestamp": "2026-11-24T16:13:20Z"
}
```

`url` och `audio_url` är `null` utan `AGGREGATOR_WEB_UI_URL`
(`WEB_UI_URL` för en aggregator på egen hand).

Med `TRAFIKVERKET_API_KEY` skickas Trafikverkets senare uppdateringar av en
incident vars meddelande pushats till samma ämne, med `event_type`
`traffic_update` (se [Trafikverket](karta.md#trafikverket)):

```json
{
  "title": "Trafik, uppdatering: E18 Bergviksmotet",
  "message": "Bärgning pågår. Beräknas klart 14:30.",
  "priority": "normal",
  "event_type": "traffic_update",
  "rule": {"id": 2, "name": "Trafik"},
  "event_id": "4f0c2a9e-…",
  "incident_id": 56,
  "url": "https://rds.example.se/#/karta?i=56",
  "trafikverket": {"id": "SE_STA_TRISSID_1_123", "type": "Olycka",
                   "severity": "Stor påverkan", "ended": false, "web_link": null},
  "test": false,
  "timestamp": "2026-11-24T16:40:02Z"
}
```

## Home Assistant: pushnotis till mobilen

```yaml
automation:
  - alias: "RDS Guard push"
    triggers:
      - trigger: mqtt
        topic: "rds/notify/#"
    actions:
      - action: notify.mobile_app_din_telefon
        data:
          title: "{{ trigger.payload_json.title }}"
          message: "{{ trigger.payload_json.message }}"
          data:
            url: "{{ trigger.payload_json.url }}"          # iPhone
            clickAction: "{{ trigger.payload_json.url }}"  # Android
```

## MQTT-ämnen

```
rds/alert                          # Ett meddelande per färdig händelse, med transkriptionen
rds/notify/{ämne}                  # Pushmeddelanden från dina regler
rds/trafikverket/update            # Trafikverkets uppdatering av en incident radion talat om
rds/{pi}/traffic/ta                # TA aktiv true/false (retained)
rds/{pi}/{typ}/transcription       # Senaste transkription per station (retained)
rds/nodes/{nod}/status             # Satellit online/offline (retained)
rds/aggregator/status              # Aggregatorn online/offline (retained, last will)
```

`rds` är `MQTT_TOPIC_PREFIX` (`AGGREGATOR_MQTT_TOPIC_PREFIX` går före om
den är satt). En aggregator på egen hand har `rds-aggregator` som
standard. Alla fält finns i
[aggregator/README.md](../aggregator/README.md#mqtt-ämnen).

`rds/alert` publiceras en gång per händelse, när transkriptionen är klar
eller väntetiderna gått ut, och aldrig två gånger, även över omstarter.
`event_type` är `traffic_announcement` eller `emergency_broadcast`, `event_id` är
händelsens uid, tider slutar på `Z`, och `node`, `nodes` (vilka som hörde
den) och kartans `locations` finns med.

## Home Assistant: sensorer och larm

Ett trafikmeddelande som binär sensor (byt PI mot din stations, den syns
under **Admin → Stationer**):

```yaml
mqtt:
  binary_sensor:
    - name: "P4 trafikmeddelande"
      state_topic: "rds/0xE824/traffic/ta"
      value_template: "{{ value_json.active }}"
      payload_on: true
      payload_off: false
      device_class: problem
```

En notis med transkriptionen när meddelandet är slut:

```yaml
automation:
  - alias: "Trafikmeddelande med transkription"
    triggers:
      - trigger: mqtt
        topic: "rds/alert"
    conditions:
      - condition: template
        value_template: "{{ trigger.payload_json.event_type == 'traffic_announcement' }}"
    actions:
      - action: notify.mobile_app_din_telefon
        data:
          title: "Trafikmeddelande på P4"
          message: >
            {% if trigger.payload_json.transcribed_text %}
              {{ trigger.payload_json.transcribed_text }}
            {% else %}
              Trafikmeddelande ({{ trigger.payload_json.duration_sec }} s, ingen transkription)
            {% endif %}
```

Oftast räcker pushreglerna ovan; `rds/alert` är till för automationer som
vill ha allt.
