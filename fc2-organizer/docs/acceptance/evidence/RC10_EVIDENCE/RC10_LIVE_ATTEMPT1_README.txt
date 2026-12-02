First live run of the installed rc10 build (commit 4ac8f3f). Groups 1, 2, 4 passed. Group 3 (two parts, long real title) was PARTIAL:
the target folders <name>-cd1.trickplay / -cd2.trickplay were created but "320 - 10x10" was not (Windows: a directory path may be at most 247 characters
without long-path support; here 250). Source files stayed (nothing lost). Fixed afterwards in the app (refuse up front + report), see the next run.
