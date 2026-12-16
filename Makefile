PYTHON ?= backend/.venv/Scripts/python
PROFILE ?= groq
API_URL ?= https://rohanjain1648-verbatim.hf.space

.PHONY: eval frugality-table demo-seed local e2e-backend airplane-check deploy-space deploy-web

eval:
	$(PYTHON) evals/run_eval.py --profile $(PROFILE)

frugality-table:
	$(PYTHON) evals/run_eval.py --frugality-table

demo-seed:
	$(PYTHON) scripts/build_demo_seed.py

local:
	docker compose up --build

e2e-backend:
	VERBATIM_MODE=hosted $(PYTHON) -m uvicorn verbatim.api.main:app --app-dir backend --port 8000

airplane-check:
	$(PYTHON) scripts/airplane_check.py

deploy-space:
	$(PYTHON) scripts/deploy_space.py

deploy-web:
	cd frontend && vercel deploy --prod --yes --build-env NEXT_PUBLIC_API_URL=$(API_URL) --env NEXT_PUBLIC_API_URL=$(API_URL)
