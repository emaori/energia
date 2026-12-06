# Controlli automatici

Il workflow **CI** parte su push a `main`, pull request e avvio manuale; è riutilizzabile dalla pubblicazione.
I permessi sono di sola lettura e le azioni esterne sono fissate a commit; gli aggiornamenti richiedono una modifica esplicita.
Non usa l’archivio personale né segreti dei portali dei fornitori.

- Python 3.11/3.13 e Node 24: parser, SQLite, importazioni, calcoli, API, backup e test JavaScript.
- Browser Chromium: desktop e mobile 320/390 px, tariffe indipendenti, PDF, importazione, correzione, annullamento e backup/ripristino.
- Artefatti: wheel/sorgenti, UI installata fuori dal checkout, contesto Docker e tutti gli strati dell’immagine finale.
- Compose: salute, utente non privilegiato, accesso locale, mesi fuori ordine, duplicati, rettifiche, persistenza dopo riavvio/ricreazione e ripristino su un secondo volume vuoto.

Il controllo degli artefatti inserisce canary sintetici in posizioni che devono rimanere escluse.
Rifiuta file personali e formati di credenziali riconoscibili prima della build; controlla che i canary
non finiscano nei package, nel contesto o negli strati dell’immagine. Non sostituisce la revisione dei file prima di un commit.
Gli screenshot conservati in caso di errore contengono esclusivamente dati sintetici e scadono dopo tre giorni.

Per ripetere localmente (ambiente virtuale con il package installato):

```sh
python -m pip install 'build>=1.2,<2'
python scripts/check_artifacts.py
python scripts/check_artifacts.py --docker
```

La variante Docker crea progetti, immagini e volumi con nomi univoci e rimuove soltanto quelli del controllo.
Servono Docker e Compose; i test browser richiedono l’extra `browser` e Chromium, come descritto nella guida dashboard.
