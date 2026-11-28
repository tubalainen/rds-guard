# Arkitekturdiagram

`rds-guard.architecture.json` beskriver hur RDS Guards satelliter,
uplinken och aggregatorn hänger ihop. Det renderas med
[Archify](https://github.com/tt-a1i/archify):

| Fil | Användning |
|---|---|
| `rds-guard.architecture.svg` | Statisk bild i README-filerna (följer läsarens ljusa/mörka tema) |
| `rds-guard.architecture.html` | Interaktiv version: ladda ner och öppna i en webbläsare för att klicka på komponenter, följa kopplingar och öppna de citerade källraderna |
| `rds-guard.architecture.json` | Källan till båda; varje komponent citerar koden den beskriver |

Källhänvisningarna är låsta till commit `0513b4b`. Efter en ändring i
arkitekturen, uppdatera JSON-filen (komponenter, kopplingar, `sources` och
`meta.repository.revision`) och generera om från repots rot:

```bash
node <archify>/bin/archify.mjs finalize architecture docs/architecture/rds-guard.architecture.json docs/architecture/rds-guard.architecture.html --repo-root . --quality showcase
node <archify>/bin/export-svg.mjs docs/architecture/rds-guard.architecture.html docs/architecture/rds-guard.architecture.svg auto
```

`<archify>` är mappen för en installerad Archify-skill. `export-svg` vägrar
skriva över en befintlig SVG, så ta bort den gamla först.
