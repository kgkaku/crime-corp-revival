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

        public void GetContentCatalog(Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/content/catalog", null, completed);
        }

        public void GetContentManifest(string packId, Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/content/packs/" + Escape(packId) + "/manifest",
                null, completed);
        }

        public void DownloadContentAsset(string packId, string version, string assetPath,
            Action<ContentAssetResult> completed)
        {
            if (completed == null)
                throw new ArgumentNullException("completed");
            string safePath = EscapeAssetPath(assetPath);
            StartCoroutine(DownloadContentAssetRoutine(packId, version, safePath, completed));
        }

        private IEnumerator DownloadContentAssetRoutine(string packId, string version, string assetPath,
            Action<ContentAssetResult> completed)
        {
            string path = "/api/v1/content/packs/" + Escape(packId) + "/versions/"
                + Escape(version) + "/assets/" + assetPath;
            using (var request = UnityWebRequest.Get(baseUrl + path))
            {
                request.downloadHandler = new DownloadHandlerBuffer();
                request.timeout = Mathf.Max(1, timeoutSeconds);
                request.SetRequestHeader("Accept", "*/*");
                yield return request.SendWebRequest();

                long status = request.responseCode;
                bool success = request.result == UnityWebRequest.Result.Success
                    && status >= 200 && status < 300;
                byte[] data = request.downloadHandler == null
                    ? new byte[0]
                    : request.downloadHandler.data;
                completed(new ContentAssetResult(success, status, data,
                    request.GetResponseHeader("X-Content-SHA256"), request.error));
            }
        }

        private static string EscapeAssetPath(string assetPath)
        {
            if (String.IsNullOrEmpty(assetPath) || assetPath.StartsWith("/", StringComparison.Ordinal)
                || assetPath.IndexOf('\\') >= 0)
                throw new ArgumentException("Asset path must be relative.", "assetPath");

            string[] segments = assetPath.Split('/');
            for (int i = 0; i < segments.Length; i++)
            {
                if (String.IsNullOrEmpty(segments[i]) || segments[i] == "."
                    || segments[i] == "..")
                    throw new ArgumentException("Asset path contains an invalid segment.", "assetPath");
                segments[i] = Escape(segments[i]);
            }
            return String.Join("/", segments);
        }

        public void GetHealth(Action<ApiResult> completed)
        {
            Send("GET", "/health", null, completed);
        }

        public void ListProfiles(Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/profiles", null, completed);
        }

        public void CreateProfileJson(string jsonObject, Action<ApiResult> completed)
        {
            SendJsonObject("POST", "/api/v1/profiles", jsonObject, completed);
        }

        public void PatchProfileJson(string playerId, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("PATCH", ProfilePath(playerId), jsonObject, completed);
        }

        public void DeleteProfile(string playerId, Action<ApiResult> completed)
        {
            Send("DELETE", ProfilePath(playerId), null, completed);
        }

        public void ListProgressionEvents(string playerId, int limit,
            Action<ApiResult> completed)
        {
            ValidateLimit(limit);
            Send("GET", ProfilePath(playerId) + "/progression/events?limit=" + limit,
                null, completed);
        }

        public void RecordProgressionEventJson(string playerId, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("POST", ProfilePath(playerId) + "/progression/events",
                jsonObject, completed);
        }

        public void ListItemDefinitions(Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/items", null, completed);
        }

        public void GetItemDefinition(string itemId, Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/items/" + Escape(itemId), null, completed);
        }

        public void PutItemDefinitionJson(string itemId, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("PUT", "/api/v1/items/" + Escape(itemId), jsonObject, completed);
        }

        public void AdjustInventoryJson(string playerId, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("POST", ProfilePath(playerId) + "/inventory/adjust",
                jsonObject, completed);
        }

        public void SetInventoryItemJson(string playerId, string itemId, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("PUT", ProfilePath(playerId) + "/inventory/" + Escape(itemId),
                jsonObject, completed);
        }

        public void ListConfig(string namespaceName, Action<ApiResult> completed)
        {
            string path = "/api/v1/config";
            if (!String.IsNullOrEmpty(namespaceName))
                path += "?namespace=" + Escape(namespaceName);
            Send("GET", path, null, completed);
        }

        public void GetConfig(string configKey, Action<ApiResult> completed)
        {
            Send("GET", "/api/v1/config/" + Escape(configKey), null, completed);
        }

        public void PutConfigJson(string configKey, string jsonObject,
            Action<ApiResult> completed)
        {
            SendJsonObject("PUT", "/api/v1/config/" + Escape(configKey), jsonObject, completed);
        }

        public void ListLedger(string playerId, string currencyCode, int limit,
            Action<ApiResult> completed)
        {
            ValidateLimit(limit);
            string path = ProfilePath(playerId) + "/economy/ledger?limit=" + limit;
            if (!String.IsNullOrEmpty(currencyCode))
                path += "&currency_code=" + Escape(currencyCode);
            Send("GET", path, null, completed);
        }

        private void SendJsonObject(string method, string path, string jsonObject,
            Action<ApiResult> completed)
        {
            if (String.IsNullOrWhiteSpace(jsonObject)
                || !jsonObject.TrimStart().StartsWith("{", StringComparison.Ordinal)
                || !jsonObject.TrimEnd().EndsWith("}", StringComparison.Ordinal))
            {
                throw new ArgumentException("Request body must be a JSON object.", "jsonObject");
            }
            Send(method, path, jsonObject, completed);
        }

        private static void ValidateLimit(int limit)
        {
            if (limit < 1 || limit > 200)
                throw new ArgumentOutOfRangeException("limit", "Limit must be between 1 and 200.");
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

    public sealed class ContentAssetResult
    {
        public readonly bool IsSuccess;
        public readonly long StatusCode;
        public readonly byte[] Data;
        public readonly string Sha256;
        public readonly string TransportError;

        public ContentAssetResult(bool isSuccess, long statusCode, byte[] data,
            string sha256, string transportError)
        {
            IsSuccess = isSuccess;
            StatusCode = statusCode;
            Data = data ?? new byte[0];
            Sha256 = sha256;
            TransportError = transportError;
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

        public bool TryParse<T>(out T value) where T : class
        {
            value = null;
            if (!IsSuccess || String.IsNullOrWhiteSpace(Body))
                return false;

            try
            {
                value = JsonUtility.FromJson<T>(Body);
                return value != null;
            }
            catch (Exception)
            {
                value = null;
                return false;
            }
        }

        public bool TryParseError(out ApiErrorResponse value)
        {
            value = null;
            if (String.IsNullOrWhiteSpace(Body))
                return false;

            try
            {
                value = JsonUtility.FromJson<ApiErrorResponse>(Body);
                return value != null && value.error != null;
            }
            catch (Exception)
            {
                value = null;
                return false;
            }
        }
    }
}
