"""Helpers for fresh replay without any data dependencies on the original server."""
import resource, shutil, sqlite3
from pathlib import Path
from base import X,sha,pack

GIB=2**30

def memory():
    c=Path('/sys/fs/cgroup')
    used=int((c/'memory.current').read_text())
    inactive=int(dict(row.split() for row in(c/'memory.stat').read_text().splitlines())['inactive_file'])
    bound=(c/'memory.max').read_text().strip()
    cap=min(int(bound)if bound.isdigit()else 45*GIB,45*GIB)
    return dict(used_gib=round(used/GIB,3),headroom_gib=round((cap-used+inactive)/GIB,3),
                disk_free_gib=round(shutil.disk_usage(X).free/GIB,3))

def guard(torch,loading=False):
    state=memory()
    free,capacity=torch.cuda.mem_get_info(0)
    cached=torch.cuda.memory_reserved(0)-torch.cuda.memory_allocated(0)
    state.update(vram_free_gib=round(free/GIB,3),vram_capacity_gib=round(capacity/GIB,3),
                 peak_reserved_gib=round(torch.cuda.max_memory_reserved()/GIB,3),
                 rss_peak_gib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20,3))
    if (state['disk_free_gib']<15 or state['headroom_gib']<(17 if loading else 5)
        or free<3*GIB or free+cached<(34 if loading else 6)*GIB):
        raise RuntimeError('Resource guard stopped worker '+str(state))
    return state

def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)

def batch_digest(indices,table):
    return sha(pack([(i,table[i][0],table[i][1])for i in indices]))
