using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;

namespace CrimeCorp.Client
{
    /// <summary>
    /// Downloads verified content packs into persistent storage and validates them for offline use.
    /// Attach this component beside CrimeCorpApiClient and assign the client in the Inspector.
    /// </summary>
    public sealed class OfflineContentLoader : MonoBehaviour
    {
        private static readonly Regex PackIdPattern =
            new Regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", RegexOptions.Compiled);
        private static readonly Regex DigestPattern =
            new Regex("^[a-f0-9]{64}$", RegexOptions.Compiled);
        private static readonly Regex VersionPattern =
            new Regex("^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$", RegexOptions.Compiled);

        [SerializeField] private CrimeCorpApiClient apiClient;

        public void SyncPack(string packId, Action<ContentPackLoadResult> completed)
        {
            ValidatePackId(packId);
            if (completed == null)
                throw new ArgumentNullException("completed");
            if (apiClient == null)
                throw new InvalidOperationException("CrimeCorpApiClient is not assigned.");
            StartCoroutine(SyncPackRoutine(packId, completed));
        }

        public void LoadCachedPack(string packId, string version,
            Action<ContentPackLoadResult> completed)
        {
            ValidatePackId(packId);
            ValidateVersion(version);
            if (completed == null)
                throw new ArgumentNullException("completed");
            StartCoroutine(LoadCachedPackRoutine(packId, version, completed));
        }

        private System.Collections.IEnumerator SyncPackRoutine(string packId,
            Action<ContentPackLoadResult> completed)
        {
            ApiResult manifestResult = null;
            bool received = false;
            apiClient.GetContentManifest(packId, result =>
            {
                manifestResult = result;
                received = true;
            });
            while (!received)
                yield return null;

            if (manifestResult == null || !manifestResult.IsSuccess)
            {
                completed(ContentPackLoadResult.Failure(
                    "Unable to retrieve content manifest. "
                    + (manifestResult == null ? "No response." : manifestResult.TransportError)));
                yield break;
            }

            ContentPackManifestResponse manifest;
            try
            {
                manifest = JsonUtility.FromJson<ContentPackManifestResponse>(manifestResult.Body);
                ValidateManifest(manifest, packId);
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure("Invalid content manifest: " + exception.Message));
                yield break;
            }

            string packDirectory = GetPackDirectory(packId, manifest.version);
            try
            {
                Directory.CreateDirectory(packDirectory);
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure("Cannot create content cache: " + exception.Message));
                yield break;
            }

            for (int i = 0; i < manifest.assets.Length; i++)
            {
                ContentAssetManifestEntry entry = manifest.assets[i];
                string destination;
                try
                {
                    destination = GetSafeAssetPath(packDirectory, entry.path);
                    if (File.Exists(destination) && FileMatches(destination, entry.sha256, entry.size))
                        continue;
                    string parent = Path.GetDirectoryName(destination);
                    if (!String.IsNullOrEmpty(parent))
                        Directory.CreateDirectory(parent);
                }
                catch (Exception exception)
                {
                    completed(ContentPackLoadResult.Failure("Invalid asset path: " + exception.Message));
                    yield break;
                }

                ContentAssetResult assetResult = null;
                bool assetReceived = false;
                apiClient.DownloadContentAsset(packId, manifest.version, entry.path, result =>
                {
                    assetResult = result;
                    assetReceived = true;
                });
                while (!assetReceived)
                    yield return null;

                if (assetResult == null || !assetResult.IsSuccess)
                {
                    completed(ContentPackLoadResult.Failure(
                        "Asset download failed: " + entry.path));
                    yield break;
                }
                if (assetResult.Data == null || assetResult.Data.LongLength != entry.size
                    || !String.Equals(HashBytes(assetResult.Data), entry.sha256,
                        StringComparison.Ordinal)
                    || !String.Equals(assetResult.Sha256, entry.sha256, StringComparison.Ordinal))
                {
                    completed(ContentPackLoadResult.Failure(
                        "Asset integrity check failed: " + entry.path));
                    yield break;
                }

                try
                {
                    WriteAtomically(destination, assetResult.Data);
                }
                catch (Exception exception)
                {
                    completed(ContentPackLoadResult.Failure(
                        "Cannot store asset " + entry.path + ": " + exception.Message));
                    yield break;
                }
            }

