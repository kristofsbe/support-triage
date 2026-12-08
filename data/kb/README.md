# Knowledge base

Thirty short support articles for **Calora Services**, the fictional Belgian heat-pump and boiler
service company used in this demo. The triage pipeline retrieves these articles to ground draft
replies. Everything here is invented: the company, the brands (Noordwind, Ardenne Thermique,
Polderlucht), models, error codes, phone numbers and e-mail addresses. Facts follow
[`../brands.json`](../brands.json).

## Format

One Markdown file per article in `articles/`, named `<id>.md`, with YAML frontmatter:

```markdown
---
id: KB-NL-003
lang: nl
title: Foutcode E47 op uw Noordwind-warmtepomp
tags: [noordwind, error-code, E47, breakdown]
updated: 2026-10-01
---
Markdown body, 150–450 words.
```

- `id`: `KB-<LANG>-<nnn>`, matches the file name
- `lang`: `nl`, `fr` or `en`
- `tags`: lower-case topic tags plus brand ids, error codes and model codes where relevant
- `updated`: ISO date of the last review

## Language mix

12 Dutch (Flemish), 10 French (Belgian), 8 English. Topics overlap across languages on purpose,
so retrieval has to work across languages. For example, the warranty policy exists in NL and FR
but not EN, E47 exists in NL and EN, and F28 only in FR. The safety instructions exist in all three.

## Writing rules

- No prices or amounts anywhere: replies must never quote prices.
- No concrete dates promised: visits are scheduled by planning and confirmed by SMS.
- Warranty decisions are made by the warranty desk after inspection, never in an e-mail reply.
- Error codes and model numbers appear literally in the text, so exact-match search works.
