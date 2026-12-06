# Bantay Kontrata visual design

## Design intent

Bantay is a procurement records desk, not a chatbot or a product landing page. Reviewers should be able to identify the record, compare the original dates, open the notice, and decide what to verify next without having to understand a model score.

The [UI UX Pro Max skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/.claude/skills/ui-ux-pro-max/SKILL.md) was used as a read-only design reference. Its [product patterns](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/blob/main/src/ui-ux-pro-max/data/products.csv) for public service and data-heavy screens fit this project; a chat or AI-marketing visual treatment does not. No external scripts, icon packs, fonts, or UI library were installed.

## What stays prominent

- Direct record names, review state written in words, and one clearly labeled source action.
- A flat docket and record surface with visible dividers and stable numeric alignment.
- Search and rank selection before optional filters. Put model terms where they explain ordering, not in brand or generic action text.
- Phone-width reflow, keyboard focus that remains visible, and disclosure controls for excerpts, private notes, and additional filters.

The source date roles, evidence IDs, score semantics, keyboard navigation, and print edition must survive a visual change. A design pass is not a data refresh, scoring change, accessibility certification, or endorsement by Tagum City.

## Acceptance checks

Open the read-only dashboard at desktop and phone widths. See the primary tabs and selected state, select an evidence case with the keyboard, confirm the official source is separate from the fictional example, and expand source details and notes. Search for a tender, change filters and confirm the active count and unchanged frozen rank. Verify that any necessary table overflow stays inside the table. Print and data metadata are checked separately from visual quality.

## Reviewer journey

Prepared cases are examples; the tender and award shortcuts open their real queues and focus search. Flag-only or budget filters can hide a match. When that happens, Clear filters, keep search resets the filters without losing the query or the ranking method. An empty historical tender search without filters points to PhilGEPS rather than suggesting that no tender exists. Back to queue restores the selected row and, on touch-width layouts, the prior scroll position when it is still usable.
