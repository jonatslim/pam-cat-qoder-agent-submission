# CAT forward evidence (2026-11-28 22:53)

| group | n closed | PF | avg R |
|---|---|---|---|
| approved | 6 | 0.09 | -0.59 |
| rejected (shadow) | 45 | 0.03 | -0.64 |

Retire rule: after 20 closed approved trades, approved PF < 1.0 or approved avg R <= shadow avg R. Closed approved so far: 6.

How to read this: every verdict (approve AND reject) is replayed on DAILY bars with the lane's own exit rule, so `n closed` counts verdicts, not live trades, and a name approved on several ticks counts once per tick. Here: 89 verdicts, 12 approved (6 distinct name-days), 3 live entries in the ledger (the rest were refused by PAM's event blackout or arrived after the 24 Nov 12:00 ET entry stop). Live fills and P&L: docs/TRADE_FILLS.csv. The sample is far below the 20 closed approved trades the retire rule needs, so no verdict on the thesis is claimed.
