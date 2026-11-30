#!/usr/bin/env python3
"""Refresh the inline mirror of design_cards.json inside index.html.

design_cards.json stays the source of truth. The inline copy exists only so a
dashboard server started before the /design_cards.json route existed still
renders the Design tab; collect.py --check fails if the two ever differ.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
cards = json.load(open(os.path.join(HERE, "design_cards.json")))
blob = json.dumps(cards, ensure_ascii=False, indent=1).replace("<", "\\u003c")
p = os.path.join(HERE, "index.html")
s = open(p).read()
new, n = re.subn(r'(<script type="application/json" id="design-cards-data">).*?(</script>)',
                 lambda m: m.group(1) + "\n" + blob + "\n" + m.group(2), s, flags=re.S)
if n != 1:
    raise SystemExit("design-cards-data block not found exactly once in index.html")
open(p, "w").write(new)
print("embedded %d cards; index.html %d bytes" % (len(cards), len(new)))
