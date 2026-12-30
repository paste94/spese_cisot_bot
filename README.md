# Spese Cisot Bot

Bot Telegram che registra le spese di famiglia su Google Sheets. Gira su un Raspberry Pi.

## Come si usa

Scrivi al bot `<prezzo> <descrizione> [diviso]`:

| Messaggio | Risultato |
| --- | --- |
| `30 spesa diviso` | Va subito sul foglio condiviso |
| `12,50 pizza` | Il bot chiede se è divisa. Senza risposta entro 30 secondi va sul foglio personale |

Al posto di `diviso` funzionano anche `divisa`, `div`, `condiviso`, `condivisa`, `split`, `splittato` e `splittata`, sempre in fondo al messaggio.

Quando una spesa va sul foglio condiviso, il bot avvisa gli altri utenti che usano lo stesso foglio, con chi l'ha aggiunta, descrizione e prezzo. Le spese personali non vengono notificate.

Per ricevere gli avvisi ognuno deve aver scritto al bot almeno una volta in privato, anche solo `/start`.

| Comando | Risultato |
| --- | --- |
| `/mese` | Totale speso nel mese corrente |
| `/categorie` | Totale del mese diviso per categoria, con le percentuali |
| `/grafici` | Elenco dei grafici della scheda `Grafici`: tocchi un pulsante e arriva l'immagine |
| `/help`, `/about` | Guida e informazioni |

`/mese` e `/categorie` mostrano i due fogli separati. Nel personale contano la colonna `Speso reale`, cioè il prezzo già diviso; nel condiviso la colonna `Speso`, con le spese di tutti. Le spese aggiunte dal bot non hanno categoria finché non la scegli nel foglio: fino ad allora compaiono come "Senza categoria".

## Come deve essere fatto il foglio

Serve una scheda per ogni mese: `Gen`, `Feb`, `Mar`, `Apr`, `Mag`, `Giu`, `Lug`, `Ago`, `Set`, `Ott`, `Nov`, `Dic`. Il bot trova le colonne dal titolo, quindi l'ordine è libero:

| Titolo | Contenuto |
| --- | --- |
| `Nome` | descrizione |
| `Data` | giorno del mese |
| `Speso` | prezzo |

- I tre titoli stanno sulla stessa riga, entro le prime 10, senza colonne con il titolo vuoto in mezzo. Maiuscole e spazi attorno non contano.
- Altre tabelle affiancate, come quella dei guadagni, vanno separate da una colonna vuota.
- La spesa va nella prima riga sotto i titoli in cui queste tre celle sono vuote.

Il foglio va condiviso in modifica con l'indirizzo `client_email` che trovi in `g-sheet-credentials.json`.

## Installazione

Servono Python 3.11 o successivo e `pdftoppm`, usato per i grafici (`sudo apt install poppler-utils`).

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env                              # inserisci il token di BotFather
cp users/users.json.example users/users.json      # inserisci utenti e fogli
```

Copia nella cartella principale anche `g-sheet-credentials.json`, la chiave del service account Google.

In `users/users.json` ogni utente ha:

| Campo | Significato |
| --- | --- |
| `USERNAME` | Username Telegram senza `@`, maiuscole comprese |
| `GSHEET_URL` | Link del foglio personale |
| `SHARED_URL` | Link del foglio condiviso |

Per cambiare foglio modifica i link in questo file: valgono subito, senza riavviare il bot.

Il bot si prova in locale con `venv/bin/python src/main.py`, ma prima va fermato sul Raspberry: Telegram accetta una sola istanza per token.

## Servizio sul Raspberry

Il bot è un servizio systemd dell'utente `pi`, in `/home/pi/Applications/spese_cisot_bot`. Prima installazione:

```bash
mkdir -p ~/.config/systemd/user
cp service/telegram-bot.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now telegram-bot
sudo loginctl enable-linger pi    # avvio all'accensione, anche senza login
```

| Operazione | Comando |
| --- | --- |
| Stato | `systemctl --user status telegram-bot` |
| Riavvio | `systemctl --user restart telegram-bot` |
| Arresto | `systemctl --user stop telegram-bot` |
| Log in tempo reale | `journalctl --user -u telegram-bot -f` |
| Log degli ultimi giorni | file in `log/` |

## Aggiornamento

Sul Raspberry, nella cartella del progetto:

```bash
git rev-parse --short HEAD        # annota la versione attuale
git pull --ff-only
venv/bin/pip install -r requirements.txt
systemctl --user restart telegram-bot
systemctl --user status telegram-bot
```

Per tornare indietro: `git switch --detach <versione annotata>` e poi riavvia il servizio.

Il bot crea da solo `users/chats.json`, con gli ID delle chat per gli avvisi. Se lo cancelli, ognuno deve riscrivere al bot.

Le spese in attesa di risposta sono solo in memoria: un riavvio in quei 30 secondi le perde.

## Problemi comuni

| Sintomo | Cosa controllare |
| --- | --- |
| Il bot non risponde | Stato del servizio e log |
| `Error code: 409` nei log | Un'altra istanza usa lo stesso token |
| `Error code: 502` o timeout nei log | Problema di rete o di Telegram: il bot riprova da solo |
| Un utente non riceve gli avvisi | Deve scrivere `/start` al bot e avere lo stesso `SHARED_URL` |
| "Non sei autorizzato" | `USERNAME` in `users/users.json` |
| "users.json non è valido" | Virgole, virgolette e parentesi vicino alla riga indicata |
| "Troppi grafici in poco tempo" | Limite di Google: aspetta un minuto |
| "Accesso negato al foglio" | Condividi il foglio con l'indirizzo indicato nel messaggio |
| "Nel foglio manca la scheda" | Crea la scheda del mese |
| "Non trovo le colonne" | Titoli `Nome`, `Data` e `Speso` nella scheda del mese |

## Sviluppo

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest
```

Architettura e regole per modificare il codice sono in [AGENTS.md](AGENTS.md).
