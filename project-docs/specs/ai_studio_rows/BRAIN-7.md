# BRAIN-7

Tier: HIGH

Gate: AGENT-SAFE. Part 2 after ONT-3e

Task: 6540

## What

**The graph.** Part 1: a relation field that points to a core record gives one `studio_record_of` edge, through the D128 graph writer. The edge is declared in `acb_common/edge_vocabulary.py`, and nothing writes it. Part 2: ONT-3e binds `objects[].company_type`, in the order of D257 point 7. No second writer

## Done when

A record that points to a CRM record gives one edge. A change moves it, and a delete removes it. A member who may not read the record sees no edge
