"""Intelligence roles.

Each role is an independent, evidence-producing analyser. A role never
decides anything on its own: it emits a score, a confidence and the
evidence that supports them, and the fusion layer decides what to do.

The four roles:
    temporal_nrw     -- trend / onset detection in the metric series
    hydraulic_stress -- pressure and hydraulic signals
    citizen_nlp      -- citizen report clustering and DMA resolution
    impact_ranker    -- consequence weighting for the operator
"""
