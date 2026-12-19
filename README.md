# Energia

[![Docker build](https://github.com/emaori/energia/actions/workflows/publish.yml/badge.svg)](https://github.com/emaori/energia/actions/workflows/publish.yml)
[![Latest release](https://img.shields.io/github/v/release/emaori/energia?sort=semver)](https://github.com/emaori/energia/releases)
[![License: MIT](https://img.shields.io/github/license/emaori/energia)](LICENSE)
[![ghcr.io](https://img.shields.io/badge/ghcr.io-energia-blue?logo=docker)](https://github.com/users/emaori/packages/container/package/energia)

Un archivio personale per capire le bollette di luce e gas: consumi, tariffe, spese,
PDF originali e discrepanze. Self-hosted, con SQLite e licenza [MIT](LICENSE).
Versione **0.1.0** · [Novità](CHANGELOG.md).
I dati restano nella propria installazione. L’estrazione è locale, senza AI o servizi esterni.

## Anteprima

Schermate della dashboard con **dati dimostrativi sintetici**.

**Desktop · tema scuro**

![Dashboard desktop: riepilogo di luce e gas, andamento e ripartizione delle spese](docs/images/dashboard-desktop.png)

**Mobile · tema chiaro**

<img src="docs/images/dashboard-mobile.png" alt="Dashboard mobile: riepilogo delle spese e navigazione adattata allo smartphone" width="300">

## Installazione con Docker

Servono Docker Engine con Compose oppure Docker Desktop. Scaricare [compose.yaml](compose.yaml)
in una cartella dedicata, aprire il terminale in quella cartella ed eseguire:

```sh
docker compose up -d
docker compose ps
```

Aprire <http://127.0.0.1:8098>. L’archivio parte vuoto: dalla sezione **Importa** caricare PDF o ZIP,
controllare dati e documenti, poi confermare. Non servono Python, database separati o compilazione della UI.
L’immagine GHCR contiene entrambe le architetture `amd64` e `arm64` (inclusi i Mac Apple Silicon).

SQLite, PDF e copie di sicurezza sono nel volume `archive`, montato su `/data`.
La porta è accessibile soltanto dal computer che esegue Docker; il servizio personale non include login multiutente.
Per cambiare porta: `ENERGIA_PORT=8099 docker compose up -d`.
Non usare `docker compose down -v` per aggiornare: elimina anche l’archivio.

## Cosa puoi fare

- Consultare tariffe e componenti, confrontarne la variazione percentuale su periodi indipendenti per Luce/Gas.
- Navigare spese, consumi, totali annui e dettaglio mensile; scaricare PDF originali e riepiloghi CSV.
- Aggiungere mesi nuovi o passati, gestire duplicati e revisioni, correggere i dati con provenienza e motivazione.
- Vedere discrepanze, copertura e stime esplicite; consultare lo storico e annullare importazioni verificate.
- Scaricare e ripristinare un backup ZIP completo dalla vista **Storico** o da comando.

## Bollette supportate e limiti

Supporto iniziale: **Sorgenia Luce e Gas con testo estraibile ed Elementi di dettaglio**,
nei formati verificati con Scontrino dell’energia e Box dell’offerta;
**Acinque Luce e Gas con testo estraibile**, nei formati con Scontrino dell’energia,
Box dell’offerta, imposte e letture del contatore.
Non è garantita la lettura di tutti i formati Sorgenia o Acinque, dei PDF senza dettaglio, delle scansioni
(OCR non disponibile) o di altri fornitori. Non viene effettuato accesso ai portali dei fornitori.

Gli importi e i valori stampati restano verificabili sul PDF; le discrepanze non vengono corrette silenziosamente.
Mesi mancanti e totali parziali sono segnalati. Una ripartizione non documentata viene effettuata soltanto
scegliendo esplicitamente una stima. [Compatibilità ed errori](docs/troubleshooting.md).

## Aggiornamenti e backup

Nella vista **Storico**, scegliere **Scarica backup ZIP** e conservarlo anche fuori dal volume Docker.
Per ripristinarlo, caricarlo nella stessa vista e confermare la sostituzione dopo l’anteprima.
Prima delle migrazioni viene salvata anche una copia automatica nel volume.

Per aggiornare, scaricare il file Compose della versione desiderata e avviare:

```sh
docker compose pull
docker compose up -d
```

Il volume rimane invariato. Usare tag espliciti o digest per fissare la versione;
vedere [Docker](docs/docker.md), [distribuzione](docs/distribution.md) e [backup/ripristino](docs/backups.md).
Per diagnosi: `docker compose ps` e `docker compose logs --tail=50`.

## Sviluppo e contributi

Servono Python 3.11+ con SQLite 3.37+, Make e Node.js per i controlli JavaScript.
L’esecuzione Python locale usa lock del filesystem Linux/macOS; su Windows usare Docker.

```sh
git clone https://github.com/emaori/energia.git
cd energia
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
make check
make dev
```

La variante locale usa <http://127.0.0.1:8097>. Per una demo separata: `make demo`, poi
`energia --data-dir data/demo --port 8099`. Per compilare il container vedere [Docker](docs/docker.md).
Supporto best effort, senza SLA; seguire [CONTRIBUTING](CONTRIBUTING.md) per segnalazioni e nuovi parser.
**Non allegare bollette reali, database, backup, credenziali o screenshot personali** alle issue o ai contributi.

## Documentazione

[Importazione](docs/imports.md) · [Dashboard](docs/dashboard.md) · [Discrepanze](docs/validation.md) ·
[Copertura e storico](docs/history.md) · [Problemi comuni](docs/troubleshooting.md) ·
[Sviluppo](docs/development.md) · [Modello dati](docs/data-model.md) · [API](docs/api.md) ·
[Nuovi parser](docs/adding-a-parser.md) · [Contratto dei parser](docs/parsers.md) ·
[Fixture sintetiche](docs/synthetic-data.md) · [CI](docs/ci.md) · [Piano di verifica](docs/test-plan.md) ·
[Migrazione dell’archivio verificato](docs/legacy-migration.md).
