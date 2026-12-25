.PHONY: preview render reproduce refresh-data demos

preview: reproduce
	quarto preview

render: reproduce
	quarto render

# Rebuild every investigation's derived data from its committed raw snapshot (no network).
reproduce:
	python3 investigations/oecd-rd-workforce/scripts/analyze.py
	python3 investigations/oecd-rd-workforce/scripts/make_thumbnail.py
	python3 investigations/pro-se-filings/scripts/analyze.py
	python3 investigations/pro-se-filings/scripts/make_thumbnail.py
	python3 investigations/trademark-self-filing/scripts/analyze.py
	python3 investigations/trademark-self-filing/scripts/make_thumbnail.py
	python3 investigations/sed-phd-industry/scripts/analyze.py
	python3 investigations/sed-phd-industry/scripts/make_thumbnail.py
	# The agents' decisions are committed; collecting them again costs money (see run_agents.py).
	python3 investigations/herding-llm-agents/scripts/analyze.py
	python3 investigations/herding-llm-agents/scripts/make_thumbnail.py
	# The appeals analysis reads the pro se filings tables, so it runs after it.
	python3 investigations/pro-se-appeals/scripts/analyze.py
	python3 investigations/cfpb-complaints/scripts/analyze.py
	# Reads the four analyses above, so it must run after them.
	python3 investigations/legal-work-without-lawyers/scripts/analyze.py
	python3 investigations/legal-work-without-lawyers/scripts/make_thumbnail.py

# Deliberately download new raw snapshots, then rebuild. Review and commit the changes.
refresh-data:
	python3 investigations/oecd-rd-workforce/scripts/fetch_data.py
	python3 investigations/pro-se-filings/scripts/fetch_data.py
	python3 investigations/trademark-self-filing/scripts/fetch_data.py
	python3 investigations/sed-phd-industry/scripts/fetch_data.py
	python3 investigations/pro-se-appeals/scripts/fetch_data.py
	python3 investigations/cfpb-complaints/scripts/fetch_data.py
	$(MAKE) reproduce

# Export the Shiny apps in demos/_source so they run in the browser (needs R and the shinylive package).
# Run once before a local preview or render; the output in demos/apps is not committed.
demos:
	Rscript scripts/export_demos.R
