# Compatibilità e problemi comuni

## Compatibilità dichiarata

| Documento | Supporto iniziale |
| --- | --- |
| Sorgenia Luce con testo, Scontrino, Box offerta ed Elementi di dettaglio | Formati verificati; fasce, quote, imposte e letture con provenienza |
| Sorgenia Gas con gli stessi elementi | Formati verificati; scaglioni, IVA, letture e conversioni conservati |
| Sorgenia con impaginazione diversa o dettagli incompleti | Può essere rifiutato; serve una verifica del formato |
| Acinque Luce con testo, Scontrino, Box offerta, imposte e letture | Formati con canone TV, fasce F1/F2/F3, potenza e letture con provenienza |
| Acinque Gas con gli stessi elementi | Formati con conversione mc/Smc, potere calorifico, letture e codice REMI conservati |
| Scansione, PDF cifrato, altri fornitori | Non supportati; nessun OCR o fallback AI |

La compatibilità è stata confrontata privatamente con 24 fatture originali.
I test pubblici usano esclusivamente fixture sintetiche: non certificano ogni formato del fornitore.
Le letture diminuite non vengono interpretate automaticamente come consumi negativi;
prezzi stampati non riconciliati restano disponibili con l’indicazione di dato non validato.

## Avvio e volume

```sh
docker compose ps
docker compose logs --tail=50
```

- **Porta occupata:** scegliere un’altra porta con `ENERGIA_PORT=8099 docker compose up -d`.
- **Permesso negato su /data:** preferire il volume nominato. Un bind mount deve essere scrivibile da UID/GID `10001:10001`; non aprire permessi a tutti.
- **Pacchetto/tag non trovato:** controllare `ENERGIA_IMAGE` e i tag pubblicati; non tutte le prerelease hanno il tag `latest`.
- **Host non autorizzato:** usare l’indirizzo locale documentato. Un hostname aggiuntivo richiede `--allow-host`; l’esposizione Internet e l’autenticazione non sono incluse.
- **Spazio esaurito:** conservare prima una copia esterna del backup, poi controllare spazio del volume e copie precedenti. Non eliminare database o PDF per tentare di sbloccare una migrazione.

## Importazione

| Codice/messaggio | Azione |
| --- | --- |
| `unsupported_format` | Verificare fornitore e impaginazione supportati |
| `missing_details` | Scaricare il PDF completo degli Elementi di dettaglio |
| `text_unavailable` | Il documento non ha testo estraibile; una scansione non è gestita |
| `encrypted_pdf` / `invalid_pdf` | Usare il PDF originale leggibile e non cifrato |
| `input_limit` | Ridurre il lotto; upload 32 MiB/100 file, singolo PDF 20 MiB/100 pagine |
| Anteprima scaduta o archivio cambiato | Rianalizzare i file prima di confermare |
| Sovrapposizione o revisione | Scegliere esplicitamente sostituzione o mantenimento; il PDF precedente resta nello storico |
| Fornitura da associare | Controllare casa/utenza; non unire contatori diversi per eliminare l’avviso |
| Dato essenziale mancante | Verificare PDF e correzioni motivate disponibili; non inserire uno zero per aggirare il controllo |

Il dettaglio di una discrepanza rinvia alla fattura fonte. “Effetto economico non accertato”
indica che la differenza non dimostra da sola un addebito errato; zero significa invece assenza di impatto verificata.
Un indice PUN/PSV non validato non entra nei grafici come zero.

## Backup, ripristino e aggiornamento

La UI accetta solo backup Energia verificati. Uno ZIP di bollette va in **Importa**, non in **Ripristino**.
Se l’archivio cambia dopo l’anteprima di ripristino, ricaricare il backup e controllare di nuovo.
Se manca un PDF o la sua impronta è diversa, recuperare il file esatto da una copia valida:
non modificare l’impronta nel database.

Un backup automatico fallito impedisce la migrazione. Conservare il volume, risolvere la causa
(spazio, permessi, PDF mancante) e riprovare. Un registro di ripristino danneggiato richiede recupero
da una copia verificata; non cancellare il registro per forzare l’avvio.
Vedere [backup e recupero](backups.md). Per una segnalazione usare soltanto le informazioni ammesse in [CONTRIBUTING](../CONTRIBUTING.md).
