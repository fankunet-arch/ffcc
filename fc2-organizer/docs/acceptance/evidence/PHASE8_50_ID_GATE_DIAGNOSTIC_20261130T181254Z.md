# Phase 3 C3 - 50-ID coverage gate (DIAGNOSTIC run)

- Run kind: **diagnostic** (diagnostic only - does NOT replace the primary result)
- Started / finished (UTC): 2026-11-30T18:12:54+00:00 / 2026-11-30T18:16:59+00:00
- Code head: `21a088a2ac5032ba49c765dc1fcefe174dc2a79a` (working tree clean: False)
- Set file: `docs/acceptance/PHASE3_50_ID_SET.json` sha256 `dc6f4af58b3af3df0fe84c6e704be38ae048ecb286333df929fbcd484a78c9a8`; last commit touching it `bb05b46e8ed896843d6f501bac09e892c676d031`
- Config: order ['fc2db_net', 'javdb', 'av123'], max_concurrency 3, deadline 20.0s/source, RetryPolicy {'max_attempts': 2, 'initial_backoff_seconds': 1.0, 'backoff_multiplier': 2.0, 'max_backoff_seconds': 5.0, 'retryable_error_kinds': ['connection_error', 'decode_error', 'http_server_error', 'network_error', 'timeout']}, 4.0s between IDs (sequential)

## Result

**covered 49 / 50 = 98.0%** (threshold >= 45/50 = 90.0%) -> **NUMERIC THRESHOLD MET**

Aggregate statuses: {'failed': 1, 'partial': 44, 'success': 5}
Covered but only PARTIAL (a source failed operationally): ['FC2-1692217', 'FC2-1713543', 'FC2-1737461', 'FC2-1782986', 'FC2-1817510', 'FC2-1841311', 'FC2-1858921', 'FC2-1879883', 'FC2-1940353', 'FC2-1977836', 'FC2-2050468', 'FC2-2086710', 'FC2-2172250', 'FC2-2278260', 'FC2-2570996', 'FC2-2629560', 'FC2-2733270', 'FC2-2807093', 'FC2-2865991', 'FC2-2909140', 'FC2-2954603', 'FC2-3078940', 'FC2-3084171', 'FC2-3119265', 'FC2-3178581', 'FC2-4070093', 'FC2-4134556', 'FC2-4174411', 'FC2-4266906', 'FC2-4336025', 'FC2-4385140', 'FC2-4499275', 'FC2-4547366', 'FC2-4548410', 'FC2-4655045', 'FC2-4699133', 'FC2-4791899', 'FC2-4824605', 'FC2-4825061', 'FC2-4835063', 'FC2-4972767', 'FC2-4976588', 'FC2-4978035', 'FC2-4979299']
Live retries observed: **0**; M1 violations (BLOCKED after >1 attempt): **0**

## Source-level statistics (final results)

| source | ids | success | not_found | blocked | rate_limited | network_error | parse_error | invalid_response | attempts | ids retried | mean engine ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| av123 | 50 | 44 | 6 | 0 | 0 | 0 | 0 | 0 | 50 | 0 | 141 |
| fc2db_net | 50 | 28 | 22 | 0 | 0 | 0 | 0 | 0 | 50 | 0 | 969 |
| javdb | 50 | 5 | 0 | 45 | 0 | 0 | 0 | 0 | 50 | 0 | 267 |

## Uncovered IDs

| number | aggregate | per-source [status, error_kind, attempts] |
|---|---|---|
| FC2-4493606 | failed | {'fc2db_net': ['not_found', 'not_found', 1], 'javdb': ['blocked', 'blocked', 1], 'av123': ['not_found', 'not_found', 1]} |

## Retry events

0 live retries observed.

## Per-ID results

| number | aggregate | covered | title | fc2db_net | javdb | av123 | ms |
|---|---|---|---|---|---|---|---|
| FC2-1042815 | success | yes | yes | successx1 | successx1 | not_foundx1 | 2064 |
| FC2-1097500 | success | yes | yes | not_foundx1 | successx1 | successx1 | 905 |
| FC2-1261799 | success | yes | yes | successx1 | successx1 | successx1 | 688 |
| FC2-1395953 | success | yes | yes | not_foundx1 | successx1 | successx1 | 993 |
| FC2-1528279 | success | yes | yes | successx1 | successx1 | successx1 | 1404 |
| FC2-1692217 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 881 |
| FC2-1713543 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1191 |
| FC2-1737461 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 960 |
| FC2-1782986 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1251 |
| FC2-1817510 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 893 |
| FC2-1841311 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 989 |
| FC2-1858921 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1263 |
| FC2-1879883 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 901 |
| FC2-1940353 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1286 |
| FC2-1977836 | partial | yes | yes | successx1 | blockedx1 | successx1 | 669 |
| FC2-2050468 | partial | yes | yes | successx1 | blockedx1 | successx1 | 681 |
| FC2-2086710 | partial | yes | yes | successx1 | blockedx1 | successx1 | 679 |
| FC2-2172250 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 790 |
| FC2-2278260 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 968 |
| FC2-2570996 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 750 |
| FC2-2629560 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 782 |
| FC2-2733270 | partial | yes | yes | successx1 | blockedx1 | successx1 | 678 |
| FC2-2807093 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 780 |
| FC2-2865991 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 989 |
| FC2-2909140 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 764 |
| FC2-2954603 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 816 |
| FC2-3078940 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 984 |
| FC2-3084171 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 789 |
| FC2-3119265 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 827 |
| FC2-3178581 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1220 |
| FC2-4070093 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 827 |
| FC2-4134556 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1382 |
| FC2-4174411 | partial | yes | yes | successx1 | blockedx1 | successx1 | 656 |
| FC2-4266906 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1163 |
| FC2-4336025 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 786 |
| FC2-4385140 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1195 |
| FC2-4493606 | failed | **NO** | no | not_foundx1 | blockedx1 | not_foundx1 | 847 |
| FC2-4499275 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1225 |
| FC2-4547366 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1200 |
| FC2-4548410 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1231 |
| FC2-4655045 | partial | yes | yes | successx1 | blockedx1 | not_foundx1 | 1196 |
| FC2-4699133 | partial | yes | yes | successx1 | blockedx1 | successx1 | 738 |
| FC2-4791899 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1224 |
| FC2-4824605 | partial | yes | yes | successx1 | blockedx1 | not_foundx1 | 648 |
| FC2-4825061 | partial | yes | yes | not_foundx1 | blockedx1 | successx1 | 911 |
| FC2-4835063 | partial | yes | yes | successx1 | blockedx1 | successx1 | 653 |
| FC2-4972767 | partial | yes | yes | successx1 | blockedx1 | not_foundx1 | 658 |
| FC2-4976588 | partial | yes | yes | successx1 | blockedx1 | not_foundx1 | 1233 |
| FC2-4978035 | partial | yes | yes | successx1 | blockedx1 | successx1 | 686 |
| FC2-4979299 | partial | yes | yes | successx1 | blockedx1 | successx1 | 1191 |
