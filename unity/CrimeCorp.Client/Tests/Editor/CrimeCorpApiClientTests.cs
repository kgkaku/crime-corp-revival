using System;
using CrimeCorp.Client;
using NUnit.Framework;
using UnityEngine;

namespace CrimeCorp.Client.Tests
{
    public sealed class CrimeCorpApiClientTests
    {
        private GameObject gameObject;
        private CrimeCorpApiClient client;

        [SetUp]
        public void SetUp()
        {
            gameObject = new GameObject("CrimeCorpApiClientTests");
            client = gameObject.AddComponent<CrimeCorpApiClient>();
        }

        [TearDown]
        public void TearDown()
        {
            if (gameObject != null)
                UnityEngine.Object.DestroyImmediate(gameObject);
        }

        [TestCase("http://127.0.0.1:8000")]
        [TestCase("http://localhost:8000")]
        [TestCase("https://[::1]:8443")]
        public void BaseUrl_AcceptsLoopbackHttpAddresses(string value)
        {
            Assert.DoesNotThrow(() => client.BaseUrl = value);
            Assert.AreEqual(value, client.BaseUrl);
        }

        [TestCase("https://example.com")]
        [TestCase("http://192.168.1.10:8000")]
        [TestCase("ftp://127.0.0.1:8000")]
        [TestCase("http://user:pass@127.0.0.1:8000")]
        [TestCase("http://127.0.0.1:8000/api")]
        [TestCase("http://127.0.0.1:8000?debug=1")]
        [TestCase("http://127.0.0.1:8000#fragment")]
        [TestCase("")]
        [TestCase(null)]
        public void BaseUrl_RejectsNonLoopbackOrMalformedAddresses(string value)
        {
            Assert.Throws<ArgumentException>(() => client.BaseUrl = value);
        }

        [Test]
        public void BaseUrl_RemainsUnchangedAfterRejectedAssignment()
        {
            string original = client.BaseUrl;
            Assert.Throws<ArgumentException>(() => client.BaseUrl = "https://example.com");
            Assert.AreEqual(original, client.BaseUrl);
        }

        [Test]
        public void CreateProfileRequest_SerializesExpectedApiField()
        {
            string json = JsonUtility.ToJson(new CreateProfileRequest
            {
                display_name = "Test Player"
            });

            StringAssert.Contains("\"display_name\":\"Test Player\"", json);
        }

        [Test]
        public void ProgressionRequest_SerializesConcurrencyVersion()
        {
            string json = JsonUtility.ToJson(new UpdateProgressionRequest
            {
                expected_version = 4,
                level = 3,
                experience = 125,
                current_stage = "stage-a"
            });

            StringAssert.Contains("\"expected_version\":4", json);
            StringAssert.Contains("\"experience\":125", json);
        }

        [Test]
        public void WalletTransactionRequest_SerializesIdempotencyKey()
        {
            string json = JsonUtility.ToJson(new WalletTransactionRequest
            {
                delta = 25,
                reason = "test",
                idempotency_key = "unity-test-1"
            });

            StringAssert.Contains("\"idempotency_key\":\"unity-test-1\"", json);
        }

        [Test]
        public void ContentPackManifestResponse_ParsesVerifiedAssetMetadata()
        {
            var result = new ApiResult(true, 200,
                "{\"pack_id\":\"starter\",\"version\":\"1.0.0\","
                + "\"title\":\"Starter\",\"manifest_hash\":\"abc\","
                + "\"assets\":[{\"path\":\"data/world.json\","
                + "\"sha256\":\"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\","
                + "\"size\":42,\"content_type\":\"application/json\"}]}",
                null);
            ContentPackManifestResponse parsed;

            Assert.IsTrue(result.TryParse(out parsed));
            Assert.AreEqual("starter", parsed.pack_id);
            Assert.AreEqual("1.0.0", parsed.version);
            Assert.AreEqual(1, parsed.assets.Length);
            Assert.AreEqual("data/world.json", parsed.assets[0].path);
            Assert.AreEqual(42L, parsed.assets[0].size);
        }

