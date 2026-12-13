from job_agent.persistence.reviews import profile,cached,category
from datetime import date

def show(db,priority=None):
    cv,prefs=profile()
    rows=[]
    for j in db.execute("SELECT * FROM jobs WHERE fetch_status='retrieved' AND description IS NOT NULL"):
        v=cached(db,j,cv,prefs)
        if not v:
            continue
        dl=v['deadline_iso']
        status='scaduta' if dl and dl<date.today().isoformat() else v['priority']
        if priority and priority!=status: continue
        order=['alta','media','da verificare','bassa','scaduta'].index(status)
        rows.append((order,dl or '9999',j['id'],status,v,j))
    print('\nPriorità | Scadenza | ID | Azienda e ruolo | Categoria | Tecnici | Idoneità | Logistica')
    for _,dl,ident,status,v,j in sorted(rows):
        print(' | '.join([status,dl if dl!='9999' else '?',ident,j['company']+' · '+j['title'],
                          category(j['title'],j['description']),v['technical_count'],v['eligibility'],v['logistics']]))
        for flag in v['flags']:
            print('  !',flag)
    print(len(rows),'valutazioni aggiornate per profilo e modello correnti')
