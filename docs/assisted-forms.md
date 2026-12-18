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

Aggiungi `--attach` solo se vuoi caricare i PDF dopo avere verificato dati, indirizzo e documenti e digitato APPROVO. Il portale può salvare dati e file subito. Controlla il risultato nel browser, completa i campi mancanti e invia personalmente. RIPROVA ripete la compilazione dei contatti vuoti senza ripetere un caricamento già tentato.

## Portali

Per gli indirizzi riconosciuti di Ashby, Lever, Greenhouse, SmartRecruiters e Workday il programma prepara il percorso in base all'URL. I portali possono comunque richiedere accesso, passaggi manuali o percorsi diversi. Su un dominio aziendale puoi indicare la pagina esatta con `--site`, anche per l'ispezione. Deve essere HTTPS sullo stesso host della sorgente registrata. Controlla che l'annuncio sia quello giusto.

```sh
uv run --with playwright python -m job_agent.approve ID --inspect --site 'https://careers.example.org/jobs/42/apply'
```

Nel file privato `profile/profile.json` puoi impostare le chiavi facoltative `linkedin`, `github`, `location`, `city`, `country`. Usa gli URL dei profili e il nome completo del paese. La città può derivare dalla prima parte della località del CV. Se LinkedIn manca, la compilazione può chiedere e memorizzare il link in `profile/linkedin.txt`.

Il riconoscimento locale valuta tipo, etichetta, attributi di accessibilità, autocomplete, identificativi e placeholder. I campi ambigui e quelli già compilati restano manuali. Consensi, domande aperte, retribuzione, permessi di lavoro, captcha, frame visibili e passaggi tra pagine richiedono intervento umano.

## Test

```sh
uv run --with playwright python scripts/test_browser.py
```

La suite usa Chromium e pagine simulate con richieste intercettate da Playwright. Copre diversi layout e lingue, non equivale a una verifica in produzione dei singoli portali. Ogni modifica inviata al repository avvia anche la suite browser su GitHub Actions.
