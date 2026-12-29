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
    say() { printf '%s\n' "install: $*"; }
    fail() {
        printf '%s\n' "install: $*" >&2
        exit 1
    }

    # The app is chassis in its own window. On Linux it brings the Qt web engine (about 540 MB) and
    # needs system libraries; macOS uses the system web view, which is small, so it always gets the app.
    # Without a terminal to ask in (no tty), the answer is the app.
    OS="$(uname -s)"
    case "$OS" in
        Darwin) ANSWER=a ;;
        *)
            ANSWER=""
            if ( : </dev/tty ) 2>/dev/null; then
                printf '%s' "install: Install the chassis app (about 540 MB, needs system libraries) or use chassis in your browser? [A/b] "
                read -r ANSWER </dev/tty || ANSWER=""
            else
                say "no terminal to ask in: installing the chassis app"
            fi
            ;;
    esac
    case "$ANSWER" in
        [bB]*) PACKAGE="chassis-ai" ;;
        *) PACKAGE="chassis-ai[app]" ;;
    esac
    case "$PACKAGE" in
        *"[app]") APP=1 ;;
        *) APP=0 ;;
    esac

    say "this will:"
    if ! command -v uv >/dev/null 2>&1; then
        say "  1. install uv with its official installer ($UV_INSTALLER_URL)"
    else
        say "  1. use the uv you already have ($(command -v uv))"
    fi
    say "  2. run: uv tool install --upgrade '$PACKAGE'"
    if [ "$APP" = 1 ]; then
        if [ "$OS" = "Darwin" ]; then
            say "  3. add chassis to your Applications folder"
        else
            say "  3. add chassis to your applications menu"
        fi
    fi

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

    if [ "$APP" = 1 ] && [ "$OS" != "Darwin" ]; then
        say "downloading chassis: about 540 MB the first time, it can take a few minutes"
    fi

    uv tool install --upgrade "$PACKAGE" || fail "uv could not install $PACKAGE (is it published yet? see the README for installing from source)"

    CHASSIS="$(command -v chassis || printf '%s/chassis' "$(uv tool dir --bin)")"
    CHASSIS_ON_PATH=1
    if ! command -v chassis >/dev/null 2>&1; then
        CHASSIS_ON_PATH=0
    fi

    if [ "$APP" = 1 ]; then
        if "$CHASSIS" desktop install >/dev/null; then
            if [ "$OS" = "Darwin" ]; then
                say "added chassis to your Applications folder"
            else
                say "added chassis to your applications menu"
            fi
        else
            if [ "$OS" = "Darwin" ]; then
                say "could not add chassis to your Applications folder; try later: chassis desktop install"
            else
                say "could not add chassis to your applications menu; try later: chassis desktop install"
            fi
        fi
    fi

    say "checking this computer:"
    DOCTOR_STATUS=0
    if "$CHASSIS" doctor; then
        DOCTOR_STATUS=0
    else
        DOCTOR_STATUS=$?
    fi

    echo
    if [ "$DOCTOR_STATUS" -eq 0 ]; then
        say "chassis is installed."
    else
        say "chassis is installed, but something is missing: see the \"error\" lines above."
    fi
    if [ "$CHASSIS_ON_PATH" = 0 ]; then
        say "first run: uv tool update-shell    then open a new terminal"
    fi
    if [ "$APP" = 1 ]; then
        if [ "$OS" = "Darwin" ]; then
            say "to start: open chassis from your Applications folder, or run: chassis"
        else
            say "to start: open chassis from your applications menu, or run: chassis"
        fi
    else
        say "to start, run: chassis"
        say "to add the app later (about 540 MB): uv tool install --upgrade 'chassis-ai[app]' && chassis desktop install"
    fi
}

main
