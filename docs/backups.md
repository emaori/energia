# Backup e ripristino

Nella vista **Storico**, **Scarica backup ZIP** esporta database, tutti i PDF registrati
(anche delle versioni sostituite o annullate), provenienza, correzioni e cronologia.
Il manifest contiene versione del formato, versione dello schema e SHA-256/dimensione di ogni file.
Lo ZIP contiene dati personali e non è cifrato: conservarlo con gli stessi accorgimenti dei PDF originali.
I file del volume non registrati nel database e gli altri backup non vengono inclusi.

## Comando locale

```sh
energia-backup --data-dir /percorso/archivio create --output /percorso/sicuro/energia.zip
energia-backup verify /percorso/sicuro/energia.zip
energia-backup --data-dir /percorso/nuovo-archivio restore /percorso/sicuro/energia.zip --confirm
```

La destinazione di un backup deve essere nuova: un file esistente non viene sovrascritto.
Senza installare il comando si può usare `python -m energia.backup` con gli stessi argomenti.
In Docker, i comandi operano sul volume `/data`:

```sh
docker compose exec energia energia-backup create --output /data/backups/manuale.zip
docker compose cp energia:/data/backups/manuale.zip ./energia.zip
```

È possibile ripristinare anche su un’installazione pulita. In Docker usare la UI oppure copiare
lo ZIP nel volume ed eseguire il comando con `--confirm`. Non eseguire due server sullo stesso volume.

## Ripristino dalla UI

1. Caricare lo ZIP nella vista **Storico**.
2. Controllare data, numero di fatture e PDF verificati.
3. Selezionare **Conferma e sostituisci archivio**.

La sola anteprima conserva file temporanei ma non cambia le fatture. Scade dopo 15 minuti;
**Annulla** rimuove i temporanei. Se l’archivio cambia dopo l’anteprima, serve una nuova verifica.
Prima della sostituzione viene salvato `backups/before-restore-…zip` nel volume locale.
La UI mostra il nome della copia; il comando restituisce lo stesso riferimento.
I PDF precedenti non più registrati possono restare nel volume, ma non entrano nei totali o nei nuovi backup.

Il ripristino rifiuta ZIP corrotti, file extra, percorsi esterni, link, nomi duplicati,
schemi sconosciuti o alterati, riferimenti mancanti e PDF non corrispondenti alle impronte.
Limiti: 256 MiB compressi, 1 GiB espansi, database di 128 MiB e 4098 elementi ZIP.
Le copie richiedono spazio libero aggiuntivo sul volume; i backup automatici non vengono eliminati da soli.

## Coerenza, migrazioni e recupero

SQLite viene copiato con l’API di backup, includendo i dati già confermati anche se è attivo il WAL.
Le operazioni Energia coordinano l’accesso tramite lock del filesystem (Linux/macOS); non aggiungono file
per le sole letture. Durante una sostituzione le altre richieste attendono e le connessioni SQLite
vengono riaperte sul nuovo archivio. Fermare eventuali strumenti esterni che scrivono direttamente su SQLite.

Prima di aggiornare uno schema esistente, l’apertura in scrittura salva un backup verificabile
`backups/before-migration-vN-…zip`. Se il backup fallisce, la migrazione non parte.
La creazione di un archivio vuoto non richiede una copia precedente. Le letture degli schemi supportati
più vecchi non provocano migrazioni o backup impliciti.

Prima di installare i file ripristinati viene scritto e sincronizzato un registro con le copie dei file
precedenti. Un errore ripristina lo stato precedente; se il processo si interrompe durante la sostituzione,
il successivo accesso Energia completa il recupero dal registro. Se il registro o le copie risultano
danneggiati, l’accesso viene bloccato: conservare il volume e ripartire dall’ultimo ZIP verificato.
I backup locali restano nello stesso volume e non proteggono dalla perdita del disco: copiarli anche altrove.
