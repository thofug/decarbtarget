# Evaluation of the agent against local gold annotations (eval/gold/*.yaml, git-ignored).
# Needs the report PDFs under data/reports/ and ANTHROPIC_API_KEY (or a filled .cache/).
.PHONY: test eval eval-offline

test:
	pytest -q

eval:
	decarbtarget eval --runs 3 --baseline --anonymise

eval-offline:
	decarbtarget eval --runs 3 --baseline --anonymise --offline
