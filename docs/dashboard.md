# Dashboard locale

Dalla radice del progetto esegui `uv run python -m job_agent.web_dashboard`.
Si apre [Job Agent](http://127.0.0.1:8765/). Ferma il server con Ctrl+C.
Usa `--no-open` per lasciare chiuso il browser o `--port 8766` se la porta è occupata.

La pagina legge il database SQLite in sola lettura. Aggiorna ricarica i dati locali.
Nessuna chiamata ai modelli, sincronizzazione email o candidatura automatica.
Il link all'annuncio apre il sito esterno su richiesta. Il server è accessibile
ai processi locali sul Mac, quindi chiudilo dopo l'uso su un computer condiviso.

I conteggi in alto riguardano tutte le offerte. Seleziona un conteggio per filtrare
l'elenco e combina ricerca, categoria e priorità. Azzera filtri ripristina la vista.
Le valutazioni si riferiscono al profilo e modello correnti. Una descrizione senza
valutazione aggiornata appare come “da valutare”. Le scadenze derivano dalle valutazioni.
I PDF e i rapporti di verifica sono quelli della versione attiva in applications.
Gli invii registrati derivano dalle ricevute locali e possono riguardare una versione precedente.
