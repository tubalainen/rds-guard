# Kartan, transkriptionen och vad det kostar

Aggregatorn gör om varje trafikmeddelande till text och placerar det på en
karta. Allt det här går lokalt och gratis på CPU; ElevenLabs och Claude är
valfria betaltjänster som gör det bättre.

- [Kartan](#kartan)
- [Historik](#historik)
- [Trafikverket](#trafikverket)
- [Hur det fungerar och vad det kostar](#hur-det-fungerar-och-vad-det-kostar)
- [Mät hur bra det blir](#mät-hur-bra-det-blir)
- [Transkribera de sparade meddelandena igen](#transkribera-de-sparade-meddelandena-igen)
- [Ortnamn och vägar](#ortnamn-och-vägar)

![Kartan med incidenter, osäkerhetscirklar och Trafikverkets lager](screenshots/karta.png)

## Kartan

Sidan **Karta** visar var de senaste 12 timmarnas trafikmeddelanden
handlar om, utläst ur vad uppläsaren sa ("E18 i Karlstad, i höjd med
Bergviksmotet, i riktning mot Grums"):

- en **nål** för varje incident, som bleknar med åldern och försvinner
  efter 12 timmar
- en **röd cirkel** runt den: ju större, desto osäkrare plats (en trafikplats
  ±500 m, en by ±1–2 km, "mellan A och B" halva avståndet mellan dem, en
  stad ensam ±5 km; orter som bara *hörts* rätt men inte stavats rätt gör
  den hälften större; osäkrare än ±25 km visas inte)
- en **pil** för den riktning som påverkas ("i riktning mot Grums"), en
  dubbelpil när båda gör det, ingen när meddelandet inte säger något
- **grå** när ett senare meddelande säger att vägen är öppen igen

Med fler än en station väljer *Alla stationer* ovanför kartan en av dem,
och varje incident visar vilka stationer som nämnt den. En stations
meddelanden läses runt dess område (Admin → Stationer), så ett
Örebromeddelande som hörs i Karlstad hittar orterna i Örebro län.

Flera meddelanden om samma incident uppdaterar en och samma nål. Varje
händelsekort visar sina platser, och varje händelsesida har en liten karta.

Kartbilderna kommer från `tile.openstreetmap.org` och laddas av din
webbläsare.

## Historik

Kryssa i **Visa historiska händelser** för att se alla sparade incidenter
(`AGGREGATOR_RETENTION_DAYS`), inte bara de senaste 12 timmarna. Incidenter
äldre än 12 timmar är lila, och listan grupperas per dag. En incident blir
historisk av sig själv när 12 timmar gått sedan den sist nämndes. Valet
sparas i webbläsaren. En platsetikett på en äldre händelse öppnar kartan
med historiken påslagen.

Första gången placeras meddelanden som sparades innan kartan fanns (före
v0.5.0, eller medan noden saknade plats) ut på kartan, en gång, i
bakgrunden; kartan visar hur långt den kommit. Var och en placeras som vid
sändningstillfället, så meddelanden om samma incident blir en nål den
dagen. Samma motor som för nya meddelanden används: med Claude påslaget
(`GEO_ENGINE=claude` och en nyckel) kostar det ungefär 1–3 öre per sparat
meddelande (några kronor för några hundra), annars den kostnadsfria
regelmotorn. Inga push- eller MQTT-larm skickas för dem.

**Admin → Karta → Bygg om kartan** placerar alla meddelanden på nytt, med
vägarna och Trafikverkets platser.

## Trafikverket

Med en gratis nyckel till Trafikverkets öppna API (`TRAFIKVERKET_API_KEY`,
från [data.trafikverket.se](https://data.trafikverket.se/)) använder kartan
också Trafikverkets egen trafikinformation runt varje satellit: olyckor,
hinder, begränsningar, trafikmeddelanden och viktig trafikinformation
(vägarbeten och färjor lämnas utanför). Den hämtas varje minut, bara det
som ändrats sedan förra anropet.

- **Exakt plats.** När Trafikverket rapporterar den incident radion talade
  om flyttas nålen till Trafikverkets punkt (±300 m) och den berörda
  vägsträckan ritas ut. De matchas på väg, avstånd (inom cirkeln plus
  1,5 km), tid (Trafikverket publicerade den högst 45 minuter efter
  sändningen, och den hade inte avslutats 30 minuter innan) och slag
  (olycka, hinder, arbete). Planerade vägarbeten matchas aldrig mot ett
  meddelande om en olycka. Det fungerar åt båda hållen: publicerar
  Trafikverket efter radion länkas incidenten då.
- **Uppdateringar som radion inte sänder.** Popupen och händelsesidan visar
  en **tidslinje** med radions omnämnanden och Trafikverkets uppdateringar
  ("Bärgning pågår", nytt beräknat slut, påverkan, borttagen). Nålen ligger
  kvar så länge Trafikverket säger att incidenten pågår, och blir grå när
  Trafikverket avslutar den.
- **Push-uppdateringar.** När en incidents radiomeddelande pushats av en
  regel skickas Trafikverkets senare uppdateringar till samma regel
  ("Trafik, uppdatering: E18 Bergviksmotet" – "Bärgning pågår. Beräknas
  klart 14:30."): ny text, påverkan, begränsning eller beräknat slut, högst
  var tionde minut per incident, och alltid när den avslutas.
- **Ett eget lager.** Kryssa i **Trafikverkets övriga händelser** för att
  också se Trafikverkets aktuella olyckor och hinder som radion inte nämnt
  (trianglar, färgade efter påverkan, med vägsträckan streckad). Andra
  avvikelser visas bara när påverkan är stor och de inte är vägarbeten.

Ingen AI är inblandad och det kostar inget per meddelande. Utan nyckeln
fungerar allt som förut.

**Varför länkades ett meddelande, eller inte?** Varje placerat meddelande
sparar skälet i sin incident (`trv_note` i `/api/v1/incidents`) och i
loggen: avvikelsen det länkades till och varför, eller de tre närmaste
avvikelserna och vad som stoppade var och en (en annan väg, för långt bort,
publicerad för sent, ett annat slags incident, …). Eftersom Trafikverket
bara sparar borttagna avvikelser i 24 timmar är det så en miss kan utredas
i efterhand:

```bash
docker compose logs aggregator | grep "Trafikverket: incident"
curl -s 'http://localhost:8080/api/v1/incidents?hours=168' | python3 -c 'import json,sys; [print(i["label"], "|", i.get("trv_note")) for i in json.load(sys.stdin)["incidents"]]'
```

## Hur det fungerar och vad det kostar

| Steg | Alltid tillgängligt, lokalt och gratis | Valfri betaltjänst |
|---|---|---|
| Tal till text | KB-Whisper på CPU | ElevenLabs Scribe |
| Höra ortnamn rätt | Lokala ortnamn i Whisper-prompten | Samma namn som ElevenLabs keyterms |
| Läsa meddelandet: väg, platser, riktning, öppet igen? | Regler för hur P4:s trafikredaktion formulerar sig | Claude, som också rättar felhörda ord |
| Rätta felhörda namn ("Skatscher" → Skattkärr) | Svensk ljudlik matchning mot ortnamnsregistret | Claude, med samma register |
| Koordinater, cirkel, sammanslagning till incidenter | Alltid lokalt | — |

| Nivå | Kostnad per meddelande | Inställningar |
|---|---|---|
| Allt lokalt | 0 kr | `TRANSCRIPTION_ENGINE=local`, `GEO_ENGINE=rules` |
| + ElevenLabs | ungefär 2–3 öre, +20 % med ortnamn | `ELEVENLABS_API_KEY` |
| + Claude (Haiku) | ungefär 1–3 öre | `ANTHROPIC_API_KEY` |

Koordinater kommer aldrig från en AI: Claude namnger bara platser, och
namnen slås upp i ett **ortnamnsregister** som följer med imagen
(`aggregator/geodata/gazetteer-se.tsv.gz`: i stort sett alla svenska
städer, byar, trafikplatser, rondeller, tunnlar, broar, rastplatser,
flygplatser och sjöar från
[OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL). Bara namn
inom 200 km från nodens plats räknas, vilket skiljer orter med samma namn
åt. Claude får transkriptionen, RadioText, nodens plats, riktiga ortnamn i
närheten och de incidenter som redan är öppna; inget ljud. Misslyckas
anropet till Claude placerar regelmotorn meddelandet i stället.

När Claude rättat felhörda ord i en transkription visas den rättade texten
med etiketten **Rättad** i webbgränssnittet; tryck på etiketten för att
växla till originaltexten och tillbaka.

I början av loggen står om ElevenLabs-nyckeln fungerar, och varje
transkription anger vilken motor som gjorde den:
`docker compose logs aggregator | grep -i elevenlabs`.

## Mät hur bra det blir

På 40 riktiga meddelanden från P4 Värmland (23 incidenter) satte
regelmotorn 22 incidenter på rätt plats. Det är meddelandena reglerna
trimmades på, så räkna med mindre på nya. Typiska missar är felhörda namn
som också är riktiga orter ("Kristineberg" för Kristinehamn), som Claude
kan rätta, och namn som saknas i OpenStreetMap ("Grumsrondellen").

Mät på dina egna meddelanden:

```bash
docker compose exec aggregator python3 /app/tools/measure_geolocation.py
docker compose exec aggregator python3 /app/tools/measure_geolocation.py --keyterms --limit 20
```

Det första visar var regelmotorn och (med `ANTHROPIC_API_KEY`) Claude
placerar varje meddelande, Claudes rättade text och dess tokenkostnad. Det
andra transkriberar också klippen igen med ElevenLabs med och utan
ortnamnen, för att se om de hjälper.

För att poängsätta motorerna mot en märkt uppsättning riktiga meddelanden
(`tools/geo_corpus.json`: vilka incidenter varje meddelande innehåller,
var, av vilket slag, och vilka meddelanden som gäller samma incident):

```bash
python3 tools/eval_geolocation.py                   # regelmotorn, gratis
docker compose exec aggregator python3 /app/tools/eval_geolocation.py --engine claude
python3 tools/eval_geolocation.py --import events.json   # lägg till meddelanden att märka
python3 tools/eval_geolocation.py --stored events.json   # poängsätt det som sparats, gratis
```

Det rapporterar hittade incidenter, platser utan träff, avstånd och radie,
rätt slag (ny, känd, avklarad) och hur väl meddelanden om samma incident
länkas ihop.

## Transkribera de sparade meddelandena igen

Efter en bättre transkriptionsmotor, fler ortnamn eller en ny version kan
de sparade inspelningarna transkriberas igen, äldst först, med
aggregatorns motor och varje nods ortnamn. Den visar antal och kostnad
först och ändrar inget utan `--yes`:

```bash
docker compose exec aggregator python3 -m aggregator.retranscribe
docker compose exec aggregator python3 -m aggregator.retranscribe --yes --limit 5      # prova några
docker compose exec aggregator python3 -m aggregator.retranscribe --yes
docker compose exec aggregator python3 -m aggregator.retranscribe --yes --engine local # gratis, på CPU
```

ElevenLabs kostar ungefär 2–3 öre per meddelande (från planens krediter);
lokalt är gratis. Den skriver en rad per meddelande (`--since`, `--node`
avgränsar). Kartan rörs inte: kör sedan **Admin → Karta → Bygg om kartan**
för att placera alla meddelanden igen utifrån de nya texterna.

## Ortnamn och vägar

**Egna orter.** Platser som saknas i OpenStreetMap, eller den av flera
likadana orter som trafikredaktionen menar, läggs till för hand i
`aggregator/geodata/places-local.tsv` (namn, slag, lat, lon, län; en per
rad). Ett namn där ersätter OpenStreetMap-poster med samma namn inom 5 km
och vinner över de andra.

**Vägregistret** följer också med (`aggregator/geodata/roads-se.tsv.gz`):
var Sveriges numrerade vägar går (E-vägar, riksvägar och länsvägar,
förenklade till inom 20 m), från Trafikverket. När ett meddelande nämner en
väg ("riksväg 61 vid Kärr") används det för att

- välja orten intill den vägen när flera har samma namn
- lägga nålen på vägen, inte bredvid (den flyttas högst så långt cirkeln
  når)
- rikta pilen längs vägen, åt det håll som leder mot orten uppläsaren nämner
  ("i riktning mot Grums")

Allt är lokalt och gratis. Ett vägnummer som registret inte känner till
nära mottagaren (ett felhört) ändrar ingenting.

Registret byggs från Trafikverkets vägdatabas (NVDB, de officiella
vägnumren för alla E-vägar, riksvägar och länsvägar, ungefär 1,3 MB) med
`tools/build_roads_trafikverket.py`. Det skriver också
`aggregator/geodata/places-trafikverket.tsv.gz`, som läggs till ortnamnen:

- Trafikverkets trafikplatser ("Bergviksmotet"; en som är uppkallad efter
  en ort, "Hynboholm", hittas även som "Hynboholmsmotet")
- namnen på dess trafikkameror, fartkameror och vägväderstationer
  ("Stolpen västergående" på E18 blir Stolpen, vid E18)

Ett namn som OpenStreetMap redan har på samma plats läggs inte till två
gånger. Att bygga kräver en gratis `TRAFIKVERKET_API_KEY`; att köra gör det
inte. `tools/build_roads.py` bygger vägarna från OpenStreetMap i stället.

Uppdatera registren då och då med `python3 tools/build_gazetteer.py` och
`python3 tools/build_roads.py` (båda använder Overpass API; sätt
`OVERPASS_URL` för en annan server. Vägarna tar en stund, ungefär en
timme, och fortsätter där de slutade om de avbryts).
