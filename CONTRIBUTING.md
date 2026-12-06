# Contribuire a Energia

Supporto e revisione dei contributi sono **best effort**, senza SLA o garanzia di supporto per ogni fornitore.
Prima di proporre cambiamenti estesi, descrivere problema, formato e comportamento atteso in una issue.
Per un problema di importazione controllare prima [compatibilità e diagnosi](docs/troubleshooting.md).

## Segnalazioni senza dati personali

Indicare versione Energia, sistema/architettura, metodo di installazione, codice dell’errore e passi minimi.
Usare soltanto dati fittizi, log sanitizzati e PDF ricostruiti da zero.
Non caricare bollette reali, nemmeno oscurate: testo, livelli e metadati possono conservare informazioni nascoste.
Non allegare database, backup, indirizzi, POD/PDR, numeri cliente, credenziali o screenshot personali.
Controllare anche la cronologia Git prima di pubblicare un branch.

## Sviluppo e verifiche

Seguire l’installazione locale nel README, poi eseguire:

```sh
make check
python -m pip install 'build>=1.2,<2'
python scripts/check_artifacts.py
```

Per modifiche a UI e flussi: `python -m pip install -e '.[browser]'`,
`python -m playwright install --with-deps chromium` e `python tests/browser_smoke.py`.
Per Docker: `python scripts/check_artifacts.py --docker`.
I test generano dati sintetici e archivi temporanei; non puntarli al proprio volume in uso.

Conservare la precisione decimale, la provenienza e i valori originali delle fatture.
Non risolvere un’anomalia inventando consumi, prezzi, periodi o importi.
Tenere separati parser, modello comune, controlli, persistenza e UI.
Aggiornare documentazione e [piano di verifica](docs/test-plan.md) insieme al comportamento.

## Parser e compatibilità

Seguire la [guida ai nuovi parser](docs/adding-a-parser.md).
Ogni formato deve avere riconoscimento esplicito, versione e test con fixture sintetiche.
Un nuovo formato Sorgenia richiede la stessa attenzione di un nuovo fornitore: il nome da solo non prova la compatibilità.
Le fixture devono essere costruite con dati fittizi e senza leggere documenti privati.

La licenza del progetto è [MIT](LICENSE); proporre solo codice e materiale che si è autorizzati a condividere con questa licenza.
