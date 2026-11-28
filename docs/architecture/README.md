# Arkitekturdiagram

`rds-guard.architecture.json` beskriver hur RDS Guards satelliter,
HTTPS-proxyn och aggregatorn hänger ihop, och vilka tjänster som är
valfria. Det renderas med [Archify](https://github.com/tt-a1i/archify):

| Fil | Användning |
|---|---|
| `rds-guard.architecture.svg` | Statisk bild i README-filerna (följer läsarens ljusa/mörka tema) |
| `rds-guard.architecture.html` | Interaktiv version: ladda ner och öppna i en webbläsare för att klicka på komponenter, följa kopplingar och öppna de citerade källraderna |
| `rds-guard.architecture.json` | Källan till båda; varje komponent citerar koden den beskriver |

Innehållet är på svenska. Visarens egna knappar och rubriker (Light/Dark,
Export, Legend …) är på engelska, eftersom Archify inte har svenska som
gränssnittsspråk.

Källhänvisningarna är låsta till commit `2cc88df`, och Archify kontrollerar
att varje fil och rad finns där. Efter en ändring i arkitekturen, uppdatera
JSON-filen (komponenter, kopplingar, `sources` och
`meta.repository.revision`), och kör från repots rot:

```bash
node <archify>/bin/archify.mjs validate architecture docs/architecture/rds-guard.architecture.json --quality showcase --repo-root .
node <archify>/bin/archify.mjs deliver architecture docs/architecture/rds-guard.architecture.json docs/architecture/rds-guard.architecture.html --quality showcase --repo-root .
node <archify>/bin/archify.mjs visual-check docs/architecture/rds-guard.architecture.html
```

`<archify>` är mappen för en installerad Archify-skill. `visual-check`
lämnar skärmbilder och en kvittofil bredvid HTML-filen; de checkas inte in.

SVG:n tas fram ur den levererade HTML-filen: öppna den i en webbläsare och
välj **Export → SVG** (den tvåtemade varianten). Ändra sedan `lang="en"`
till `lang="sv"` i SVG:ns rotelement.
