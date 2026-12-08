# Copr "SCM / make srpm" entry point. Copr runs from the repo root:
#   make -f .copr/Makefile srpm outdir=<dir> spec=<spec>
spec ?= packaging/rpm/game-hub.spec
outdir ?= .

.PHONY: srpm
srpm:
	$(MAKE) dist
	mkdir -p $(outdir)
	rpmbuild -bs $(spec) \
		--define "_sourcedir $(CURDIR)" \
		--define "_srcrpmdir $(abspath $(outdir))" \
		--define "_builddir $(CURDIR)/.rpmbuild" \
		--define "_topdir $(CURDIR)/.rpmbuild"
