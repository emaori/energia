# Energia

Archivio personale di bollette luce e gas, con licenza [MIT](LICENSE).
Il progetto è pensato per installazioni autonome con Python, UI JavaScript e SQLite.
Il supporto iniziale previsto riguarda PDF Sorgenia completi degli elementi di dettaglio, nei formati verificati.

## Stato

Il repository contiene server locale, UI iniziale, archivio SQLite e generatore di dati sintetici per demo e test.
Il modello comune supporta migrazioni, transazioni e precisione decimale.
È disponibile l’interfaccia estendibile dei parser, con lettura PDF locale e provenienza dei dati.
M2 include i parser Sorgenia Luce/Gas, i controlli delle discrepanze e l’importazione PDF/ZIP
con anteprima, duplicati e revisioni. L’importazione è disponibile da Python e da comando locale.
La dashboard è collegata alle API SQLite e include l’importazione guidata con anteprima PDF e correzioni tracciate.
Storico, copertura, annullamento controllato delle importazioni e backup/ripristino verificato sono disponibili nella UI.
Sono disponibili Docker Compose, CI e pubblicazione GHCR per amd64/arm64 tramite tag verificati.
Il prototipo personale esistente resta separato da questo repository.

## Sviluppo rapido

Servono Python 3.11+ con SQLite 3.37+ e Make. Per verificare anche la sintassi JavaScript serve Node.js.
Avvio, SQLite e generazione della demo usano la standard library.
La lettura dei PDF usa pypdf, installato con il package.

```sh
git clone https://github.com/emaori/energia.git
cd energia
make dev
```

Apri <http://127.0.0.1:8097>. La porta 8097 permette di mantenere attiva una dashboard esistente sulla 8096.
Per l’installazione con Docker e volume persistente vedere [Docker Compose](docs/docker.md).

```sh
make db-init
make demo
make dev DEV_PORT=8098
```

Per le verifiche di sviluppo:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
make check
```

Senza Make: `PYTHONPATH=src python3 -m energia` per l’avvio e
`PYTHONPATH=src python3 -m unittest discover -s tests -v` per i test.

## Dati personali

L’archivio locale è destinato alla directory `data/`, esclusa da Git e dal contesto Docker.
Anche PDF, esportazioni JSON/CSV, database, backup e credenziali sono esclusi.
Gli esempi pubblici dovranno usare dati sintetici. Le esclusioni non rimuovono file già committati:
controlla sempre il contenuto del commit e degli artefatti prima di condividerli.

## Documentazione

- [Immagini e distribuzione](docs/distribution.md)
- [Controlli automatici](docs/ci.md)
- [Docker Compose](docs/docker.md)
- [Backup e ripristino](docs/backups.md)
- [Struttura e comandi di sviluppo](docs/development.md)
- [Modello dati e SQLite](docs/data-model.md)
- [API e server locale](docs/api.md)
- [Dashboard e verifica browser](docs/dashboard.md)
- [Demo e fixture sintetiche](docs/synthetic-data.md)
- [Interfaccia dei parser](docs/parsers.md)
- [Controlli e copertura](docs/validation.md)
- [Importazione PDF/ZIP](docs/imports.md)
- [Copertura, storico e annullamento](docs/history.md)
- [Migrazione privata dei dati verificati](docs/legacy-migration.md)
- [Piano di verifica](docs/test-plan.md)
