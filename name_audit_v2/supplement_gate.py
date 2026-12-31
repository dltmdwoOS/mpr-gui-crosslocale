"""Apply the frozen 160-row quality rule to a supplemental run, without reading gold answers."""
import argparse
from recovery import N, T, X, EXTRA, read, choose, export, extra_slots

def plan(suite):
    from panel_replay import prepare
    m=EXTRA[suite]
    z=prepare(m,X.parent/suite,N/'reviewed'/suite,known=(m,))
    assert z.plan.get('draft') in (None,False)
    assert {s:g['n']for g in z.groups for s in g['checks']}==extra_slots(suite)
    return z

def decision(suite):
    m=EXTRA[suite]
    root=X.parent/suite/m
    for ed in ('p01','p02'):
        p=root/ed/'probe.json'
        if not p.is_file()or read(p)['pass_gate']:break
        export(m,ed,suite)
    return choose(m,suite)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('suite',choices=EXTRA)
    ap.add_argument('--choice',action='store_true')
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--probe',action='store_true')
    a=ap.parse_args()
    assert __debug__ and not (a.choice and a.run)
    suite=a.suite
    if a.choice:
        edition=decision(suite)
        print(edition)
    else:
        import panel
        z=plan(suite)
        if suite=='four25':panel.REG[z.m]=read(N/'four25_weights.json')
        # Only allow the slower replay after a failed calibration. Never retry a successful edition.
        if a.run:assert decision(suite)=='p02' and (T/f'rejected_{suite}_p01.json').exists()
        a.model=z.m
        a.edition='p02'
        a.limit=1
        a.budget=1792
        panel.go(a,z)
