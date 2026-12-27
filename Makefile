.PHONY: help build up down restart logs ps migrate shell data brief reports health deploy test secrets public public-push assets images

COMPOSE := docker compose
# Public repo (cleaned version) and where its clone is, next to this repo
PUBLIC_REPO ?= git@gitlab.com:privacy-and-activism/crisis-in-data.git
PUBLIC ?= ../crisis-in-data

help:
	@echo "Local:"
	@echo "  make build      build the image"
	@echo "  make up         start database and website (http://localhost:3016)"
	@echo "  make down       stop"
	@echo "  make logs       logs of the website"
	@echo "  make migrate    database migrations"
	@echo "  make shell      Shell im Container"
	@echo ""
	@echo "Data:"
	@echo "  make data       fetch all sources (HAPI, casualty figures, ReliefWeb, Bundestag)"
	@echo "  make brief      write the weekly analysis (Claude)"
	@echo "  make reports    write reports on all places with changed figures (Claude, batch)"
	@echo "  make health     check that all sources deliver"
	@echo ""
	@echo "  make deploy [REF=branch-or-tag]   deploy to the server"
	@echo "  make test       tests (SQLite, without Docker)"
	@echo ""
	@echo "Public version ($(PUBLIC_REPO)):"
	@echo "  make public                 preview: export to $(PUBLIC), without a commit"
	@echo "  make public MSG=\"...\"       export and commit in the public clone"
	@echo "  make public-push            push the commit in the public clone"

build:
	$(COMPOSE) build app

up:
	$(COMPOSE) up -d db app

down:
	$(COMPOSE) down

restart: down up

logs:
	$(COMPOSE) logs -f app

ps:
	$(COMPOSE) ps

migrate:
	$(COMPOSE) run --rm app alembic upgrade head

shell:
	$(COMPOSE) exec app bash

data:
	$(COMPOSE) run --rm app python scripts/run_data.py

brief:
	$(COMPOSE) run --rm app python -m app.pipeline.brief $(if $(FORCE),--force)

reports:
	$(COMPOSE) run --rm app python -m app.pipeline.place_reports $(if $(LIMIT),--limit $(LIMIT))

health:
	$(COMPOSE) run --rm app python -m app.health --no-notify

deploy:
	./deploy.sh $(REF)

# ── Qualitaet & Veroeffentlichung ──────────────────────────────────────────
test:
	ADMIN_ALLOW_OPEN=1 python -m pytest -q tests

secrets:
	gitleaks git --redact --no-banner .

# Update the public version: make public [MSG="..."] [PUBLIC=../other-clone]
# If the clone is missing, the first call creates it from PUBLIC_REPO. Only make public-push pushes.
public:
	@[ -d "$(PUBLIC)/.git" ] || git clone "$(PUBLIC_REPO)" "$(PUBLIC)"
	bash scripts/export_public.sh "$(PUBLIC)" $(if $(MSG),--commit "$(MSG)")

public-push:
	@[ -d "$(PUBLIC)/.git" ] || { echo "No clone at $(PUBLIC): run make public first"; exit 2; }
	cd "$(PUBLIC)" && git --no-pager log --oneline -3 && git push -u origin HEAD:main

# Build fonts, Leaflet and country outlines into app/static/vendor (needs Node.js)
assets:
	cd assets && npm install --no-audit --no-fund && node build.mjs

# Render PNG images (link preview, iPhone icon) from the SVGs; needs Playwright and make assets
images:
	python scripts/render_images.py
