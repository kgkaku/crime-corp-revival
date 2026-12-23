using UnityEngine;

namespace CrimeCorp.Gameplay
{
    /// <summary>
    /// Creates a self-contained greybox city scene at runtime.
    /// Add this component to an empty GameObject in a new Unity scene.
    /// </summary>
    public sealed class PrototypeBootstrap : MonoBehaviour
    {
        private void Start()
        {
            BuildLighting();
            BuildDistrict();
            BuildPlayer();
            BuildMission();
            BuildCamera();
        }

        private static void BuildLighting()
        {
            RenderSettings.ambientLight = new Color(0.62f, 0.66f, 0.72f);
            var lightObject = new GameObject("Prototype Sun");
            var light = lightObject.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.15f;
            light.transform.rotation = Quaternion.Euler(48f, -32f, 0f);
        }

        private static void BuildDistrict()
        {
            Material ground = MakeMaterial(new Color(0.22f, 0.28f, 0.25f));
            Material road = MakeMaterial(new Color(0.12f, 0.13f, 0.15f));
            Material sidewalk = MakeMaterial(new Color(0.48f, 0.49f, 0.46f));
            Material[] buildingMaterials =
            {
                MakeMaterial(new Color(0.54f, 0.48f, 0.39f)),
                MakeMaterial(new Color(0.42f, 0.49f, 0.54f)),
                MakeMaterial(new Color(0.60f, 0.57f, 0.48f)),
                MakeMaterial(new Color(0.38f, 0.42f, 0.40f))
            };

            CreateCube("District Ground", new Vector3(0f, -0.25f, 0f),
                new Vector3(90f, 0.5f, 90f), ground);

            CreateCube("North-South Road", new Vector3(0f, 0.01f, 0f),
                new Vector3(10f, 0.12f, 90f), road);
            CreateCube("East-West Road", new Vector3(0f, 0.02f, 0f),
                new Vector3(90f, 0.12f, 10f), road);

            CreateCube("North Sidewalk", new Vector3(0f, 0.08f, 6.1f),
                new Vector3(90f, 0.12f, 1.8f), sidewalk);
            CreateCube("South Sidewalk", new Vector3(0f, 0.08f, -6.1f),
                new Vector3(90f, 0.12f, 1.8f), sidewalk);
            CreateCube("East Sidewalk", new Vector3(6.1f, 0.08f, 0f),
                new Vector3(1.8f, 0.12f, 90f), sidewalk);
            CreateCube("West Sidewalk", new Vector3(-6.1f, 0.08f, 0f),
                new Vector3(1.8f, 0.12f, 90f), sidewalk);

            int index = 0;
            for (int x = -1; x <= 1; x++)
            {
                for (int z = -1; z <= 1; z++)
                {
                    if (x == 0 && z == 0) continue;
                    float px = x * 25f;
                    float pz = z * 25f;
                    float width = 10f + (index % 2) * 3f;
                    float depth = 10f + ((index + 1) % 2) * 3f;
                    float height = 7f + (index % 4) * 2.5f;
                    CreateCube("City Building " + index,
                        new Vector3(px, height * 0.5f, pz),
                        new Vector3(width, height, depth),
                        buildingMaterials[index % buildingMaterials.Length]);
                    index++;
                }
            }

            // Low barriers define the prototype district without blocking the streets.
            CreateCube("District Boundary North", new Vector3(0f, 1f, 44f),
                new Vector3(90f, 2f, 1f), buildingMaterials[3]);
            CreateCube("District Boundary South", new Vector3(0f, 1f, -44f),
                new Vector3(90f, 2f, 1f), buildingMaterials[3]);
            CreateCube("District Boundary East", new Vector3(44f, 1f, 0f),
                new Vector3(1f, 2f, 90f), buildingMaterials[3]);
            CreateCube("District Boundary West", new Vector3(-44f, 1f, 0f),
                new Vector3(1f, 2f, 90f), buildingMaterials[3]);
        }

