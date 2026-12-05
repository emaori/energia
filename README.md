# Energia

Archivio personale di bollette luce e gas, con licenza [MIT](LICENSE).
Il progetto è pensato per installazioni autonome con Python, UI JavaScript e SQLite.
Il supporto iniziale previsto riguarda PDF Sorgenia completi degli elementi di dettaglio, nei formati verificati.

## Stato

Il repository contiene server locale, UI iniziale e archivio SQLite con modello comune, migrazioni e transazioni.
Importazione PDF, collegamento della dashboard al database e distribuzione Docker saranno aggiunti nei task successivi.
Il prototipo personale esistente resta separato da questo repository.

## Sviluppo rapido

Servono Python 3.11+ con SQLite 3.37+ e Make. Per verificare anche la sintassi JavaScript serve Node.js.
Non sono richieste librerie Python esterne per avvio e test.

```sh
git clone https://github.com/emaori/energia.git
cd energia
make dev
```

Apri <http://127.0.0.1:8097>. La porta 8097 permette di mantenere attiva una dashboard esistente sulla 8096.
Il server è solo per sviluppo locale; la distribuzione Docker sarà introdotta separatamente.

```sh
make db-init
make test
make check
make dev DEV_PORT=8098
```

Senza Make: `PYTHONPATH=src python3 -m energia` per l’avvio e
`PYTHONPATH=src python3 -m unittest discover -s tests -v` per i test.

## Dati personali

L’archivio locale è destinato alla directory `data/`, esclusa da Git e dal contesto Docker.
Anche PDF, esportazioni JSON/CSV, database, backup e credenziali sono esclusi.
Gli esempi pubblici dovranno usare dati sintetici. Le esclusioni non rimuovono file già committati:
controlla sempre il contenuto del commit e degli artefatti prima di condividerli.

## Documentazione

- [Struttura e comandi di sviluppo](docs/development.md)
- [Modello dati e SQLite](docs/data-model.md)
- [Piano di verifica](docs/test-plan.md)
