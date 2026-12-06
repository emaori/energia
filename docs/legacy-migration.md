# Migrazione dell’archivio JSON verificato

Il comando serve a recuperare un archivio già analizzato, non a estrarre nuovi PDF.
Richiede i dataset verificati versione 1 `data/electricity.json`, `data/gas.json`,
`data/discrepancies.json` e i PDF indicati nei record.

```sh
PYTHONPATH=src python3 -m energia.legacy \
  --source ../archivio-verificato \
  --destination ../energia-private
```

La destinazione deve essere esterna a Git e separata dalla sorgente.
Vengono creati:

- `energia.sqlite`: dati nel modello comune, con provenienza e valori originali nei metadati.
- `originals/`: PDF identici agli originali, verificati tramite SHA-256.
- `snapshot/`: copie dei JSON di partenza e dei testi estratti referenziati.
- `migration.json`: impronta della sorgente, conteggi e totali di verifica.

La sorgente resta invariata. Il nuovo archivio viene pubblicato solo dopo la verifica completa.
Database, documenti e report restano privati, fuori da repository e contesto Docker.

## Riesecuzione

Con gli stessi input il comando verifica l’archivio esistente e segnala le fatture già presenti.
Una sorgente cambiata, dati alterati in destinazione o una directory con contenuti estranei producono un errore.
Non vengono aggiornati o sostituiti dati in silenzio. Per nuove bollette usare l’[importatore incrementale](imports.md).

## Precisione e completezza

I numeri JSON vengono letti come Decimal. Per i prezzi di dettaglio si preferisce la stringa originale,
quando presente. Importi, imposte e righe di dettaglio vengono riconciliati prima del salvataggio.
Restano conservati letture, condizioni contrattuali, storico ricostruito e anomalie.
Gli indici non riconciliati mantengono valore originale e stato non validato.

Quando una data contrattuale non è interpretabile, l’offerta resta nei metadati originali:
non viene creata una data di inizio inventata. Per consultare l’archivio avviare `energia --data-dir ../energia-private`.
