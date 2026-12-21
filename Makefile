.PHONY: help build up down restart logs ps migrate shell data brief reports health deploy test secrets public public-push assets images

COMPOSE := docker compose
# Oeffentliches Repo (bereinigte Fassung) und wo sein Klon neben diesem Repo liegt
PUBLIC_REPO ?= git@gitlab.com:privacy-and-activism/crisis-in-data.git
PUBLIC ?= ../crisis-in-data

help:
	@echo "Lokal:"
	@echo "  make build      Image bauen"
	@echo "  make up         Datenbank und Website starten (http://localhost:3016)"
	@echo "  make down       Stoppen"
	@echo "  make logs       Logs der Website"
	@echo "  make migrate    Datenbank-Migrationen"
	@echo "  make shell      Shell im Container"
	@echo ""
	@echo "Daten:"
	@echo "  make data       Alle Quellen abrufen (HAPI, Opferzahlen, ReliefWeb, Bundestag)"
	@echo "  make brief      Woechentliche Einordnung schreiben (Claude)"
	@echo "  make reports    Berichte zu allen Orten mit geaenderten Zahlen schreiben (Claude, Batch)"
	@echo "  make health     Pruefen, ob alle Quellen liefern"
	@echo ""
	@echo "  make deploy [REF=branch-oder-tag]   auf den Server ausrollen"
	@echo "  make test       Tests (SQLite, ohne Docker)"
	@echo ""
	@echo "Oeffentliche Fassung ($(PUBLIC_REPO)):"
	@echo "  make public                 Vorschau: Export nach $(PUBLIC), ohne Commit"
	@echo "  make public MSG=\"...\"       Export und Commit im oeffentlichen Klon"
	@echo "  make public-push            Commit im oeffentlichen Klon pushen"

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

# Oeffentliche Fassung aktualisieren: make public [MSG="..."] [PUBLIC=../anderer-klon]
# Fehlt der Klon, wird er beim ersten Aufruf aus PUBLIC_REPO angelegt. Gepusht wird nur mit make public-push.
public:
	@[ -d "$(PUBLIC)/.git" ] || git clone "$(PUBLIC_REPO)" "$(PUBLIC)"
	bash scripts/export_public.sh "$(PUBLIC)" $(if $(MSG),--commit "$(MSG)")

public-push:
	@[ -d "$(PUBLIC)/.git" ] || { echo "Kein Klon unter $(PUBLIC): erst make public"; exit 2; }
	cd "$(PUBLIC)" && git --no-pager log --oneline -3 && git push -u origin HEAD:main

# Schriften, Leaflet und Laenderumrisse nach app/static/vendor bauen (braucht Node.js)
assets:
	cd assets && npm install --no-audit --no-fund && node build.mjs

# PNG-Bilder (Vorschau beim Teilen, iPhone-Symbol) aus den SVGs rendern; braucht Playwright und make assets
images:
	python scripts/render_images.py