            try
            {
                WriteAtomically(Path.Combine(packDirectory, "manifest.json"),
                    Encoding.UTF8.GetBytes(manifestResult.Body));
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure(
                    "Cannot store content manifest: " + exception.Message));
                yield break;
            }

            try
            {
                string activeVersionPath = Path.Combine(
                    Application.persistentDataPath, "crime-corp-content", packId, "active-version.txt");
                WriteAtomically(activeVersionPath, Encoding.UTF8.GetBytes(manifest.version));
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure(
                    "Cannot update active content version: " + exception.Message));
                yield break;
            }

            completed(ContentPackLoadResult.Success(manifest, packDirectory));
        }

        /// <summary>Loads the last completely synchronized version without network access.</summary>
        public void LoadLatestCachedPack(string packId, Action<ContentPackLoadResult> completed)
        {
            ValidatePackId(packId);
            if (completed == null)
                throw new ArgumentNullException("completed");
            StartCoroutine(LoadLatestCachedPackRoutine(packId, completed));
        }

        /// <summary>
        /// Startup policy: validate and use the active cache first; if unavailable, sync from
        /// the loopback backend. A failed sync never marks a partial pack as active.
        /// </summary>
        public void LoadOfflineFirst(string packId, Action<ContentPackLoadResult> completed)
        {
            ValidatePackId(packId);
            if (completed == null)
                throw new ArgumentNullException("completed");
            StartCoroutine(LoadOfflineFirstRoutine(packId, completed));
        }

        private System.Collections.IEnumerator LoadLatestCachedPackRoutine(
            string packId, Action<ContentPackLoadResult> completed)
        {
            string activeVersionPath = Path.Combine(
                Application.persistentDataPath, "crime-corp-content", packId, "active-version.txt");
            if (!File.Exists(activeVersionPath))
            {
                completed(ContentPackLoadResult.Failure("No active cached content version is recorded."));
                yield break;
            }

            string version;
            try
            {
                version = File.ReadAllText(activeVersionPath, Encoding.UTF8).Trim();
                ValidateVersion(version);
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure("Active content version is invalid: " + exception.Message));
                yield break;
            }

            yield return LoadCachedPackRoutine(packId, version, completed);
        }

        private System.Collections.IEnumerator LoadOfflineFirstRoutine(
            string packId, Action<ContentPackLoadResult> completed)
        {
            ContentPackLoadResult cached = null;
            bool cacheFinished = false;
            StartCoroutine(LoadLatestCachedPackRoutine(packId, result =>
            {
                cached = result;
                cacheFinished = true;
            }));
            while (!cacheFinished)
                yield return null;

            if (cached != null && cached.IsSuccess)
            {
                completed(cached);
                yield break;
            }

            if (apiClient == null)
            {
                completed(ContentPackLoadResult.Failure(
                    "No valid offline cache and no CrimeCorpApiClient is assigned. "
                    + (cached == null ? "" : cached.Error)));
                yield break;
            }

            ContentPackLoadResult synchronized = null;
            bool syncFinished = false;
            StartCoroutine(SyncPackRoutine(packId, result =>
            {
                synchronized = result;
                syncFinished = true;
            }));
            while (!syncFinished)
                yield return null;

            if (synchronized == null || !synchronized.IsSuccess)
            {
                string syncError = synchronized == null ? "No sync response." : synchronized.Error;
                completed(ContentPackLoadResult.Failure(
                    "Offline cache unavailable; backend sync failed. " + syncError));
                yield break;
            }

            completed(synchronized);
        }

        private System.Collections.IEnumerator LoadCachedPackRoutine(string packId, string version,
            Action<ContentPackLoadResult> completed)
        {
            string packDirectory = GetPackDirectory(packId, version);
            string manifestPath = Path.Combine(packDirectory, "manifest.json");
            if (!File.Exists(manifestPath))
            {
                completed(ContentPackLoadResult.Failure("No cached manifest exists for this pack version."));
                yield break;
            }

            ContentPackManifestResponse manifest;
            try
            {
                manifest = JsonUtility.FromJson<ContentPackManifestResponse>(
                    File.ReadAllText(manifestPath, Encoding.UTF8));
                ValidateManifest(manifest, packId);
                if (!String.Equals(manifest.version, version, StringComparison.Ordinal))
                    throw new InvalidDataException("Cached manifest version does not match the request.");

                for (int i = 0; i < manifest.assets.Length; i++)
                {
                    ContentAssetManifestEntry entry = manifest.assets[i];
                    string path = GetSafeAssetPath(packDirectory, entry.path);
                    if (!File.Exists(path) || !FileMatches(path, entry.sha256, entry.size))
                        throw new InvalidDataException("Cached asset is missing or corrupt: " + entry.path);
                }
            }
            catch (Exception exception)
            {
                completed(ContentPackLoadResult.Failure("Cached pack validation failed: " + exception.Message));
                yield break;
            }

            completed(ContentPackLoadResult.Success(manifest, packDirectory, true));
            yield return null;
        }

        public static string GetCachedAssetPath(ContentPackLoadResult pack, string assetPath)
        {
            if (pack == null || !pack.IsSuccess || pack.Manifest == null)
                throw new ArgumentException("A successfully loaded pack is required.", "pack");
            for (int i = 0; i < pack.Manifest.assets.Length; i++)
            {
                ContentAssetManifestEntry entry = pack.Manifest.assets[i];
                if (String.Equals(entry.path, assetPath, StringComparison.Ordinal))
                {
                    string path = GetSafeAssetPath(pack.CacheDirectory, entry.path);
                    if (!FileMatches(path, entry.sha256, entry.size))
                        throw new InvalidDataException("Cached asset failed integrity verification.");
                    return path;
                }
            }
            throw new FileNotFoundException("Asset is not part of the loaded content pack.", assetPath);
        }

        private static void ValidateManifest(ContentPackManifestResponse manifest, string expectedPackId)
        {
            if (manifest == null || !String.Equals(manifest.pack_id, expectedPackId, StringComparison.Ordinal)
                || !DigestPattern.IsMatch(manifest.manifest_hash ?? String.Empty)
                || String.IsNullOrEmpty(manifest.version) || manifest.assets == null
                || manifest.assets.Length > 2048)
                throw new InvalidDataException("Manifest fields are missing or invalid.");
            ValidateVersion(manifest.version);
            for (int i = 0; i < manifest.assets.Length; i++)
            {
                ContentAssetManifestEntry entry = manifest.assets[i];
                if (entry == null || !DigestPattern.IsMatch(entry.sha256 ?? String.Empty)
                    || entry.size < 0 || entry.size > 33554432L
                    || String.IsNullOrEmpty(entry.content_type))
                    throw new InvalidDataException("Asset metadata is invalid.");
                ValidateRelativePath(entry.path);
                for (int j = 0; j < i; j++)
                {
                    if (String.Equals(manifest.assets[j].path, entry.path, StringComparison.Ordinal))
                        throw new InvalidDataException("Manifest contains duplicate asset paths.");
                }
            }
        }

        private static void ValidatePackId(string packId)
        {
            if (!PackIdPattern.IsMatch(packId ?? String.Empty))
                throw new ArgumentException("Invalid content pack identifier.", "packId");
        }

        private static void ValidateVersion(string version)
        {
            if (!VersionPattern.IsMatch(version ?? String.Empty))
                throw new ArgumentException("Invalid content pack version.", "version");
        }

        private static void ValidateRelativePath(string assetPath)
        {
            if (String.IsNullOrEmpty(assetPath) || assetPath.StartsWith("/", StringComparison.Ordinal)
                || assetPath.IndexOf('\\') >= 0 || assetPath.Length > 512)
                throw new ArgumentException("Asset path must be a relative POSIX path.");
            string[] segments = assetPath.Split('/');
            for (int i = 0; i < segments.Length; i++)
            {
                if (String.IsNullOrEmpty(segments[i]) || segments[i] == "."
                    || segments[i] == "..")
                    throw new ArgumentException("Asset path contains an invalid segment.");
            }
        }

        private static string GetPackDirectory(string packId, string version)
        {
            ValidatePackId(packId);
            ValidateVersion(version);
            string root = Path.GetFullPath(Path.Combine(
                Application.persistentDataPath, "crime-corp-content", packId, version));
            string allowedRoot = Path.GetFullPath(Path.Combine(
                Application.persistentDataPath, "crime-corp-content")) + Path.DirectorySeparatorChar;
            if (!root.StartsWith(allowedRoot, StringComparison.Ordinal))
                throw new InvalidDataException("Resolved content path is outside the cache.");
            return root;
        }

        private static string GetSafeAssetPath(string packDirectory, string assetPath)
        {
            ValidateRelativePath(assetPath);
            string fullPath = Path.GetFullPath(Path.Combine(
                packDirectory, assetPath.Replace('/', Path.DirectorySeparatorChar)));
            string allowedRoot = Path.GetFullPath(packDirectory) + Path.DirectorySeparatorChar;
            if (!fullPath.StartsWith(allowedRoot, StringComparison.Ordinal))
                throw new InvalidDataException("Resolved asset path is outside the content pack.");
            return fullPath;
        }

        private static bool FileMatches(string path, string expectedHash, long expectedSize)
        {
            FileInfo info = new FileInfo(path);
            return info.Exists && info.Length == expectedSize
                && String.Equals(HashFile(path), expectedHash, StringComparison.Ordinal);
        }

        private static string HashFile(string path)
        {
            using (FileStream stream = File.OpenRead(path))
            using (SHA256 sha = SHA256.Create())
                return ToHex(sha.ComputeHash(stream));
        }

        private static string HashBytes(byte[] data)
        {
            using (SHA256 sha = SHA256.Create())
                return ToHex(sha.ComputeHash(data));
        }

        private static string ToHex(byte[] bytes)
        {
            StringBuilder builder = new StringBuilder(bytes.Length * 2);
            for (int i = 0; i < bytes.Length; i++)
                builder.Append(bytes[i].ToString("x2"));
            return builder.ToString();
        }

        private static void WriteAtomically(string destination, byte[] data)
        {
            string temporary = destination + ".tmp";
            File.WriteAllBytes(temporary, data);
            if (File.Exists(destination))
                File.Delete(destination);
            File.Move(temporary, destination);
        }
    }

    public sealed class ContentPackLoadResult
    {
        public readonly bool IsSuccess;
        public readonly ContentPackManifestResponse Manifest;
        public readonly string CacheDirectory;
        public readonly string Error;
        public readonly bool UsedCache;

        private ContentPackLoadResult(bool success, ContentPackManifestResponse manifest,
            string cacheDirectory, string error, bool usedCache)
        {
            IsSuccess = success;
            Manifest = manifest;
            CacheDirectory = cacheDirectory;
            Error = error;
            UsedCache = usedCache;
        }

        public static ContentPackLoadResult Success(ContentPackManifestResponse manifest,
            string directory, bool usedCache = false)
        {
            return new ContentPackLoadResult(true, manifest, directory, null, usedCache);
        }

        public static ContentPackLoadResult Failure(string error)
        {
            return new ContentPackLoadResult(false, null, null, error, false);
        }
    }
}
