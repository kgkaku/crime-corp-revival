using NUnit.Framework;
using UnityEngine;

namespace CrimeCorp.Gameplay.Tests
{
    public sealed class MissionControllerTests
    {
        private GameObject host;
        private MissionController mission;

        [SetUp]
        public void SetUp()
        {
            host = new GameObject("MissionControllerTests");
            mission = host.AddComponent<MissionController>();
            mission.SetRequiredCases(3);
        }

        [TearDown]
        public void TearDown()
        {
            if (host != null)
                Object.DestroyImmediate(host);
        }

        [Test]
        public void DeliveryIsLockedUntilAllCasesAreCollected()
        {
            Assert.IsFalse(mission.CanDeliver);

            mission.CollectCase();
            mission.CollectCase();
            Assert.IsFalse(mission.CanDeliver);

            mission.CollectCase();
            Assert.IsTrue(mission.CanDeliver);
        }

        [Test]
        public void CompletingMissionLocksFurtherDelivery()
        {
            mission.CollectCase();
            mission.CollectCase();
            mission.CollectCase();

            Assert.IsTrue(mission.CanDeliver);
            mission.CompleteMission();

            Assert.IsFalse(mission.CanDeliver);
        }

        [Test]
        public void ExtraCollectionsCannotExceedRequiredCount()
        {
            mission.CollectCase();
            mission.CollectCase();
            mission.CollectCase();
            mission.CollectCase();

            Assert.IsTrue(mission.CanDeliver);
        }
    }
}
