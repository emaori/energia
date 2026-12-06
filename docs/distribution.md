# Immagini GHCR

Il workflow **Publish container** parte da un tag SemVer `v…`, riesegue l’intera CI
e pubblica soltanto se tutti i controlli passano. Produce un indice per `linux/amd64` e `linux/arm64`.
Versione, revisione Git, sorgente e licenza MIT sono registrate nelle etichette OCI.
Ogni piattaforma viene scaricata ed eseguita dopo la pubblicazione, verificando UI, utente e volume vuoto.

La versione stabile è `v0.1.0`, immagine `ghcr.io/emaori/energia:0.1.0`.
Il tag `latest` segue i rilasci stabili; Compose usa una versione esplicita.
Sono disponibili anche tag `sha-<revisione-completa>`; per fissare un’installazione si può usare il digest dell’indice.
La pubblicazione è stata verificata prima con `v0.1.0-rc.1` (versione Python `0.1.0rc1`);
le prerelease non aggiornano `latest`.

## Visibilità del primo pacchetto

GitHub crea il primo pacchetto come privato. Un amministratore deve renderlo pubblico nelle
[impostazioni del pacchetto](https://github.com/users/emaori/packages/container/energia/settings),
**Change visibility → Public**. La visibilità del pacchetto è separata da quella del repository:
non modificare la visibilità del repository per pubblicare l’immagine.
Il workflow usa soltanto `GITHUB_TOKEN` con `packages: write`; non servono credenziali di Sorgenia o token personali nella build.

Verifica anonima, senza leggere credenziali Docker o GitHub:

```sh
python scripts/check_registry.py --tag 0.1.0 --revision REVISIONE_COMPLETA
```

Il controllo verifica manifest di entrambe le architetture, configurazioni, etichette e accesso ai layer
con un token di sola lettura ottenuto in modo anonimo. Deve passare prima di dichiarare disponibile il download pubblico.

## Installazione e aggiornamento

Scaricare `compose.yaml` e avviare `docker compose up -d`: non serve compilare il codice.
Per usare un tag o digest diverso:

```sh
ENERGIA_IMAGE=ghcr.io/emaori/energia:0.1.0 docker compose pull
ENERGIA_IMAGE=ghcr.io/emaori/energia:0.1.0 docker compose up -d
```

Creare un backup prima di aggiornare. Il volume rimane separato dall’immagine.
L’immagine standard non contiene database, PDF o dati demo: l’archivio parte vuoto.
Per compilare da sorgente usare invece entrambi i file Compose, come indicato nella [guida Docker](docker.md).
