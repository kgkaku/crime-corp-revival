using System;
using System.Collections;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

namespace CrimeCorp.Client
{
    /// <summary>
    /// Coroutine-based Unity transport for the independent local Crime Corp Revival API.
    /// This client deliberately accepts loopback URLs only.
    /// </summary>
    public sealed class CrimeCorpApiClient : MonoBehaviour
    {
        [SerializeField] private string baseUrl = "http://127.0.0.1:8000";
        [SerializeField, Min(1)] private int timeoutSeconds = 5;

        public string BaseUrl
        {
            get { return baseUrl; }
            set
            {
                ValidateBaseUrl(value);
                baseUrl = value.TrimEnd('/');
            }
        }

        private void Awake()
        {
            ValidateBaseUrl(baseUrl);
            baseUrl = baseUrl.TrimEnd('/');
        }

        public void GetHealth(Action<ApiResult> completed)
        {
            Send("GET", "/health", null, completed);
        }

        public void CreateProfile(CreateProfileRequest payload, Action<ApiResult> completed)
        {
            Send("POST", "/api/v1/profiles", JsonUtility.ToJson(payload), completed);
        }

        public void GetProfile(string playerId, Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/profiles/" + Escape(playerId), null, completed);
        }

        public void GetProgression(string playerId, Action<ApiResult> completed)
        {
            Send("GET", ProfilePath(playerId) + "/progression", null, completed);
        }

        public void UpdateProgression(string playerId, UpdateProgressionRequest payload,
            Action<ApiResult> completed)
        {
            Send("PUT", ProfilePath(playerId) + "/progression",
                JsonUtility.ToJson(payload), completed);
        }

        public void ListInventory(string playerId, Action<ApiResult> completed)
        {
            Send("GET", ProfilePath(playerId) + "/inventory", null, completed);
        }

        public void ListWallets(string playerId, Action<ApiResult> completed)
        {
            Send("GET", ProfilePath(playerId) + "/wallets", null, completed);
        }

        public void Transact(string playerId, string currencyCode,
            WalletTransactionRequest payload, Action<ApiResult> completed)
        {
            Send("POST", ProfilePath(playerId) + "/wallets/" + Escape(currencyCode)
                + "/transactions", JsonUtility.ToJson(payload), completed);
        }

        private string ProfilePath(string playerId)
        {
            return "/api/v1/profiles/" + Escape(playerId);
        }

        private static string Escape(string value)
        {
            if (String.IsNullOrEmpty(value))
                throw new ArgumentException("Identifier must not be empty.", "value");
            return Uri.EscapeDataString(value);
        }

        private void Send(string method, string path, string json,
            Action<ApiResult> completed)
        {
            if (completed == null)
                throw new ArgumentNullException("completed");

            StartCoroutine(SendRoutine(method, path, json, completed));
        }

        private IEnumerator SendRoutine(string method, string path, string json,
            Action<ApiResult> completed)
        {
            using (var request = new UnityWebRequest(baseUrl + path, method))
            {
                request.downloadHandler = new DownloadHandlerBuffer();
                request.timeout = Mathf.Max(1, timeoutSeconds);

                if (json != null)
                {
                    request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
                    request.SetRequestHeader("Content-Type", "application/json; charset=utf-8");
                }

                request.SetRequestHeader("Accept", "application/json");
                yield return request.SendWebRequest();

                long status = request.responseCode;
                string body = request.downloadHandler == null
                    ? String.Empty
                    : request.downloadHandler.text;
                bool success = request.result == UnityWebRequest.Result.Success
                    && status >= 200 && status < 300;

                completed(new ApiResult(success, status, body, request.error));
            }
        }

        private static void ValidateBaseUrl(string value)
        {
            Uri parsed;
            if (!Uri.TryCreate(value, UriKind.Absolute, out parsed)
                || (parsed.Scheme != Uri.UriSchemeHttp && parsed.Scheme != Uri.UriSchemeHttps)
                || !parsed.IsLoopback
                || !String.IsNullOrEmpty(parsed.UserInfo)
                || !String.IsNullOrEmpty(parsed.Query)
                || !String.IsNullOrEmpty(parsed.Fragment)
                || (parsed.AbsolutePath != "/" && parsed.AbsolutePath != ""))
            {
                throw new ArgumentException(
                    "Base URL must be an HTTP(S) loopback address such as http://127.0.0.1:8000.",
                    "value");
            }
        }
    }

    public sealed class ApiResult
    {
        public readonly bool IsSuccess;
        public readonly long StatusCode;
        public readonly string Body;
        public readonly string TransportError;

        public ApiResult(bool isSuccess, long statusCode, string body, string transportError)
        {
            IsSuccess = isSuccess;
            StatusCode = statusCode;
            Body = body;
            TransportError = transportError;
        }
    }
}
