# Docker Compose

Servono Docker Engine con il plugin Compose oppure Docker Desktop. Un solo servizio contiene
server, API e UI; SQLite e PDF rimangono nel volume `archive`, montato su `/data`.

```sh
docker compose up -d
docker compose ps
```

Aprire <http://127.0.0.1:8098>. Porta alternativa: `ENERGIA_PORT=8099 docker compose up -d`.
La pubblicazione è limitata a `127.0.0.1`; non esporre direttamente questo server personale su Internet.
L’immagine usa UID/GID `10001:10001`, filesystem di sistema in sola lettura e `/tmp` temporaneo.
Il controllo di salute interroga `/api/health`, senza dipendenze esterne.

## Aggiornamento e persistenza

Creare prima un [backup](backups.md). L’immagine precompilata è descritta in [distribuzione](distribution.md).

```sh
docker compose pull
docker compose up -d --force-recreate
docker compose logs --tail=50
```

`docker compose restart`, la ricreazione del container e `docker compose down` conservano il volume.
`docker compose down -v` elimina invece l’archivio: non usarlo per aggiornare.
Il container non contiene dati di esempio o personali. Il generatore sintetico resta un comando separato.

Il volume nominato viene inizializzato con i permessi corretti. Un bind mount alternativo deve essere
scrivibile dall’UID 10001; non montare l’archivio in due installazioni in scrittura contemporaneamente.
`ENERGIA_IMAGE` permette di scegliere un tag di immagine diverso.

Il contesto Docker ammette solo codice e metadati del package. Database, PDF, backup, credenziali,
fixture e directory personali sono esclusi da `.dockerignore` e non vengono copiati nell’immagine.

## Compilazione da sorgente

```sh
docker compose -f compose.yaml -f compose.build.yaml up -d --build
```

L’override usa il tag locale `energia:local`. Per aggiornare da sorgente: `git pull` e ripetere il comando.
Non richiede accesso a GHCR; il volume e la configurazione sono gli stessi della variante precompilata.
