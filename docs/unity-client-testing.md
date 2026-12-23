# Unity Client Tests and Android Validation (M2.7.0)

## Unity Test Framework

The Unity client now has assembly definitions and an Editor-only NUnit test assembly.

- Runtime assembly: `CrimeCorp.Client`
- Test assembly: `CrimeCorp.Client.Tests`
- Test source: `unity/CrimeCorp.Client/Tests/Editor/CrimeCorpApiClientTests.cs`

The tests cover:
- acceptance of IPv4, hostname, and IPv6 loopback URLs;
- rejection of public/LAN addresses, unsupported schemes, credentials, paths, query strings, fragments, and malformed values;
- preservation of the configured URL after a rejected assignment;
- JSON serialization of profile, progression, and economy request DTOs;
- preservation of HTTP status, response body, and transport error fields.

## Import into Unity 2020.3.20f1

Copy the complete `unity/CrimeCorp.Client/` directory into the `Assets` folder of an independent Unity project. The runtime and test assembly definitions should remain beside their respective source folders.

Open **Window → General → Test Runner**, select **EditMode**, and run all tests in `CrimeCorp.Client.Tests`.

The test assembly is Editor-only. It does not add NUnit to Android player builds.

## Android loopback behavior

`127.0.0.1` on Android means the Android device itself. It does not reach a Python server running on a different computer. The backend must run on the same device for this address to work.

The default URL uses HTTP. Android applications may block cleartext traffic depending on target SDK and manifest/network-security configuration. For local development, any cleartext exception should be limited to loopback and must not open the backend to LAN or public interfaces.

## Current validation boundary

GitHub Actions can run the Python backend tests, but this repository does not contain Unity Editor binaries and cannot execute Unity EditMode tests in its current CI workflow. The Unity tests must be run in Unity Editor 2020.3.20f1 or a compatible version. Android build and device smoke testing also remain manual.

## Manual device smoke test

1. Import the client into the Unity project.
2. Run all EditMode tests.
3. Build a development APK.
4. Start the Python backend on the same Android device, bound only to loopback.
5. Call `GetHealth` from the Unity scene.
6. Confirm HTTP 200 and schema version in the response.
7. Stop the backend and confirm the client reports a connection failure.

Do not use a LAN or public bind address for this loopback-only test plan.
