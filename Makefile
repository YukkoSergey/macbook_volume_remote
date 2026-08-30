SHELL := /bin/bash
DIR   := $(shell pwd)
UID   := $(shell id -u)
LABEL := com.u-ai.volume-agent
PLIST := $(HOME)/Library/LaunchAgents/$(LABEL).plist
PY    ?= python3

.PHONY: help venv config plist reload install update restart start stop logs status uninstall

help:
	@echo "targets:"
	@echo "  install    - venv + config.json + load LaunchAgent"
	@echo "  update     - git pull + deps + restart service"
	@echo "  restart    - kickstart the running service"
	@echo "  start/stop - load / unload the LaunchAgent"
	@echo "  logs       - tail logs/agent.log"
	@echo "  status     - show launchd state"
	@echo "  uninstall  - unload and remove the LaunchAgent"
	@echo
	@echo "override interpreter:  make install PY=/usr/local/bin/python3"

venv:
	$(PY) -m venv .venv
	./.venv/bin/pip install -q --upgrade pip
	./.venv/bin/pip install -q -r requirements.txt

config:
	@test -f config.json || { cp config.example.json config.json; \
		echo ">> created config.json - edit the password before starting"; }

plist:
	@mkdir -p "$(HOME)/Library/LaunchAgents" logs
	sed 's|__DIR__|$(DIR)|g' $(LABEL).plist > "$(PLIST)"
	@plutil -lint "$(PLIST)"

# Load (or reload) the LaunchAgent, working around launchd quirks:
# stale registration -> bootout + wait; disabled override -> enable;
# bootstrap EIO on some macOS versions -> fall back to legacy load.
reload: plist
	-launchctl bootout gui/$(UID)/$(LABEL) 2>/dev/null
	@sleep 1
	-launchctl enable gui/$(UID)/$(LABEL) 2>/dev/null
	launchctl bootstrap gui/$(UID) "$(PLIST)" \
		|| { echo ">> bootstrap failed, trying legacy load"; \
		     launchctl load -w "$(PLIST)"; }
	launchctl kickstart -k gui/$(UID)/$(LABEL)

install: venv config reload
	@echo ">> installed. edit config.json (password) if not done, then: make restart && make logs"

update:
	git pull --ff-only
	./.venv/bin/pip install -q -r requirements.txt
	$(MAKE) reload
	@echo ">> updated and restarted"

restart:
	launchctl kickstart -k gui/$(UID)/$(LABEL)

start: reload

stop:
	launchctl bootout gui/$(UID)/$(LABEL)

logs:
	@mkdir -p logs && touch logs/agent.log && tail -n 50 -f logs/agent.log

status:
	@launchctl print gui/$(UID)/$(LABEL) 2>/dev/null \
		| grep -E 'state = |pid = |last exit code = ' || echo "not loaded"

uninstall:
	-launchctl bootout gui/$(UID)/$(LABEL) 2>/dev/null
	rm -f "$(PLIST)"
	@echo ">> service removed (project directory kept)"
