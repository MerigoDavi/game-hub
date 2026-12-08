# System-wide install used by the distro packages:  make install DESTDIR=... PREFIX=/usr
PREFIX ?= /usr
DESTDIR ?=
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
SHARE := $(DESTDIR)$(PREFIX)/share

LANGS := $(basename $(notdir $(wildcard po/*.po)))
MOS := $(foreach l,$(LANGS),gamehub/locale/$(l)/LC_MESSAGES/game-hub.mo)

.PHONY: install dist test mo pot

# Compiled translations (needs gettext's msgfmt); gamehub/locale/ is not tracked.
mo: $(MOS)

gamehub/locale/%/LC_MESSAGES/game-hub.mo: po/%.po
	mkdir -p $(dir $@)
	msgfmt -o $@ $<

pot:
	python3 tools/check_i18n.py --update

install: mo
	install -d $(SHARE)/game-hub
	cp -r gamehub $(SHARE)/game-hub/
	find $(SHARE)/game-hub -name __pycache__ -prune -exec rm -rf {} +
	chmod 755 $(SHARE)/game-hub/gamehub/setup.sh
	install -Dm755 packaging/game-hub.sh $(DESTDIR)$(PREFIX)/bin/game-hub
	sed -i 's|@SHARE@|$(PREFIX)/share|' $(DESTDIR)$(PREFIX)/bin/game-hub
	install -d $(SHARE)/applications
	sed -e 's|^Exec=.*|Exec=game-hub|' -e '/^Path=/d' data/io.github.gamehub.desktop \
		> $(SHARE)/applications/io.github.gamehub.desktop
	install -Dm644 data/io.github.gamehub.svg $(SHARE)/icons/hicolor/scalable/apps/io.github.gamehub.svg
	install -Dm644 data/icons/hicolor/scalable/actions/gamehub-trophy-symbolic.svg $(SHARE)/icons/hicolor/scalable/actions/gamehub-trophy-symbolic.svg
	install -Dm644 LICENSE $(SHARE)/licenses/game-hub/LICENSE

dist:
	git archive --format=tar.gz --prefix=game-hub-$(VERSION)/ -o game-hub-$(VERSION).tar.gz HEAD

test:
	python3 -m pytest -q
