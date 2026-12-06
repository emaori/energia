# Sviluppo

## Struttura

```text
src/energia/              Modello, archivio e server personale
src/energia/parsers/      Contratto, registro e lettura PDF; moduli dei fornitori separati
src/energia/ui/           HTML, CSS e JavaScript senza build
tests/                  Verifiche HTTP e isolamento dei file personali
docs/                   Documentazione nello stesso repository
data/                   Archivio SQLite e documenti locali, ignorati da Git
```

`python3 -m energia --data-dir ../archivio-privato` serve UI, API SQLite e download PDF tramite ID.
Non espone directory del repository. Vedere [API](api.md).
La UI è inclusa anche nel package Python; i file personali non sono risorse del package.

## Comandi

- `make dev`: avvio su `127.0.0.1:8097`; termina con Ctrl-C.
- `make dev DEV_PORT=8098`: porta alternativa.
- `make db-init DB_PATH=data/energia.sqlite`: inizializza o aggiorna lo schema SQLite.
- `make demo DEMO_DIR=data/demo`: genera un archivio sintetico separato in una directory nuova o vuota.
- `energia-backup`: crea, verifica e ripristina ZIP completi; vedere [backup](backups.md).
- `make test`: test con `unittest`, pypdf per i PDF e Git per le esclusioni.
- `make check`: test e controllo sintassi JavaScript con Node.js.

Per installare il package in un ambiente Python dotato di pip: `python3 -m pip install .`.
Dopo l’installazione, `energia --port 8097` avvia lo stesso server di sviluppo.

Installare il package con pypdf: `python3 -m pip install -e .`
in un ambiente virtuale. Per usare un interprete specifico: `make check PYTHON=.venv/bin/python`.

## Evoluzione

Il database usa la standard library sqlite3. Vedere [modello dati](data-model.md).
Il server apre l’archivio configurato in sola lettura fino a una scrittura confermata.
Parser Sorgenia e importazione PDF/ZIP sono disponibili da Python e comando locale; vedere [importazioni](imports.md).
L’interfaccia comune e il registro sono descritti in [parser](parsers.md).
Mantenere separati parser per fornitore, modello comune, controlli e UI.
Includere soltanto fixture sintetiche quando vengono aggiunti test di importazione.
Il volume dell’archivio e le relative migrazioni non devono entrare nei package o nelle immagini.

## Workflow Linear

Per Energia si può lavorare direttamente su main. Impostare il task in In Progress all’inizio
e Done dopo i controlli; la PR è facoltativa. Mantenere l’identità Git e l’account esistenti.

## Archivio verificato esistente

La migrazione dei JSON esistenti è descritta in [migrazione privata](legacy-migration.md).
I test usano soltanto sorgenti sintetiche, generate in directory temporanee.

Verifica Docker isolata: `python scripts/container_smoke.py`. Crea e rimuove soltanto propri progetti Compose e volumi sintetici. Il flusso completo è descritto in [verifica del rilascio](release-verification.md).
