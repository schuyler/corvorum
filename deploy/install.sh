#!/usr/bin/env bash
set -euo pipefail

# The body is a function so a truncated download runs nothing and no child
# process can read the rest of the script from stdin.
main() {
    local code=/opt/corvorum
    local pip=$code/.venv/bin/pip
    local config=/etc/corvorum/env

    apt-get update
    apt-get install -y git python3-venv

    id corvorum >/dev/null 2>&1 || useradd --system --home-dir /var/lib/corvorum \
        --create-home --shell /usr/sbin/nologin corvorum
    # Debian 13 may create the home as 0700; the archive must be readable by
    # everyone. The unit's UMask=0002 gives new files 664 and directories 775.
    chmod 755 /var/lib/corvorum
    install -d -o corvorum -g corvorum -m 775 /var/lib/corvorum/archive
    chmod -R u=rwX,g=rwX,o=rX /var/lib/corvorum/archive

    if [ -d "$code" ]; then
        git -C "$code" fetch origin
        git -C "$code" reset --hard origin/main
    else
        git clone --branch main https://github.com/schuyler/corvorum.git "$code"
    fi

    [ -x "$pip" ] || python3 -m venv "$code/.venv"
    # pip keeps the old commit when a git pin moves but the version string is
    # unchanged, even with --upgrade. The forced pass must come first so the
    # plain pass then resolves the new commit's dependencies.
    "$pip" install --no-deps --force-reinstall -r "$code/requirements.txt"
    "$pip" install -r "$code/requirements.txt"

    if [ ! -e "$config" ]; then
        install -d -m 755 /etc/corvorum
        (umask 077
        cat > "$config" <<'CONF'
NTFY_URL=
NTFY_TOKEN=
# Extra server.py options, e.g. --batch-seconds 30
SERVER_OPTS=
CONF
        )
    fi

    install -m 644 "$code/deploy/corvorum.service" /etc/systemd/system/corvorum.service
    systemctl daemon-reload

    # Never sourced: an unquoted SERVER_OPTS=--batch-seconds 30 is valid
    # systemd syntax but would run 30 as a command in bash.
    if grep -q '^NTFY_URL=.' "$config"; then
        systemctl enable corvorum
        systemctl restart corvorum
    else
        echo "Set NTFY_URL and NTFY_TOKEN in $config, then run: systemctl enable --now corvorum"
    fi
}

main "$@"
