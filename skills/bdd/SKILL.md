---
name: bdd
description: Common BDD rule. Load it to describe an expected behaviour as concrete examples (Given / When / Then) before coding it.
---

# bdd

- Describe each behaviour with concrete examples: Given (context), When (action), Then (observable result).
- Examples speak the language of the business, not of the code.
- One example is one testable scenario; the scenarios of an issue are its acceptance criteria, numbered `C1`, `C2`... and tagged with their feature (`@FEAT-NNN-Cn`) so a test finds its criterion.
- A criterion is checkable by looking at the product.
