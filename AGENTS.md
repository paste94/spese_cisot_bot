# Guida per agenti

Bot Telegram (pyTelegramBotAPI) che scrive spese su Google Sheets (gspread). È in produzione su un Raspberry Pi con circa 900 MB di RAM e Python 3.11. Uso, installazione e deploy sono in [README.md](README.md).

## Comandi

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest          # non usa rete, token o fogli veri
```

## Mappa

| File | Responsabilità |
| --- | --- |
| `src/main.py` | Avvio; `build_bot` collega tutto e fissa l'ordine degli handler |
| `src/config.py` | Costanti e percorsi |
| `src/expense.py` | `Expense` e lettura del messaggio |
| `src/handlers/expenses.py` | Flusso della spesa, domanda "divisa?", timeout |
| `src/handlers/reports.py` | `/mese`, `/categorie`, `/grafici` (sola lettura) |
| `src/handlers/sheet_links.py` | `/foglio`: imposta il foglio di un anno |
| `src/handlers/categories.py` | Proposta e scelta della categoria dopo il salvataggio |
| `src/suggester.py` | Prompt e controllo del suggerimento di categoria |
| `src/llm_gateway.py` | Unico punto che parla con un modello AI: impostazioni `LLM_*` e passaggio al modello successivo |
| `src/charts.py` | Posizione dei grafici e conversione PDF → PNG |
| `src/handlers/commands.py` | `/help`, `/about` |
| `src/handlers/buttons.py` | Attesa e blocco dei tocchi ripetuti, per tutti i pulsanti |
| `src/reminder.py` | Promemoria di dicembre per i fogli nuovi |
| `src/handlers/common.py` | Autorizzazione ed errori (`guarded`, `best_effort`) |
| `src/sheets.py` | Unico punto che parla con Google |
| `src/user_store.py` | Unico punto che legge e scrive `users/users.json`: un link per anno |
| `src/chat_registry.py` | ID delle chat per le notifiche, in `users/chats.json` (lo scrive il bot) |
| `src/logging_setup.py` | Log e oscuramento del token |
| `src/errors.py` | `UserError`: il suo testo viene mostrato in chat |
| `tests/conftest.py` | Bot vero con rete Telegram simulata |

## Regole da non rompere

- **Ordine degli handler:** telebot usa il primo che corrisponde. Quello delle spese accetta qualsiasi testo, quindi resta l'ultimo tra i messaggi.
- **Spese in attesa:** sono legate al messaggio con la domanda, non all'utente. Chi le toglie da `_pending` è l'unico a salvarle: evita perdite e doppioni.
- **Prima salvare, poi l'estetica:** le chiamate Telegram accessorie passano da `best_effort`, così un errore non fa perdere la spesa.
- **Notifiche:** solo per spese condivise e solo dopo un salvataggio confermato. Un invio fallito non deve toccare la spesa né gli altri destinatari.
- **Link per anno:** `GSHEET_URL` e `SHARED_URL` sono `{"anno": "link"}`. Non cancellare mai un link: gli anni passati sono lo storico, e uno sostituito nello stesso anno va in `SOSTITUITI`. Se manca l'anno in corso si rifiuta la spesa, senza ripiegare su quello vecchio.
- **Data unica:** anno (foglio) e mese (scheda) vengono dalla stessa lettura dell'ora, altrimenti a Capodanno non concordano.
- **Foglio condiviso:** cambiarlo lo cambia per tutti quelli che lo usano.
- **Scrittura sul foglio:** la ricerca della riga libera e la scrittura restano nello stesso lock.
- **Client Google:** se ne crea uno per operazione, con timeout. Riutilizzarlo causava blocchi sul Raspberry.
- **Categorie:** si scrivono solo dopo una scelta dell'utente e mai sopra una già presente. Vengono dalla scheda `Spese` di ogni foglio (sono diverse tra i fogli), con il testo esatto, spazi compresi. Prima di scrivere si ritrova la riga per contenuto, perché il foglio può essere stato riordinato.
- **Modello AI:** è facoltativo. Fornitore e modelli si cambiano solo dal `.env`, mai nel codice che lo usa. Se non suggerisce nulla, il motivo va sempre mostrato in chat (`Suggestion.reason`). Un suo errore non deve bloccare né la spesa né la scelta manuale. Inviare solo descrizione e categorie.
- **Grafici:** l'API non li esporta. Si esporta in PDF la zona di celle sotto il grafico e la si ritaglia con `pdftoppm`. Google limita le esportazioni (429 dopo circa 6 di seguito): una alla volta, mai tutte insieme.
- **Pulsanti:** si registrano solo con `Buttons.register`, mai direttamente su telebot: è lì che la tastiera diventa "⏳" e i tocchi successivi vengono ignorati. Se la funzione riesce deve aggiornare lei il messaggio (o usare `reusable=True`); per un pulsante senza più effetto solleva `ExpiredButton`.
- **Dati dei pulsanti:** `call.message.from_user` è il bot; l'utente è `call.from_user`. `callback_data` ha un limite di 64 byte.
- **Colonne del foglio:** si trovano dai titoli `Nome`, `Data` e `Speso`, mai da lettere fisse. `Nome` e `Data` esistono anche nella tabella dei guadagni: i tre titoli vanno presi dallo stesso blocco di colonne contigue.
- **Errori:** `UserError` per quelli previsti. Gli altri vanno nel log e in chat compare solo il tipo.
- **Percorsi:** sempre da `config.ROOT`, mai dalla cartella corrente.

## Limiti di sicurezza

- **Non aprire mai il `.env` reale**, né in locale né sul Raspberry: niente `cat`, `grep`, copie o script di prova che lo caricano. Lo modifica solo il proprietario; per nuove variabili si aggiorna `.env.example`. Lo legge soltanto il bot in esecuzione.
- Non leggere a schermo né committare `g-sheet-credentials.json`, `users/users.json`, `users/chats.json` e i log. I vecchi `bot.log*` contengono il token.
- Non lasciare `urllib3` a livello DEBUG: scrive il token nei log.
- Non avviare il bot in locale mentre gira in produzione (errore 409).
- Non scrivere sui fogli veri per fare prove.
- Non fare deploy né riavviare il servizio senza una richiesta esplicita.

## Quando modifichi il codice

Aggiungi un test per ogni comportamento cambiato e aggiorna README e questa mappa se cambiano uso o struttura. `docs/appunti-storici.txt` è solo storico e non descrive il codice attuale.