        [Test]
        public void ContentAssetResult_PreservesBinaryPayloadAndDigest()
        {
            byte[] bytes = { 1, 2, 3, 4 };
            var result = new ContentAssetResult(true, 200, bytes, "digest", null);

            Assert.IsTrue(result.IsSuccess);
            Assert.AreEqual(200, result.StatusCode);
            CollectionAssert.AreEqual(bytes, result.Data);
            Assert.AreEqual("digest", result.Sha256);
        }

        [Test]
        public void ContentPackLoadResult_IdentifiesCacheVersusBackendStartup()
        {
            var manifest = new ContentPackManifestResponse();
            var cached = ContentPackLoadResult.Success(manifest, "/cache", true);
            var downloaded = ContentPackLoadResult.Success(manifest, "/cache");

            Assert.IsTrue(cached.IsSuccess);
            Assert.IsTrue(cached.UsedCache);
            Assert.IsFalse(downloaded.UsedCache);
            Assert.IsFalse(ContentPackLoadResult.Failure("missing").UsedCache);
        }

        [Test]
        public void ApiResult_PreservesHttpAndTransportDetails()
        {
            var result = new ApiResult(false, 409, "{\"error\":{}}", "conflict");

            Assert.IsFalse(result.IsSuccess);
            Assert.AreEqual(409, result.StatusCode);
            Assert.AreEqual("{\"error\":{}}", result.Body);
            Assert.AreEqual("conflict", result.TransportError);
        }

        [TestCase("[]")]
        [TestCase("\"not-an-object\"")]
        [TestCase("")]
        [TestCase(null)]
        public void RawJsonMethods_RejectNonObjectBodies(string body)
        {
            Assert.Throws<ArgumentException>(
                () => client.CreateProfileJson(body, result => { }));
        }

        [TestCase(0)]
        [TestCase(-1)]
        [TestCase(201)]
        public void PaginatedMethods_RejectOutOfRangeLimits(int limit)
        {
            Assert.Throws<ArgumentOutOfRangeException>(
                () => client.ListProgressionEvents("player-1", limit, result => { }));
            Assert.Throws<ArgumentOutOfRangeException>(
                () => client.ListLedger("player-1", null, limit, result => { }));
        }

        [Test]
        public void ApiResult_TryParseReadsSuccessfulHealthResponse()
        {
            var result = new ApiResult(true, 200,
                "{\"status\":\"ok\",\"schema_version\":\"2.1.0\",\"database\":{\"status\":\"ok\"}}",
                null);

            HealthResponse parsed;
            Assert.IsTrue(result.TryParse(out parsed));
            Assert.AreEqual("ok", parsed.status);
            Assert.AreEqual("2.1.0", parsed.schema_version);
            Assert.AreEqual("ok", parsed.database.status);
        }

        [Test]
        public void ApiResult_TryParseErrorReadsStandardErrorEnvelope()
        {
            var result = new ApiResult(false, 404,
                "{\"error\":{\"code\":\"not_found\",\"message\":\"Missing player\"}}",
                null);

            HealthResponse ignored;
            ApiErrorResponse error;
            Assert.IsFalse(result.TryParse(out ignored));
            Assert.IsTrue(result.TryParseError(out error));
            Assert.AreEqual("not_found", error.error.code);
            Assert.AreEqual("Missing player", error.error.message);
        }

        [Test]
        public void ApiResult_TryParseRejectsEmptyOrUnsuccessfulResponses()
        {
            var noContent = new ApiResult(true, 204, "", null);
            var failed = new ApiResult(false, 500, "{\"status\":\"error\"}", "server error");
            HealthResponse parsed;

            Assert.IsFalse(noContent.TryParse(out parsed));
            Assert.IsFalse(failed.TryParse(out parsed));
        }

        [Test]
        public void ProfileListResponse_ParsesArrayOfProfiles()
        {
            var result = new ApiResult(true, 200,
                "{\"profiles\":[{\"player_id\":\"p1\",\"display_name\":\"Player\"}]}",
                null);
            ProfileListResponse parsed;

            Assert.IsTrue(result.TryParse(out parsed));
            Assert.AreEqual(1, parsed.profiles.Length);
            Assert.AreEqual("p1", parsed.profiles[0].player_id);
            Assert.AreEqual("Player", parsed.profiles[0].display_name);
        }
    }
}
