"""Written notes about a bout: prose around numbers we already hold.

The old site explained odds moves with a hosted language model, and went dark
when that account ran out of credit. This package does the same job at no
cost: a model on this server writes the note in the hourly refresh pass, never
while a visitor waits.

The win probability still comes only from the statistical model (D-004). The
language model is handed a sheet of facts that code assembled from the
database (:mod:`.basis`, :mod:`.facts`), with every difference and count
already worked out, and is asked for a paragraph. What comes back is checked
(:mod:`.check`); a note that fails is retried with a new seed and then
replaced by a fixed template, so nothing unchecked is stored and a pass never
fails because of the language model (:mod:`.job`). Notes are kept append-only
with their facts, model, prompt version, seed and check results
(:mod:`.notes`).
"""
