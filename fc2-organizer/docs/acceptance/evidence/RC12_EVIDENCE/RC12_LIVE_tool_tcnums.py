import rc12paths
import csv, collections
rows = []
for p in rc12paths.results():
    rows += list(csv.DictReader(open(p, encoding='utf-8-sig')))
TC = {
    'TC-01 true versions -> one kept, one 重复': '4569231',
    'TC-02 full + parts, not blocked, nothing archived': '4588403',
    'TC-03 complete film + second half kept': '4592316',
    'TC-04 full film with five parts, nothing archived': '4591062',
    'TC-05 complete single file never in 重复': '4586357 4586837 4588324 4590692 4590972 4591021 4592312 4593313 4593518 4594742 4595444 4595480 4597160 4597479 4598677',
    'TC-06 real parts organised as -cdN, nothing archived': '4570572 4569407 4535193 4568698 4569422',
    'TC-13 old fake parts flagged, left alone': '4534438',
    'weak match: warning only (calibration deviations)': '4588428 4601993 4595758',
}
for tc, nums in TC.items():
    print('==', tc)
    for n in nums.split():
        mine = [r for r in rows if r['番号'] == 'FC2-' + n]
        c = collections.Counter(r['状态码'] for r in mine)
        main = [r for r in mine if r['状态码'] not in ('DUPLICATE', 'HOLD')]
        gap = main[0]['资料缺口'] if main else ''
        flag = '提醒✓' if ('疑似' in gap or '包含在' in gap) else ''
        print('  ', n, dict(c), flag, '|', (main[0]['资料缺口'][:60] if main else ''))
