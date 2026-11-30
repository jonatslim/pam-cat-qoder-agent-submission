# Design tab notes

1. `design_cards.json` is the single mid-level source: 12 page entries (M0-M11) plus 60 component entries (A1-F10), each with page, id, title, body (<= 60 words), files, bucket, links.
2. Every ID in STORYBOARD_v5 section 1 appears exactly once; numbers in the bodies are copied from the storyboard, never retyped.
3. `server.py` serves the file at `/design_cards.json` from disk; `index.html` also carries an inline mirror so a server started before that route still renders.
4. After editing the JSON run `python3 -B dashboard_live/embed_design_cards.py`; `collect.py --check` fails if the mirror and the file differ.
5. The Design tab renders the S2 six-family map (every chip A1-F10) and then the M0-M11 sections in order, each card with its ID chip.
6. Chips and related-ID links are plain anchors; `/#B8` opens the Design tab at that card, and every card links back to the map.
7. The submission deck's mid-level pages are generated from the same file (Q6), so the tab and the M-pages cannot drift apart.
8. Wording rules apply to both consumers: "another AI agent", no non-Qoder AI vendor names, and never the paper account number.
9. The tab stays offline: stdlib server only, no external fonts or scripts; Operations and Readiness are untouched and keep their own data logic.
10. `collect.py --check` and `server.py --smoke` stay green; neither `expected.json` nor the canonical numbers changed.
