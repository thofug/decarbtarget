"""Agent layer: from published sustainability reports to a target recommendation.

The optimiser (the rest of ``decarbtarget``) runs without this package. The agent reads reports
with the Claude API, but every number that reaches an output is computed in Python: the model
reads, extracts, labels and explains; it never does the arithmetic.

Install with ``pip install -e ".[agent]"``.
"""
