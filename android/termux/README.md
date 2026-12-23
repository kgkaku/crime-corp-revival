# Android local runtime (Termux)

This is the first phone-side runtime path for the repository's **independent local backend**. It does not connect the original Crime Corp APK to this API and does not make the original APK playable by itself.

## Requirements

- Android device running Termux.
- Python 3 available inside Termux.
- A working copy of this repository on the phone.
- No root access and no third-party Python packages are required.

Python's Android documentation explains that Android uses app-contained Python environments and lists Termux as one supported route: https://docs.python.org/3/using/android.html

## Prepare once

In Termux, install the two required command-line packages if they are not already present:

```sh
pkg update
pkg install python git
```

Make the repository available in Termux's private home directory. For a private GitHub repository, use the authenticated Git setup already configured for your account. Do not put access tokens directly in shell commands, scripts, or this repository.

From the repository root, run:

```sh
bash android/termux/crime-corp-server.sh start
```

The launcher binds only to `127.0.0.1`, uses port `8000` by default, and stores the SQLite database and logs under Termux's private home directory:

- Database: `~/.local/share/crime-corp-revival/crime_corp_local.db`
- PID and log: `~/.local/state/crime-corp-revival/`

## Commands

```sh
bash android/termux/crime-corp-server.sh status
bash android/termux/crime-corp-server.sh logs
bash android/termux/crime-corp-server.sh stop
bash android/termux/crime-corp-server.sh restart
```

To use a different local port, set `CCR_PORT` before invoking the script, for example:

```sh
CCR_PORT=8123 bash android/termux/crime-corp-server.sh start
```

The server remains local to the phone. Do not change its bind address to `0.0.0.0` or expose it to a public network.

## Validation

After starting, the launcher requests `http://127.0.0.1:8000/health` and prints the JSON health response. The backend process and SQLite data are independent of the original game app.

Android may stop background processes under battery or memory pressure. If the health check later fails, reopen Termux and run `status`, then `start` if needed. This launcher does not claim to provide a persistent Android foreground service.

## Current integration limit

The existing Unity C# client in `unity/CrimeCorp.Client` targets this repository's API, not the original v0.9.1 APK. A supported client integration or an independent compatible client is still required before this backend can provide game startup or gameplay services to a game client.
