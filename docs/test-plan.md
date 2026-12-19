# Piano di verifica

Installare il package come indicato nel README ed eseguire `make check` prima di concludere una modifica.

| Verifica | Risultato atteso |
| --- | --- |
| Avvio con `make dev` | UI raggiungibile sulla porta 8097; eventuale sito sulla 8096 resta attivo |
| `GET /api/health` | Stato ok e versione dell’applicazione |
| UI e risorse CSS/JS | Risposte HTTP 200 con tipo di contenuto corretto |
| Percorsi privati o sconosciuti | HTTP 404; nessun elenco di directory |
| `HEAD` | Intestazioni coerenti, senza corpo |
| Esclusioni Git | PDF, dati, database, backup e credenziali ignorati; codice e documentazione ammessi |
| Contesto Docker | Sono ammessi solo metadati e sorgenti; file personali esclusi anche sotto src/ |
| SQLite | Round trip esatto, più fatture per mese e periodi su più mesi |
| Vincoli | Riferimenti incrociati e duplicati rifiutati; date e tipi verificati |
| Transazioni | Rollback dell’intera fattura e del batch; savepoint annidati |
| Migrazioni | Inizializzazione ripetibile, aggiornamento atomico e rifiuto di versioni incompatibili |
| Fixture PDF | Lettura indipendente con pypdf, 3 pagine e importi corrispondenti ai risultati attesi |
| Demo | PDF/manifest riproducibili, IVA e totali riconciliati, revisioni e mesi mancanti conservati |
| Isolamento demo | Rifiuto di directory popolate e symlink; nessun archivio parziale se la generazione fallisce |
| Migrazione JSON | Dati e decimali identici, PDF verificati, riesecuzione senza duplicati |
| Destinazione privata | Rifiuto di Git, collegamenti a Git, sorgenti cambiate, file alterati e archivi estranei |
| Parser estendibili | Due fornitori sintetici producono lo stesso modello, persistibile senza adattatori; precisione e provenienza conservate |
| Sorgenia Luce | PDF sintetici con righe native e demo; fasce, prezzi esatti, imposte, letture e box su più pagine |
| Sorgenia Gas | Scaglioni, IVA multipla, periodo su più mesi, conversione e cambio numerazione del contatore conservati |
| Acinque Luce | Scontrino con quote e potenza, canone TV distinto, fasce F1/F2/F3 e letture con matricola e potenza impegnata |
| Acinque Gas | Quote, accise Smc, conversione mc/Smc con PCS e REMI, indice PSV e spread conservati |
| Varianti Acinque | Frontespizio dopo pagine ARERA, accise a scaglioni, addizionale, detrazioni, ricalcoli e storni |
| Errori parser | Formato sconosciuto, dettaglio assente e ambiguità distinti; riferimenti o provenienza errati rifiutati |
| Lettura PDF | Testo normale/layout, hash e pagine coerenti; limiti, PDF corrotti, cifrati e senza testo segnalati |
| Controlli economici | Totali, righe, IVA, fasce, formule e dati mancanti distinti; nessuna correzione silenziosa |
| Copertura annua | Mesi mancanti, stime e fatture tra due anni espliciti; percentuali solo su coperture confrontabili |
| Importazione incrementale | Anteprima senza scritture; PDF/ZIP fuori ordine, duplicati per hash e identità, revisioni esplicite |
| Conferma | Stato cambiato o piano scaduto rifiutati; warning confermati e riepiloghi ricalcolati con mesi passati |
| Fallimenti importazione | Rollback batch e rimozione dei soli nuovi PDF; file esistenti conservati |
| ZIP | Traversal, symlink, nomi duplicati, cifratura e superamento limiti rifiutati |
| API HTTP | Archivio vuoto, filtri, revisioni, riepiloghi, CSV e errori JSON verificati con richieste reali |
| Download PDF | Identificativi registrati, hash, HEAD, percorsi arbitrari e symlink verificati |
| Scritture HTTP | Token, origine e limiti upload; anteprima e conferma separate |
| Parità tariffe | Tooltip per serie con percentuali mensili/annue e motivi dei valori mancanti, mouse/tastiera/tocco; confronto in evidenza con differenza assoluta, intervalli invalidi, trend mensile/annuo, filtri locali, più fatture e componenti offerta |
| Sintesi consumi/spese | Mesi omologhi per fornitura, basi zero/ricostruite, composizione esatta, TV e periodi non allocabili |
| Consultazione bollette | Ricerca italiana/multiperiodo/date, ordinamento e CSV identici alla lista; navigazione e filtri distinti per utenza |
| Discrepanze e CSV | Evidenze native/legacy, scostamenti esatti, fonti registrate con pagine valide, filtri/reset e export contestuali con dati mancanti distinti da zero |
| Dashboard | Dati via API, anni dinamici, tariffe PUN/PSV, dettaglio, CSV e PDF |
| Browser sintetico | Desktop/mobile 320 e 390 px; filtri tariffari indipendenti, tema e assenza di overflow |
| Correzioni manuali | Valori originali, motivazione, pagina e provenienza conservati; nuova anteprima ricontrollata |
| Importazione browser | Upload, PDF affiancato, correzione e conferma con aggiornamento della dashboard |
| Copertura reale | Giorni mancanti anche con 12 mesi, ripartizioni documentate e stime con centesimi conservati |
| Preferenza fonti | Consumi e tariffe documentati prevalgono su ricostruzioni dello stesso periodo |
| Annullamento | Ripristino versione precedente, dipendenze, modifiche successive, snapshot assente e rollback verificati |
| Storico browser | Annullamento confermato, stato aggiornato e PDF ancora disponibile |
| Docker | Utente non privilegiato, salute, volume persistente dopo riavvio e ricreazione; UI e importazione con dati sintetici |
| Backup/ripristino | Snapshot con WAL attivo, versioni e PDF, restore su directory vuota, anteprima obsoleta, errori e recupero dopo interruzione |
| Backup ostile | ZIP corrotti, link, traversal, file extra, impronte e schema alterati rifiutati |
| Backup browser/API | Download protetto, caricamento, anteprima e conferma con copia precedente |
| CI artefatti | Credenziali riconoscibili rifiutate; canary sintetici assenti da package, contesto e tutti gli strati finali |
| Pubblicazione | Tag prerelease dopo CI, indice amd64/arm64, esecuzione delle due architetture, etichette OCI e accesso anonimo |
| Documentazione | README per installazione pulita, aggiornamento, backup, compatibilità, diagnosi e contributi con soli dati sintetici |
| Flusso completo | Archivio vuoto, ZIP fuori ordine, duplicati, rettifica, sostituzione immagine e ripristino su secondo volume vuoto |
| Confronto privato | Copie temporanee esterne a Git; importazione diretta, migrazione, backup/ripristino e input invariati; nessun dato reale nei risultati pubblici |
| Package Python | Wheel e sorgenti senza dati privati; UI inclusa e avviabile dopo installazione |

I test HTTP usano una porta temporanea assegnata dal sistema.
Le verifiche del contesto Docker e del package vanno ripetute quando cambiano le regole di distribuzione.
Il repository usa esclusivamente dati di prova sintetici.

Il protocollo di rilascio è descritto in [verifica del rilascio](release-verification.md).
