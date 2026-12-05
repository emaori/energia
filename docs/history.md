# Copertura, versioni e annullamento

La vista **Storico** elenca tutte le versioni delle fatture e i batch di importazione.
Solo le fatture attive contribuiscono ai totali. Le versioni sostituite e annullate mantengono dati e PDF.
Più fatture nello stesso mese restano documenti distinti: non si sceglie in base all’ordine dei file.

## Mesi e ripartizioni

**Copertura dei mesi** distingue assenza di fatture, periodo parziale, importo non ripartito e stima.
Il riepilogo combinato rimane parziale se Luce o Gas non sono coperti; dodici etichette mensili
non bastano a dichiarare una copertura completa se mancano giorni dei periodi.
Il conteggio per utenza rimane distinto dalla copertura combinata.

Quando una fattura copre più mesi, si usano le righe legate ai singoli periodi se sono sufficienti
a ricostruire il totale. Altrimenti la ripartizione non viene inventata: il dettaglio conserva l’intero importo
mentre i mesi non allocabili mostrano un valore assente.
La scelta **Ripartisci per giorni · stima** distribuisce esplicitamente gli importi in proporzione ai giorni,
conservando il totale esatto al centesimo, anche per accrediti. Non cambia la fattura originale.
Le quantità stimate mantengono la precisione originaria e la somma delle quantità.

I dati documentati prevalgono su ricostruzioni riferite allo stesso intervallo. Il confronto dei consumi
usa le fatture dell’anno precedente quando disponibili, con i riepiloghi ricostruiti come fallback.
I grafici tariffari conservano i mesi mancanti; osservazioni incompatibili nello stesso mese
restano selezionabili singolarmente nel confronto e non vengono mediate senza indicazione.

## Annullamento di un’importazione

Selezionare **Annulla importazione**, verificare fatture e versioni da riattivare, poi confermare.
L’operazione è transazionale e registrata nella cronologia. Non cancella i PDF o le fatture:
marca come annullate quelle inserite dal batch e riattiva le versioni che il batch aveva sostituito.
Riepiloghi e discrepanze vengono ricalcolati dopo l’operazione.

Prima di confermare vengono controllati lo stato dell’archivio e le impronte dei dati salvati:

- Una revisione successiva dipendente deve essere annullata prima.
- Dati contabili o metadati dei documenti modificati dopo l’importazione bloccano l’operazione.
- Importazioni successive indipendenti possono restare nell’archivio.
- Se l’archivio cambia dopo l’anteprima di annullamento, serve una nuova verifica.
- I batch precedenti al supporto delle impronte non vengono ricostruiti silenziosamente e non sono annullabili.

Le impronte sono salvate nel database locale dalla migrazione 3 e non sono esposte dalle API di cronologia.
Le discrepanze derivate possono cambiare legittimamente quando arriva un mese passato;
non vengono confuse con modifiche dei dati contabili originali.

API: `POST /api/imports/{batch_id}/undo-preview` con `{}` restituisce un token;
`POST /api/imports/{batch_id}/undo` con `{"token":"..."}` esegue la conferma.
Entrambe richiedono il token di sessione HTTP. Le letture degli archivi precedenti restano senza migrazioni implicite.
