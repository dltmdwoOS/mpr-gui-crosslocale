"""Read the existing status and receipts only. No inference, fetch or scheduling."""
from base import *
import sys,shutil
def progress(t):
    for f in sorted(X.glob('20*T*_'+t+'_*')):
        if not f.is_dir():continue
        r=read(f/'status.json') if (f/'status.json').is_file() else {}
        exit_code=(f/'exit_code').read_text().strip() if (f/'exit_code').is_file() else '-'
        s={k:r[k] for k in ['time','status','stage','task','model','completed','processed','rows','total','eta_s','rows_per_s','peak_reserved_gib','headroom_gib','vram_free_gib','disk_free_gib'] if k in r}
        if '/'+t in ('/bridge','/series') and exit_code=='-' and (f/'console.log').exists():
            s['last']=(f/'console.log').read_text().splitlines()[-1:][0][:175] if (f/'console.log').stat().st_size else ''
        print(f.name,'exit',exit_code,s)
if __name__=='__main__':
    print(now(),round(shutil.disk_usage(X).free/2**30,1),'GiB free')
    for t in sys.argv[1:] or ['translation','bridge','solver','series','panel']:progress(t)
