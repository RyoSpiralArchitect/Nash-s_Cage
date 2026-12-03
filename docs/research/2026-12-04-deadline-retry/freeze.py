"""Local registration receipt, not an externally timestamped registration."""
import hashlib,json
from pathlib import Path
from datetime import datetime,timezone
base=Path(__file__).resolve().parent
files=['plan.json','DESIGN.ja.md','run.py','freeze.py']
obj={'registered_at_utc':datetime.now(timezone.utc).isoformat(),'sha256':{p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in files},'scope':'local pre-run content seal; not independent timestamping'}
with (base/'freeze.json').open('x') as f:
    json.dump(obj,f,sort_keys=True,indent=2)
    f.write('\n')
print(obj['registered_at_utc'])
