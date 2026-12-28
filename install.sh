#!/bin/sh
# Install chassis (Linux, macOS): uv if it is missing, then chassis.
#
#   curl -LsSf https://raw.githubusercontent.com/emaprovenzano/chassis/main/install.sh | sh
#
# No sudo. Everything goes under your home folder (uv's own install folder and uv's tool folder).
# On Linux it asks: the chassis app, or chassis in your browser.
set -eu

# Everything is in main, called on the last line: a download that breaks off runs nothing.
main() {
    UV_INSTALLER_URL="https://astral.sh/uv/install.sh"
    # The app is chassis in its own window. On Linux it brings the Qt web engine (about 540 MB) and
    # needs system libraries; macOS uses the system web view, which is small, so it always gets the app.
    # Without a terminal to ask in (no tty), the answer is the app.
    case "$(uname -s)" in
        Darwin) ANSWER=a ;;
        *)
            ANSWER=""
            printf '%s' "install: Install the chassis app (about 540 MB, needs system libraries) or use chassis in your browser? [A/b] "
            if ( : </dev/tty ) 2>/dev/null; then
                read -r ANSWER </dev/tty || ANSWER=""
            else
                echo
            fi
            ;;
    esac
    case "$ANSWER" in
        [bB]*) PACKAGE="chassis-ai" ;;
        *) PACKAGE="chassis-ai[app]" ;;
    esac

    say() { printf '%s\n' "install: $*"; }
    fail() {
        printf '%s\n' "install: $*" >&2
        exit 1
    }

    say "this will:"
    if ! command -v uv >/dev/null 2>&1; then
        say "  1. install uv with its official installer ($UV_INSTALLER_URL)"
    else
        say "  1. use the uv you already have ($(command -v uv))"
    fi
    say "  2. run: uv tool install --upgrade '$PACKAGE'"

    if ! command -v uv >/dev/null 2>&1; then
        # To a file first: a download that breaks off must not run by half.
        INSTALLER="$(mktemp)"
        trap 'rm -f "$INSTALLER"' EXIT
        if command -v curl >/dev/null 2>&1; then
            curl -LsSf -o "$INSTALLER" "$UV_INSTALLER_URL" || fail "could not download the uv installer ($UV_INSTALLER_URL)"
        elif command -v wget >/dev/null 2>&1; then
            wget -qO "$INSTALLER" "$UV_INSTALLER_URL" || fail "could not download the uv installer ($UV_INSTALLER_URL)"
        else
            fail "neither curl nor wget is installed: install one of them, or install uv yourself (https://docs.astral.sh/uv/getting-started/installation/)"
        fi
        sh "$INSTALLER" || fail "the uv installer failed; see https://docs.astral.sh/uv/getting-started/installation/"
        # The uv installer puts uv in one of these; this shell does not have them on its PATH yet.
        PATH="${UV_INSTALL_DIR:-${XDG_BIN_HOME:-$HOME/.local/bin}}:$HOME/.cargo/bin:$PATH"
        export PATH
        command -v uv >/dev/null 2>&1 || fail "uv was installed but is not on the PATH: open a new terminal and run this again"
    fi

    uv tool install --upgrade "$PACKAGE" || fail "uv could not install $PACKAGE (is it published yet? see the README for installing from source)"

    if ! command -v chassis >/dev/null 2>&1; then
        say "chassis is installed, but its folder is not on your PATH yet."
        say "run: uv tool update-shell    then open a new terminal."
    fi

    say "done. Next: cd into a project folder and run: chassis"

    case "$PACKAGE" in
        *"[app]")
            # The libraries are not installed by this script (no sudo): say which ones are missing.
            CHASSIS="$(command -v chassis || printf '%s/chassis' "$(uv tool dir --bin)")"
            "$CHASSIS" doctor || true
            ;;
        *)
            say "to add the chassis app later (about 540 MB with the Qt web engine), run:"
            say "  uv tool install --upgrade 'chassis-ai[app]'"
            ;;
    esac
}

main
