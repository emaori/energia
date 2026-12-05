# Sviluppo

## Struttura

```text
src/energia/              Package Python e server di sviluppo
src/energia/ui/           HTML, CSS e JavaScript senza build
tests/                  Verifiche HTTP e isolamento dei file personali
docs/                   Documentazione nello stesso repository
data/                   Archivio locale ignorato, creato dalle funzionalità future
```

`python3 -m energia` usa la standard library e serve soltanto le risorse UI dichiarate e
`GET /api/health`. Non espone directory del repository o file dell’archivio.
La UI è inclusa anche nel package Python; i file personali non sono risorse del package.

## Comandi

- `make dev`: avvio su `127.0.0.1:8097`; termina con Ctrl-C.
- `make dev DEV_PORT=8098`: porta alternativa.
- `make test`: test con `unittest`, incluse le esclusioni verificate con Git.
- `make check`: test e controllo sintassi JavaScript con Node.js.

Per installare il package in un ambiente Python dotato di pip: `python3 -m pip install .`.
Dopo l’installazione, `energia --port 8097` avvia lo stesso server di sviluppo.

## Evoluzione

Il backend di produzione, il database e i parser saranno introdotti nei task dedicati.
Mantenere separati parser per fornitore, modello comune, controlli e UI.
Includere soltanto fixture sintetiche quando vengono aggiunti test di importazione.
Il volume dell’archivio e le relative migrazioni non devono entrare nei package o nelle immagini.

## Workflow Linear

Per Energia si può lavorare direttamente su main. Impostare il task in In Progress all’inizio
e Done dopo i controlli; la PR è facoltativa. Mantenere l’identità Git e l’account esistenti.
