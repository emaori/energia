# Importazione PDF e ZIP

L’importazione è disponibile dalla sezione **Importa**, dall’API Python e da comando locale.
Sono supportati i formati Sorgenia completi verificati e le fixture dimostrative del progetto.
Testo, importi e metadati vengono letti dal PDF al momento dell’importazione, senza AI.

## Comando locale

Dopo `python -m pip install .`:

```sh
energia-import --data-dir ../archivio-privato fatture.zip
energia-import --data-dir ../archivio-privato fatture.zip --confirm
```

Il primo comando mostra l’anteprima JSON e non crea file o database.
Il secondo crea una nuova anteprima e la conferma solo se non servono altre decisioni.
Alternativa dal checkout: `PYTHONPATH=src python -m energia.importer ...`.
La destinazione contiene `energia.sqlite` e `originals/<sha256>.pdf`, con file nuovi privati.

| Opzione di conferma | Uso |
| --- | --- |
| `--accept-warnings` | Confermare gli avvisi dopo averli esaminati |
| `--replace NUOVO_ID=PRECEDENTE_ID` | Sostituire esplicitamente la fattura attiva indicata nell’anteprima |
| `--keep-both INVOICE_ID` | Conservare una fattura sovrapposta come documento aggiuntivo |
| `--select-file NOME` | Importare soltanto il file indicato; ripetibile, nome univoco nell’anteprima |
| `--map-supply NUOVO_ID=ESISTENTE_ID` | Collegare una fornitura a un’identità esistente, se compatibile |

Gli ID di fattura/fornitura sono deterministici; i token dell’anteprima sono temporanei.
Un’associazione di fornitura esplicita viene ricordata nella cronologia delle importazioni.
Se il vecchio archivio non contiene il codice contatore, non si presume che un nuovo PDF
riguardi la stessa casa: occorre scegliere la fornitura. Per crearne una distinta si può
mappare il nuovo ID a sé stesso. Il codice contatore delle forniture esistenti non viene sovrascritto.

## API Python

```python
from energia.importer import Importer, Upload

importer = Importer("../archivio-privato")
preview = importer.preview([Upload(name="fattura.pdf", content=pdf_bytes)])
report = preview.report()  # Dati normalizzati e risultati, senza byte del PDF
result = importer.confirm(preview.token)  # Solo dopo aver esaminato il report
```

`confirm` accetta `selected` (token dei file), `replacements` (nuovo ID → ID precedente),
`keep_both` (ID delle fatture aggiuntive) e `accept_warnings`.
Le copie mostrate al chiamante non possono modificare il piano conservato dal backend.
I piani sono in memoria, associati all’istanza, scadono dopo 15 minuti e sono consumati alla conferma.
Dopo riavvio occorre rifare l’anteprima. Una modifica dell’archivio invalida il piano.
Le firme dello stato vengono controllate di nuovo dopo aver acquisito il lock di scrittura SQLite.

## Duplicati, revisioni e risultati

Ogni file ha uno stato esplicito: nuovo, sovrapposto, revisione, duplicato, non supportato o errore.
Il PDF identico è riconosciuto tramite SHA-256. Una ristampa con byte diversi ma la stessa
identità e gli stessi dati contabili è un duplicato di fattura. La precisione di presentazione
dei decimali non crea da sola una revisione.

Dati diversi con la stessa identità richiedono la scelta della fattura da sostituire.
La versione precedente e il suo PDF restano nello storico; solo la nuova è attiva.
Due numeri diversi con periodi sovrapposti richiedono di scegliere tra sostituzione e mantenimento.
Versioni concorrenti della stessa fattura nello stesso ZIP vanno confermate separatamente,
scegliendo esplicitamente l’ordine. L’ordine dei file e le date non decidono quale sia corretta.
Se ci sono file errati o non supportati, occorre selezionare esplicitamente quelli validi.

Il risultato restituisce fatture inserite, file saltati, ID del batch e riepiloghi ricalcolati.
Le discrepanze mobili vengono ricalcolate anche per fatture già presenti quando arriva un mese passato.
Le anomalie importate dall’archivio verificato originario restano conservate.
Gli avvisi nuovi richiedono conferma anche se emergono solo ricomponendo il periodo completo.
Vedere [controlli e copertura](validation.md).

## Transazioni e limiti

Tutte le fatture selezionate e la cronologia del batch sono salvate in un’unica transazione.
In caso di errore si annullano le scritture SQLite e si rimuovono soltanto i PDF creati dal tentativo.
Un PDF già presente non viene sovrascritto. I file sono sincronizzati prima del commit.
Un arresto improvviso prima del commit può lasciare un PDF senza riferimenti: il prossimo tentativo
lo riusa soltanto se l’impronta coincide. Non può lasciare fatture che puntano a PDF non ancora scritti.

Gli ZIP vengono letti in memoria, senza estrazione sul filesystem. Sono rifiutati percorsi assoluti,
traversal, symlink, file speciali, nomi duplicati, cifratura e compressioni diverse da stored/deflate.
Limiti predefiniti: upload totale 32 MiB, contenuto espanso 100 MiB, 100 file, rapporto di compressione 200.
Si applicano anche i [limiti del lettore PDF](parsers.md). `ImportLimits` permette di configurarli.
Il controllo dei byte non sostituisce i limiti di memoria/tempo del processo server.

La migrazione 2 aggiunge la cronologia dei batch. L’anteprima apre lo schema precedente in sola lettura;
la conferma applica le migrazioni prima della transazione di importazione.
Prima delle migrazioni di archivi esistenti viene creato un [backup completo verificabile](backups.md); se fallisce, lo schema non cambia.

## Anteprima nella UI e correzioni

Caricare i file, selezionare **Analizza bollette** e controllare il riepilogo per ogni documento.
Il PDF originale è affiancato ai dati. Scegliere esplicitamente le fatture da importare,
le eventuali sostituzioni o il mantenimento di documenti sovrapposti, quindi confermare.
Gli avvisi richiedono una presa visione. La dashboard si aggiorna dalle API dopo il salvataggio.

**Correggi un dato estratto** permette di rettificare numero, date, importi, quantità, prezzi e imposte.
Sono obbligatorie motivazione e pagina. Ogni modifica conserva valore precedente, nuovo valore,
data e provenienza manuale; il PDF non cambia. La nuova anteprima ricontrolla i dati e invalida quella precedente.
Le correzioni restano visibili nel dettaglio della fattura salvata.
Le associazioni delle forniture vengono scelte e rianalizzate senza alterare dati esistenti.
