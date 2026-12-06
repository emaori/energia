# Modello dati e SQLite

`make db-init` crea `data/energia.sqlite`. Il comando è ripetibile e applica le migrazioni disponibili.
Serve SQLite 3.37+ per le tabelle STRICT. Non sono richieste librerie Python esterne.

## Entità

| Modello | Significato |
| --- | --- |
| Supply | Punto di fornitura Luce/Gas, indipendente dal venditore |
| Contract | Offerta e condizioni della fornitura, con periodo di validità |
| Document | PDF nel volume: percorso relativo, SHA-256 e metadati |
| Invoice | Documento contabile: identificativo esterno, date, importi e revisione |
| Period | Periodo dei consumi; una fattura può averne più di uno |
| Consumption | Quantità, unità, fascia e tipo: effettivo, stimato, rettifica o ricostruito |
| Tariff | Componente, valore originale, unità e stato di validazione |
| Charge / Tax | Voci fatturate e singole righe d’imposta |
| Discrepancy | Anomalia documentata e impatto economico, anche non determinato |
| Source | Documento, pagina, posizione, metodo e versione dell’estrattore |

Gli attributi specifici di un fornitore possono essere conservati nei metadati JSON delle entità.
I dati interrogabili principali restano nelle tabelle relazionali.

## Precisione e valori mancanti

- Importi fatturati a due decimali: interi in centesimi, anche negativi per accrediti.
- Prezzi, aliquote e quantità: `Decimal` in Python, testo decimale in SQLite. I float sono rifiutati.
- Non arrotondare preventivamente prezzi e quantità: l’eventuale arrotondamento al centesimo riguarda l’importo finale.
- La precisione stampata, compresi gli zeri finali, viene conservata. I calcoli futuri devono usare Decimal, evitando cast SQL a REAL.
- `None` significa dato assente o impatto non determinato; zero resta un valore distinto.
- Un indice non riconciliato conserva il valore originale con `is_validated=False`.
- Gli importi stampati non vengono forzati a coincidere: le incoerenze vanno registrate come discrepanze.

## Relazioni e revisioni

Più fatture possono coprire lo stesso mese. Periodi, emissione e scadenza sono concetti distinti.
Un periodo resta quello documentato; una ripartizione stimata usa `allocation="estimated"`.
Le righe legate a un periodo devono appartenere alla stessa fattura. Un contratto deve corrispondere a fornitura e venditore.

L’identità esterna è `(supply_id, supplier, number, revision)`. È ammessa una sola revisione attiva.
Per sostituire una fattura, in un’unica transazione si cambia lo stato precedente in `superseded`
e si inserisce la nuova versione con `supersedes_id`. Lo storico resta disponibile con `include_inactive=True`.
L’importatore richiede una scelta esplicita per sostituire una revisione; vedere [importazioni](imports.md).

## Uso da Python

```python
from energia.storage import Archive

with Archive("data/energia.sqlite") as archive:
    with archive.transaction():
        # add_document, add_supply, add_contract, add_invoice
        pass
    invoices = archive.list_invoices()
```

Ogni scrittura è atomica; transazioni esterne permettono batch e rollback con savepoint.
La lettura di una fattura usa uno snapshot coerente. Percorsi PDF relativi e chiavi esterne sono verificati;
l’archivio registra i metadati, mentre copia e verifica dei file spettano all’importatore.

## Migrazioni

`schema.py` contiene migrazioni numerate con checksum. Aggiungere una nuova migrazione senza modificare quelle applicate.
Ogni aggiornamento, incluse le istruzioni DDL, è transazionale. Versioni future, checksum diversi o database estranei vengono rifiutati.
`application_id`, `user_version` e `schema_migrations` identificano archivio e cronologia.
Prima delle migrazioni di archivi esistenti, `Archive` salva un backup completo verificabile. Se il backup fallisce, la migrazione non parte; vedere [backup](backups.md).

La migrazione 2 aggiunge `import_batches` e `imported_invoices`, per cronologia e legami di sostituzione. `Archive(..., read_only=True)` valida anche lo schema 1 senza aggiornarlo.

La migrazione 3 aggiunge l’impronta delle importazioni e `import_events`. Gli annullamenti sono tracciati, senza eliminare PDF o fatture; vedere [storico](history.md).
