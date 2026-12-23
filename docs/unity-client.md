# Unity C# Client (M2.6.0)

This folder contains a small Unity coroutine-based HTTP client for the project's independent local API. It is not an adapter for the original Crime Corp APK and does not assume any undocumented service protocol.

## Compatibility target

- Unity 2020.3 LTS API surface.
- `UnityEngine.Networking.UnityWebRequest`.
- No third-party packages.
- Source-only delivery. The repository CI tests the Python backend; it does not compile Unity assemblies. A Unity Editor import/build is still required for engine-level compilation validation.

## Import

Copy `unity/CrimeCorp.Client/Runtime/` into the `Assets` folder of an independent Unity project. Add `CrimeCorpApiClient` to a GameObject. Keep the default base URL for a backend running on the same device.

## Example

```csharp
using CrimeCorp.Client;
using UnityEngine;

public class LocalBackendExample : MonoBehaviour
{
    [SerializeField] private CrimeCorpApiClient client;

    private void Start()
    {
        client.GetHealth(result =>
        {
            if (!result.IsSuccess)
            {
                Debug.LogError("Backend request failed: " + result.StatusCode
                    + " " + result.TransportError + " " + result.Body);
                return;
            }

            HealthResponse health = JsonUtility.FromJson<HealthResponse>(result.Body);
            Debug.Log("Local backend status: " + health.status);
        });
    }
}
```

## Included API calls

- `GetHealth`
- `CreateProfile`
- `GetProfile`
- `GetProgression`
- `UpdateProgression`
- `ListInventory`
- `ListWallets`
- `Transact`

Each callback receives `ApiResult` with `IsSuccess`, HTTP `StatusCode`, raw JSON `Body`, and `TransportError`. Raw response bodies are retained so callers can parse endpoint-specific response envelopes without a dynamic JSON dependency.

## Local-only safety

The client rejects non-loopback base URLs. It cannot be pointed at a public server by changing the Inspector field. The default `127.0.0.1` means the same device as the Unity app; it does not refer to a separate computer.

For Android builds, Android's cleartext-traffic policy may block the default local HTTP URL. If enabling cleartext for a development build, keep the client loopback-only and do not expose the backend on a public or LAN interface. Production transport policy needs a separate review.

## Error handling

- HTTP errors return `IsSuccess == false` and preserve the server's JSON error body.
- Connection failures and timeouts return the transport error string.
- Mutating economy calls should always provide a stable `idempotency_key` when retrying after an uncertain network result.
- Progression writes must send the latest `expected_version`; a conflict requires fetching current progression before retrying.

## Manual Unity validation checklist

1. Import the Runtime folder into Unity 2020.3.20f1 or a compatible later LTS editor.
2. Confirm there are no C# compiler errors.
3. Run the Python backend on the same host/device at port 8000.
4. Call `GetHealth` and verify a 200 response.
5. Create a test profile, then fetch it by the returned player ID.
6. Verify an invalid profile ID returns a non-success result with a JSON error envelope.
7. Stop the backend and verify the callback reports a transport failure.

No Unity Editor or Android runtime build is executed by GitHub Actions in this repository.
