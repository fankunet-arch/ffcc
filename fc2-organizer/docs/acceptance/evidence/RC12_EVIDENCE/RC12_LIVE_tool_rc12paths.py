"""Shared paths for the rc12 TC-15 check scripts. RC12_AUD selects the audit root (default: second run, build 98677dd)."""
import glob, os
AUD = os.environ.get('RC12_AUD', r'C:\Claude\Projects\UserProjects\ffcc-audit-rc12b-20261202')
REP = os.path.join(AUD, 'home', 'reports')
EV = os.path.join(AUD, 'evidence')


def pairs():
    p = sorted(glob.glob(os.path.join(REP, 'preview-*.csv')))
    s = sorted(glob.glob(os.path.join(REP, 'result-*.csv')))
    assert len(p) == len(s) and p, (p, s)
    return list(zip(p, s))


def results():
    return [s for _p, s in pairs()]


def archive_logs():
    live = sorted(glob.glob(r'C:\yyy\FC2PPV\_FFCC\记录-*.csv'))
    if live:
        return live
    stamps = sorted(glob.glob(r'C:\yyy\_restore_extras\*'))
    return sorted(glob.glob(os.path.join(stamps[-1], 'yyy', 'FC2PPV', '_FFCC', '记录-*.csv'))) if stamps else []
