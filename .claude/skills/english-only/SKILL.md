---
name: english-only
description: "Repo rule: everything written into this repo is in US English (en-us) — code, identifiers, comments, docstrings, log and error messages, docs, specs, notebooks, commit messages, issues and change requests. Use whenever you add or change any file here, especially when the surrounding file is in Portuguese, so the repo does not drift further into a language mix."
---

# Write everything in US English

This repo grew as a mix of Portuguese and English. New writing must not add to the mix: **every
line you add or change is in US English (en-us)**, whatever language the user spoke to you in and
whatever language the surrounding file uses.

## What it covers

- **Code**: identifiers (variables, functions, classes, columns you create), comments, docstrings,
  log lines, exception and error messages, CLI help text.
- **Docs and specs**: READMEs, `spec/`, `data/*.md`, notebook markdown cells, the skills in
  `.claude/skills/`.
- **Process text**: commit messages, issues, change requests, review comments.
- **New file and folder names**: `metrics_batch_8.md`, not `metricas_lote_8.md`.

## US spelling, not British

`behavior`, `color`, `center`, `analyze`, `normalize`, `harmonize`, `prioritize`, `modeled`,
`labeled`, `catalog`, `license` (noun and verb), `artifact`.

## Editing a file that is already in Portuguese

- Write **your** additions and changes in English, even mid-file.
- When you rewrite a comment, docstring or paragraph anyway, translate the whole of it — never
  leave half a sentence in each language.
- **Don't translate untouched parts as a side effect.** A wholesale translation is its own change
  (its own issue and branch, per `/delivery-loop`): mixing it into an unrelated fix makes the
  diff unreviewable.
- **Don't rename existing Portuguese identifiers, files or folders** (`lote_1.md`, `lote1`
  functions, column names) as part of other work. Other code, notebooks, the database and the
  frontend reference them; a rename is a separate, deliberate change that updates every caller.

## Exceptions — leave these in Portuguese

- **UI translations**: the `pt` strings in `frontend/src/i18n.ts` are a product feature, not a
  language slip. Add every new UI key to both `en` and `pt` there, as that file says.
- **Data values and proper nouns**: place names, values that come from a source dataset or the
  database, quoted titles of Portuguese sources.
- **Quoting the user**: when a commit or issue quotes something the user wrote, quote it as written.

## Before you finish

Re-read your diff for Portuguese words and British spellings (`-ise`, `-our`, `-tre`) in the lines
you added. `/review-gate` treats a slip as a doc-accuracy finding, not a nit.

## Related

- `/delivery-loop` — applies to every step that writes something
- `/commit-message`, `/good-mr`, `/scoping` — commits, change requests and issues are in English too
- `/review-gate` — where a slip gets caught
