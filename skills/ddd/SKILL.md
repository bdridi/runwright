---
name: ddd
description: Common DDD rule. Load it to design, name and structure a product after its business domain (ubiquitous language, bounded contexts, where a rule lives, invariants, aggregates, value objects).
---

# DDD

> **The domain is the lens of every design**: a journey, a feature, a plan, a solution. Start from what the user lives (their work, their money, their customers, their obligations), never from a screen, an endpoint or a storage shape. "Simple is complex enough": a pattern is used only when the domain asks for it.

## 1. One language

- The project glossary is the language of the product. Specs, mockups, the contract, the code and the tests speak with its words, and only them.
- A word missing from the glossary is a design question: name the concept and define it in the glossary **before** using it, in the feature or the plan that introduces it.
- One word, one meaning per context. Two words for one thing, or one word for two things, is fixed in the glossary first, then everywhere.
- The word on the screen and the name in the code may differ: the glossary gives the mapping, the contract keeps the code name.

## 2. Language of the specs, the code and the product

- **Code is in English.** Always.
- **Specs are in the specs language**: the specs language the project sets in `.runwright/config.toml`, English by default. In English, a domain term and its code name are the same word: nothing to translate.
- **Product copy stays in the product's language.** A criterion is checked by looking at the product, which displays its text in its own language: Gherkin quotes that text verbatim (`Then she sees « Voir ma trajectoire »`). The link between a criterion and its test is the tag (`@FEAT-NNN-Cn`), never the text of the scenario.
- **The glossary is the only mapping.** A term enters it with its definition, its code name and its UI wording at the same time. The code uses no domain name that is not in it. A renaming happens in the glossary first, then in the code.
- A notion with no equivalent in English (a local legal status, a national savings product) keeps its original name, as a loanword, in the glossary and in the code.

## 3. Bounded contexts

- Every behaviour belongs to one context, named after the part of the domain whose vocabulary it uses.
- A rule lives in the context that owns its vocabulary. A context knows of another only what that one exposes, and translates at the boundary: no model leaks into another.
- A new context is born only when a vocabulary truly diverges, never for a technical reason.

## 4. Where a rule lives

- Every business rule lives in the domain, in the model that holds the data. The UI collects and displays: it reads what the domain computes, it recomputes nothing, it refuses nothing on its own.
- A value the screen must show and the domain does not give becomes a field of the contract, not a computation in the front.
- The contract speaks the domain's language: no technical field added for the convenience of a screen.

## 5. Inside a context

**Where a behaviour goes**: pick the first place that fits.
1. The value object or entity that owns the data (a name refuses to be blank, a result adds up its own lines, a loan amortises itself).
2. A domain service, when the rule is stateless and spans several models.
3. The use case, for the *sequence* only: never a result, never an invariant.

Never in a controller, a handler or a view.

**Aggregates and invariants**
- An invariant lives inside one aggregate and is checked there, on every path that changes it.
- A rule that spans two aggregates is orchestrated by a use case, or by a stateless domain service.
- One aggregate references another by its id, never by holding it.
- A use case that writes several aggregates checks everything first, then writes.

**Value objects**
- A concept with a rule (non-blank, amount + currency, a period) is a value object: validated at construction, immutable, compared by value.
- Prefer an enum or a value object to a boolean or a nullable flag when the concept may grow (`Source.USER | DEFAULT` rather than `isDefault`).

## 6. Before saying a design is ready

- [ ] Every new word is defined in the glossary
- [ ] The context of every behaviour is named
- [ ] Rules and refusals are on the domain's side, never on the screen's
- [ ] The contract speaks the domain's language: no technical field added for a screen's convenience

In a plan, in addition:
- [ ] The aggregate and the model that carry each behaviour are named (model, method, effect)
- [ ] The protected invariant is stated, with where it is checked
- [ ] A derived value is computed by the model that holds the data, neither by the use case nor by the front
