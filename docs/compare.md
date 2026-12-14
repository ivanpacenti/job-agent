# Confronto delle bozze

Dalla radice del progetto, con i modelli locali già scaricati:

```sh
uv run python -m job_agent.compare
uv run --with 'sentence-transformers>=5.1,<6' --with 'transformers>=4.48,<5' --with sentencepiece python -m job_agent.evaluate_drafts
uv run --with 'sentence-transformers>=5.1,<6' --with 'transformers>=4.48,<5' --with sentencepiece python -m job_agent.compare --run --full --include-openai
```

Senza --run si vedono solo le candidature. Senza --include-openai si usano esclusivamente
qwen3:4b e qwen3:32b su Ollama locale. Con --include-openai, GPT-5.4-mini riceve per
la propria prova annunci, esperienze e contenuti delle bozze. In modalità --full riceve
anche le preferenze per il matching. Le chiamate OpenAI sono a pagamento. Controllare i
dati prima di usare questa opzione. Per limitare i casi aggiungere gli ID separati da spazi.

Il dataset usa tutte le descrizioni archiviate delle candidature attive nel filesystem,
anche se già inviate o scadute. Il programma non invia candidature. --full confronta anche
estrazione e matching su SQLite separati per modello e genera comunque le bozze per
confrontare gli stessi ruoli. Senza --full si isolano CV e lettere con suggerimenti di
matching vuoti. Le lettere dipendono dal CV di ciascun modello. La ricerca web è esclusa.

## Lettura dei report

- data/draft-benchmark.json confronta NLI prima e dopo la scomposizione sulle citazioni dei CV.
  Una transizione da neutral a entailment è un candidato da verificare manualmente.
- data/comparisons/run-*/summary.json include esiti, tempi, chiamate e costi stimati.
  Il tempo di generazione include i tentativi e, con --full, estrazione e matching.
  La verifica è misurata separatamente. La mediana considera solo le coppie riuscite.
  La prima candidatura può includere il caricamento dei modelli.
- Prima di consultare key.json, leggere i PDF in blind e compilare ratings.csv da 1 a 5
  per accuratezza, pertinenza e naturalezza. Controllare prima omissioni di esperienze,
  numeri, seniority e dichiarazioni non sostenute. Confrontare anche le generazioni fallite.
- I file provider-calls.jsonl registrano metadati per richiesta senza prompt. I costi
  usano USD per milione di token GPT-5.4-mini con prezzi 0.75 input, 0.075 cache e 4.50
  output. Il valore null segnala costi non determinabili. Zero per Ollama esclude energia
  e hardware. Non sono incluse ricerche web.
- I report e gli archivi locali contengono dati privati. Condividere solo summary.json
  se non occorre valutare il testo. Un conteggio NLI di zero frasi indica copertura assente.
  I giudizi NLI sono indicatori da controllare, non una misura certa di correttezza.
