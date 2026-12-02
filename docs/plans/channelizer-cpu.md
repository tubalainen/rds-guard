# Plan: billigare channelizer (polyfas-FIR)

Status 2026-12-02: godkänd, byggd (PR 137) och släppt som v1.1.5,
tillsammans med felmeddelandet från PR 136. Frågorna 2–4 enligt förslagen: mätverktyget är med i imagen,
steg 3 är med, egen PR. Mätt i satellitcontainern på docker01 (i5-7500T),
en station: 2,394 MS/s från 54,9 till 7,3 % av en kärna, 3 MS/s från 75,1
till 12,8 %. Avvikelse: de första utsamplen (filtret fyllt med nollor, upp
till 22 sampel med Airspyns resampler) skiljer från FFT-versionen, där är
signalen nära 0 och FFT:ns avrundningsbrus avgör vinkeln; testet hoppar
över 64 sampel.

## Bakgrund

Issue #135: en Raspberry Pi 4 med RTL-SDR och **en** station får bara
1,55 av 2,39 MS/s igenom, `rds_guard.py` ligger på 100 % CPU och redsea
avkodar 0 grupper/s. Probe (`dongle_check.py`) mäter hur fort channelizerns
tråd läser IQ, inte hur fort dongeln levererar, så siffran pekar på att
channelizern inte hinner med.

Mätt 2026-12-02 i satellitcontainern på docker01 (i5-7500T, x86_64,
numpy 2.4.6), 2,394 MS/s, 146 block/s, block om 16 380 sampel:

| Steg i `_StationDSP.demod` | ms/block | av en kärna |
|---|---|---|
| `iq_from_u8` (en gång per block) | 0,08 | 1 % |
| fasorer, `np.exp` på 16 380 värden i float64 | 0,50 | 7 % |
| FFT + IFFT på 32 768 punkter (filtret) | 2,88 | 42 % |
| hela `demod` | 3,85 | 57 % |

Filtret räknar alla 16 380 utsampel och sedan sparas var 14:e. Channelizern
är en enda Python-tråd, så allt över 100 % av en kärna tappar IQ:

| Stationer per mottagare | I dag | Prototyp (nedan) |
|---|---|---|
| 1 | 58 % | 7 % |
| 3 | 170 % | 20 % |
| 6 | 339 % | 38 % |

Det gäller även docker01: Airspy-vägen vid 2,5 och 3 MS/s går genom samma
`_StationDSP` (decimering 10 och 12), och containern `rds-guard` låg på 88 %
CPU under mätningen. En Cortex-A72 är flera gånger långsammare än en i5 i
numpy; Pi-siffran väntar på användarens mätning i issuen.

## Förslaget

Bara `_StationDSP.demod` i `satellite/channelizer.py` ändras. Steg 4–5 (FM-
diskriminator, resampler för Airspy, `to_pcm`) är orörda. `_WideStation`
(6 MS/s och mer) har sin egen `demod` och berörs inte.

1. **Frekvensskiftet från en tabell.** Fasökningen per sampel är konstant och
   blocklängden nästan alltid `_BLOCK`. Tabellen `exp(j·inc·n)` för n i
   0…_BLOCK−1 räknas en gång (complex64), och varje block multipliceras med
   tabellen gånger en skalär `exp(j·fas)`. Fasen ackumuleras som i dag i
   float64 modulo 2π, så ingen drift. Ett block med annan längd (bara offline,
   `demod_all` på en kort capture) räknar sin tabell som i dag.
2. **FIR-filtret bara där det behövs (polyfas).** I stället för FFT-faltning
   av hela blocket: `sliding_window_view(ext, 127)[::decim] @ h_omvänd`,
   där `ext` är de 126 sparade sampeln + blocket. Det ger exakt de sampel som
   i dag blir kvar efter `filtered[::decim]` (samma index, samma overlap),
   1 170 utsampel × 127 tappar per block i stället för två 32 768-punkters
   FFT:er. `_fft_size` och `_H` försvinner.
3. **`iq_from_u8` och `iq_from_s16` utan complex128-mellansteg.** I dag
   skapar `a[0::2] + 1j * a[1::2]` en complex128-array. En uppslagstabell
   (65 536 × complex64, 512 kB) för u8 och en `view` för s16 ger samma värden.
   Liten vinst (≈0,3 % av en kärna), tas med för att det är enkelt; kan
   strykas.

Prototypen av 1+2 (i skriptet nedan) jämfördes med dagens kod på en
FM-signal vid +300 och −700 kHz genom 8-bitars ADC: största skillnad
9,5·10⁻⁷ rad, alltså avrundning i float32.

## Tester

- Ett nytt test i `tests/` med dagens FFT-implementation kopierad in som
  referens: samma utsignal (≤ 10⁻⁵ rad, wrappad differens) för 2,394 MS/s
  (RTL), 2,5 och 3 MS/s (Airspy), offset ±, över flera block så att overlap
  och fas över blockgränser prövas. Det testet är grönt på både gammal och
  ny kod; det är ett ekvivalenstest, inte ett buggtest.
- Befintliga tester (`test_airspy.py`, `test_gain_tuner.py`, klick vid
  blockgränser, spegelfrekvens) ska vara gröna utan ändring.
- End to end med `tools/e2e` (fejkad `airspy_rx`): å/ä/ö i RadioText, två
  stationer samtidigt, PTY Alarm.

## Mätverktyg

`tools/bench_channelizer.py`: tid per block för `iq_from_u8` och `demod`,
en rad per steg till stderr, och andel av en kärna för 1, 3 och 6
stationer. Det kopieras in i satellitimagen (ny rad `COPY
tools/bench_channelizer.py /app/` i `Dockerfile`), så att en användare kan
köra `docker compose exec rds-guard python3 bench_channelizer.py` och
klistra in svaret. Mäts före och efter på docker01, och av användaren i
#135 på Pi 4.

## Release

Patchversion, bara satellitimagen ändras. Ingen ändring av `.env`,
`receivers.yml` eller compose-filen. Release notes med siffrorna före och
efter.

## Utanför planen

- En tråd eller process per station. Kan behövas på en Pi med många
  stationer, men först efter att den här ändringen är mätt.
- `_WideFront` (6 MS/s och mer).
- Lägre samplingsfrekvens för RTL-SDR (t.ex. 1,026 MS/s = 171 kHz × 6). Det
  skulle halvera IQ-flödet men begränsa hur långt isär stationerna på en
  dongel får ligga (i dag `MAX_SPAN_HZ` 2 MHz). Värt att ta upp om Pi:n
  fortfarande inte räcker.

## Frågor

1. Hur många stationer har varje mottagare på docker01? Med 88 % CPU i
   containern kan det redan vara nära gränsen där.
2. Ska `bench_channelizer.py` med i imagen (förslag: ja, det är 5 kB och
   ger oss siffror från användarnas hårdvara), eller bara ligga i `tools/`?
3. Steg 3 (`iq_from_*`): med eller stryk?
4. Egen PR och patchrelease efter PR #136 (felmeddelandet), eller tillsammans?
