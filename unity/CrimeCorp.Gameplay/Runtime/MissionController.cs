using UnityEngine;

namespace CrimeCorp.Gameplay
{
    public sealed class MissionController : MonoBehaviour
    {
        private int requiredCases;
        private int collectedCases;
        private bool missionComplete;

        public void SetRequiredCases(int count)
        {
            requiredCases = Mathf.Max(1, count);
        }

        public void CollectCase()
        {
            if (!missionComplete)
                collectedCases = Mathf.Min(requiredCases, collectedCases + 1);
        }

        public bool CanDeliver
        {
            get { return collectedCases >= requiredCases && !missionComplete; }
        }

        public void CompleteMission()
        {
            if (CanDeliver) missionComplete = true;
        }

        private void OnGUI()
        {
            GUI.color = Color.white;
            GUI.Box(new Rect(12f, 12f, 280f, 82f), "DISTRICT DELIVERY");
            string objective = missionComplete
                ? "Mission complete!"
                : "Collect supply cases: " + collectedCases + "/" + requiredCases
                  + (CanDeliver ? "\nReturn to the gold depot." : "\nExplore the district.");
            GUI.Label(new Rect(24f, 42f, 260f, 48f), objective);

            GUI.Label(new Rect(16f, Screen.height - 42f, 320f, 28f),
                "LEFT: Move     RIGHT: Look around");
        }
    }

    public sealed class SupplyPickup : MonoBehaviour
    {
        private Vector3 startPosition;

        private void Start()
        {
            startPosition = transform.position;
        }

        private void Update()
        {
            transform.Rotate(0f, 55f * Time.deltaTime, 0f, Space.World);
            transform.position = startPosition
                + Vector3.up * (0.15f + Mathf.Sin(Time.time * 2f) * 0.08f);
        }

        private void OnTriggerEnter(Collider other)
        {
            if (!other.CompareTag("Player")) return;
            MissionController mission = FindObjectOfType<MissionController>();
            if (mission != null) mission.CollectCase();
            Destroy(gameObject);
        }
    }

    public sealed class DepotTrigger : MonoBehaviour
    {
        private void OnTriggerEnter(Collider other)
        {
            if (!other.CompareTag("Player")) return;
            MissionController mission = FindObjectOfType<MissionController>();
            if (mission != null && mission.CanDeliver)
                mission.CompleteMission();
        }
    }
}
