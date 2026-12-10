.PHONY: install dev test eval

install:
	cd task1-knowledge-brain && pip install -e .
	cd task3-scope-agent && pip install -e .
	cd task2-inbox-agent && npm install

dev:
	@echo "Starting Task 1 (:8001), Task 3 (:8003), Task 2 (:3002)..."
	(cd task1-knowledge-brain && uvicorn app.main:app --reload --port 8001) &
	(cd task3-scope-agent && uvicorn app.main:app --reload --port 8003) &
	(cd task2-inbox-agent && npm run dev) &
	wait

test:
	cd task1-knowledge-brain && python -m pytest -q
	cd task3-scope-agent && python -m pytest -q
	cd task2-inbox-agent && npm run build