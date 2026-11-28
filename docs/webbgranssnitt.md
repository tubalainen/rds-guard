# Webbgränssnittet

Webbgränssnittet är aggregatorns, på port 8080. Det är på svenska, fungerar
på mobil och dator och har mörkt tema som standard (*Ljust tema* i
sidfoten byter, och valet sparas i webbläsaren). Arkivet, sökningen och
kartan har **ingen inloggning**: håll port 8080 på ditt LAN.

## Sidorna

- **Arkiv**: en kalender över de sparade dagarna (färg = antal
  meddelanden, röd ring = VMA) och den valda dagens meddelanden, vart och
  ett med ljud, transkription och om en push skickades. Siffrorna överst
  sammanfattar perioden: antal trafikmeddelanden, VMA, vanligaste tid på
  dygnet och skickade pushar.
- **Sök**: i RadioText och transkriptioner, filtrerat på typ, period,
  station och nod. En sökning kan göras om till en pushregel med ett klick
  (*Bevaka*). Sökrutan i sidhuvudet söker i alla noder.
- **Karta**: incidenterna som trafikmeddelandena nämnt de senaste 12
  timmarna; *Visa historiska händelser* visar alla sparade (se
  [Kartan](karta.md)).
- **Admin**: bakom lösenordet i `ADMIN_PASSWORD`. En inloggning gäller i
  12 timmar, eller tills containern startas om eller lösenordet ändras.
  Utan `ADMIN_PASSWORD` är Admin avstängt; regler som redan sparats
  fortsätter skicka.
- **Händelse**: en händelse: ljud, hela transkriptionen, RadioText,
  pushar, en liten karta över platserna den nämner, Trafikverkets
  tidslinje, **Hörd av** (varje satellit och dongel som hörde den, med sin
  egen inspelning) och detaljer. Pushmeddelanden länkar hit när
  `AGGREGATOR_WEB_UI_URL` är satt.

![En händelse: ljud, transkription, karta och Trafikverkets uppgifter](screenshots/handelse.png)

När Claude rättat felhörda ord i en transkription visas den rättade texten
med etiketten **Rättad**; tryck på etiketten för att växla till
originaltexten och tillbaka.

Ljudspelaren är [wavesurfer.js](https://wavesurfer.xyz/) 7 (BSD-3, ligger i
`aggregator/static/shared/vendor/`, inget CDN): en vågform du kan klicka i,
uppspelningshastighet och nedladdning.

## Admin

- **Aviseringar**: pushreglerna (se [Push och MQTT](push-och-mqtt.md)),
  MQTT-anslutningen och de senast skickade meddelandena.
- **Karta**: *Bygg om kartan* placerar alla meddelanden på nytt.
- **Noder**: satelliterna: online eller inte, varje dongel och dess
  stationer (PS, PI, avkodningstakt), gain och ppm med **Kalibrera om**,
  kön, platsen (*Ändra plats*) och satelliter som väntar på godkännande.
- **Stationer**: se nedan.

## Stationer

**Admin → Stationer** listar varje station som hörts. En station är en
frekvens och en PI-kod tillsammans, så två stationer som rapporteras med
samma PI (sett för P4 Örebro på 102,8 och P4 Värmland på 103,5, båda
0xE224) slås aldrig ihop. Varje station har:

- ett **namn**, som visas på kartan, i meddelandena och i pusharna. Det
  hämtas från RDS när RDS säger mer än PS ("P4 SR"): Long PS, en PS som
  namnger en av de 25 P4-regionerna även när den kortats till 8 tecken
  ("P4 Värml" är P4 Värmland), eller en region som nämns i RadioText
  ("P4 Örebro"), inlärt första gången. En station utan eget namn tar namn
  och område från den andra PI:n på samma frekvens: P4 sänder sin regions
  PI och PS ("0xE824", "P4 Värml") under de regionala timmarna, och den
  gemensamma PI:n och PS:en ("0xE224", "P4 SR") när den sänder P4:s
  gemensamma program på kvällar och helger. *Ändra namn* sätter det för
  hand.
- ett **område**, där dess trafikmeddelanden placeras på kartan: ett län
  ("Örebro län", läst från residensstaden) eller "Ort, Län". Det föreslås
  utifrån namnet. En station utan eget område använder området från en
  station på samma frekvens med samma namn (0xE424 "P4 Örebr" på morgonen
  tar "Örebro län" från 0xE224 med namnet P4 Örebro). Utan område placeras
  meddelandena runt nodens plats.

Bakgrunden finns i [docs/plans/stationer.md](plans/stationer.md).