        private static void BuildPlayer()
        {
            GameObject player = new GameObject("Player");
            player.tag = "Player";
            player.transform.position = new Vector3(0f, 0f, -13f);

            CharacterController character = player.AddComponent<CharacterController>();
            character.height = 2f;
            character.radius = 0.42f;
            character.center = new Vector3(0f, 1f, 0f);
            character.stepOffset = 0.3f;
            character.slopeLimit = 45f;

            GameObject visual = GameObject.CreatePrimitive(PrimitiveType.Capsule);
            visual.name = "Player Visual";
            visual.transform.SetParent(player.transform, false);
            visual.transform.localPosition = new Vector3(0f, 1f, 0f);
            Object.Destroy(visual.GetComponent<CapsuleCollider>());
            visual.GetComponent<Renderer>().material =
                MakeMaterial(new Color(0.18f, 0.35f, 0.72f));

            player.AddComponent<ThirdPersonMobileController>();
        }

        private static void BuildMission()
        {
            MissionController mission = new GameObject("Mission Controller")
                .AddComponent<MissionController>();

            Vector3[] casePositions =
            {
                new Vector3(-16f, 0.8f, -17f),
                new Vector3(17f, 0.8f, 14f),
                new Vector3(-18f, 0.8f, 20f)
            };

            for (int i = 0; i < casePositions.Length; i++)
            {
                GameObject supply = GameObject.CreatePrimitive(PrimitiveType.Cube);
                supply.name = "Supply Case " + (i + 1);
                supply.transform.position = casePositions[i];
                supply.transform.localScale = new Vector3(1.1f, 1.1f, 1.1f);
                supply.GetComponent<Renderer>().material =
                    MakeMaterial(new Color(0.12f, 0.78f, 0.66f));
                BoxCollider trigger = supply.AddComponent<BoxCollider>();
                trigger.isTrigger = true;
                supply.AddComponent<SupplyPickup>();
            }

            GameObject depot = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            depot.name = "Delivery Depot";
            depot.transform.position = new Vector3(0f, 0.12f, -27f);
            depot.transform.localScale = new Vector3(3.5f, 0.12f, 3.5f);
            depot.GetComponent<Renderer>().material =
                MakeMaterial(new Color(0.95f, 0.68f, 0.16f));
            Object.Destroy(depot.GetComponent<CapsuleCollider>());
            BoxCollider depotTrigger = depot.AddComponent<BoxCollider>();
            depotTrigger.size = new Vector3(1.2f, 20f, 1.2f);
            depotTrigger.isTrigger = true;
            depot.AddComponent<DepotTrigger>();
            mission.SetRequiredCases(casePositions.Length);
        }

        private static void BuildCamera()
        {
            Camera oldCamera = Camera.main;
            if (oldCamera != null) Object.Destroy(oldCamera.gameObject);

            GameObject cameraObject = new GameObject("Main Camera");
            cameraObject.tag = "MainCamera";
            Camera camera = cameraObject.AddComponent<Camera>();
            camera.fieldOfView = 65f;
            camera.nearClipPlane = 0.1f;
            camera.farClipPlane = 180f;
            cameraObject.AddComponent<AudioListener>();
            CameraFollow follow = cameraObject.AddComponent<CameraFollow>();
            follow.SetTarget(GameObject.FindGameObjectWithTag("Player").transform);
        }

        private static GameObject CreateCube(string name, Vector3 position,
            Vector3 scale, Material material)
        {
            GameObject cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            cube.name = name;
            cube.transform.position = position;
            cube.transform.localScale = scale;
            cube.GetComponent<Renderer>().sharedMaterial = material;
            return cube;
        }

        private static Material MakeMaterial(Color color)
        {
            Shader shader = Shader.Find("Standard");
            if (shader == null) shader = Shader.Find("Universal Render Pipeline/Lit");
            Material material = new Material(shader);
            material.color = color;
            return material;
        }
    }
}
