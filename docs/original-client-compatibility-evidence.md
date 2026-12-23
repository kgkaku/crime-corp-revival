# Original Client Compatibility Evidence

## Purpose

Record externally documented facts that help scope the original Crime Corp Android client's startup investigation. This file does not describe or reproduce private network protocols, undocumented endpoints, or proprietary implementation details.

## Confirmed from the repository's original package inventory

- Package: `com.shorigames.crimecorp`
- Recorded version: `0.9.1`
- Unity runtime: `2020.3.20f1`
- Scripting backend: IL2CPP
- The original distribution was split across multiple APK components.
- The original client has not been shown to support a configurable local service endpoint.

See [technical-inventory.md](technical-inventory.md) and [offline-feasibility.md](offline-feasibility.md).

## Public listing evidence

- TapTap identifies Shori Games as the provider, records the last update as 2022-05-05, and labels the game as requiring a network connection: https://www.taptap.io/br/app/223533/review
- Mob.org currently labels the title outdated and says it is no longer supported by the developer: https://mob.org/en/android/games/g-crime-corp

These are third-party catalog records, not statements from Shori Games. They support the working assumption that the original service may no longer be available, but they do not prove which startup request fails or whether every game mode requires a server.

## What this evidence does and does not establish

Established:
- The published listing describes a network-required application.
- The package inventory identifies a Unity IL2CPP Android client.
- No supported local-server configuration has been identified in this project.

Not established:
- The original backend's hostnames, routes, authentication scheme, or data formats.
- Whether the first startup failure is caused by authentication, remote configuration, content delivery, or another dependency.
- Whether Shori Games provides an authorized integration interface.
- Whether the original client can be made to use a local service without a developer-supported integration path.

## Engineering decision

Do not add guessed endpoints or claim that the existing local backend is compatible with the original APK. Do not patch the proprietary client or bypass its authentication or runtime protections.

The next valid compatibility gate is an authorized integration specification or developer-provided configuration/interface. Until that exists, repository work can improve the independent local-service foundation, but cannot honestly be described as an original-client revival.

## Acceptance criteria for an eventual original-client integration

- A documented, authorized client-to-local-service interface exists.
- The startup sequence is mapped from supported documentation or developer-provided evidence.
- A client build can initialize using local configuration without contacting retired services.
- Offline cold start, local persistence, and restart are verified on the target Android device.
- Any behavior not present in the original is clearly labeled as replacement behavior.
