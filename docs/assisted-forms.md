# Compilazione assistita

Usa un ID già presente nel database. Per ispezionare un portale dal Mac puoi eseguire

```sh
uv run --with playwright python -m playwright install chromium
uv run --with playwright python -m job_agent.approve ID --inspect
```

La modalità di ispezione apre la pagina in un browser senza profilo personale. Riporta tipi, ambiguità e campi riconosciuti. Non scrive nei campi e non carica documenti. Il portale riceve una normale visita. Nessuna chiamata a un modello.

Per una candidatura con PDF già generati usa

```sh
uv run --with playwright python -m job_agent.approve ID --fill
```

Per avviare subito fino a cinque candidature con PDF validi in ordine di match usa

```sh
uv run --with playwright python -m job_agent.approve --top 5 --fill --attach
```

Puoi anche specificare più ID separati da spazi. Ogni candidatura apre una finestra isolata. Con `--fill` i dati vengono inseriti senza altre conferme. Con `--attach` i PDF possono essere trasmessi subito. Non viene registrata una decisione di approvazione umana. Per le bozze che richiedono revisione resta disponibile il comando senza `--fill`.

Quando viene riconosciuta una domanda motivazionale univoca, il generatore configurato riceve il CV senza intestazione, l'annuncio e la domanda. Una prima risposta può avere un costo API. Le risposte sono riutilizzate localmente a parità di contenuto. Usa `--no-ai` per disattivare la generazione oppure `--motivation` per una risposta manuale su un singolo ID. Controlla ogni finestra prima dell'invio manuale. Premi Invio nel terminale solo quando vuoi chiuderle tutte.

## Portali

Per gli indirizzi riconosciuti di Ashby, Lever, Greenhouse, SmartRecruiters e Workday il programma prepara il percorso in base all'URL. I portali possono comunque richiedere accesso, passaggi manuali o percorsi diversi. Su un dominio aziendale puoi indicare la pagina esatta con `--site`, anche per l'ispezione. Deve essere HTTPS sullo stesso host della sorgente registrata. Controlla che l'annuncio sia quello giusto.

```sh
uv run --with playwright python -m job_agent.approve ID --inspect --site 'https://careers.example.org/jobs/42/apply'
```

Nel file privato `profile/profile.json` puoi impostare le chiavi facoltative `linkedin`, `github`, `location`, `city`, `country`. Usa gli URL dei profili e il nome completo del paese. La città può derivare dalla prima parte della località del CV. Se LinkedIn manca, usa `--linkedin` oppure imposta il link in `profile/linkedin.txt` prima di partire.

Il riconoscimento locale valuta tipo, etichetta, attributi di accessibilità, autocomplete, identificativi e placeholder. I campi ambigui e quelli già compilati restano manuali. Consensi, domande aperte, retribuzione, permessi di lavoro, captcha, frame visibili e passaggi tra pagine richiedono intervento umano.

## Test

```sh
uv run --with playwright python scripts/test_browser.py
```

La suite usa Chromium e pagine simulate con richieste intercettate da Playwright. Copre diversi layout e lingue, non equivale a una verifica in produzione dei singoli portali. Ogni modifica inviata al repository avvia anche la suite browser su GitHub Actions.

## Alternare portali diversi

Per esaminare le offerte recuperate nel database, anche senza PDF, esegui

```sh
uv run --with playwright python -m job_agent.approve --inspect --top 8 --portals lever greenhouse smartrecruiters workday
```

Per compilare soltanto i portali scelti usa lo stesso filtro con `--fill` al posto di `--inspect`. Il programma alterna le piattaforme disponibili, mantenendo l’ordine di match all’interno di ciascuna per la compilazione. Il limite è complessivo. I portali senza offerte idonee vengono saltati.

Il comando `uv run --with playwright python scripts/check_portals.py` controlla quattro URL pubblici di esempio indipendenti dal database. Le offerte possono scadere. Il risultato ready segnala campi plausibili, senza verificare scrittura o invio.
