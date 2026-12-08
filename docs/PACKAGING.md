# Packaging: one-time owner setup

Everything below is prepared in the repo but nothing is published yet.

## AUR
1. Create an account at https://aur.archlinux.org and add an SSH public key to your profile.
2. Add the matching private key as the GitHub secret `AUR_SSH_KEY` (repo Settings > Secrets > Actions).
3. First upload by hand: `git clone ssh://aur@aur.archlinux.org/game-hub.git`, then after tagging
   run `packaging/aur/update-aur.sh 0.3.0`, copy `PKGBUILD` and `.SRCINFO` into the clone, commit, push.
4. After that the `aur` CI job pushes on every `v*` tag (skipped when the secret is missing).

## Copr
1. Create a project at https://copr.fedorainfracloud.org (chroots: fedora-40+, opensuse-tumbleweed).
2. Add a package, source type "SCM": clone URL of this repo, spec `packaging/rpm/game-hub.spec`,
   build srpm with "make srpm" using `.copr/Makefile`.
3. Enable the webhook (Project > Integrations) and add it in GitHub (Settings > Webhooks) to build on push/tag.

## PPA (Launchpad)
1. Create a Launchpad account, import your GPG key (`gpg --send-keys`, then add the fingerprint on Launchpad).
2. Create a PPA (e.g. `ppa:<user>/game-hub`).
3. Set the series in `debian/changelog` (`noble`, ...) and build the source package from a clean checkout:
   `debuild -S -sa` (needs the `.orig.tar.gz`: `make dist` then rename to `game-hub_<ver>.orig.tar.gz`).
4. Upload: `dput ppa:<user>/game-hub ../game-hub_<ver>-1_source.changes`.
   Bump the `-N` revision for re-uploads of the same version.
