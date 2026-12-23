using UnityEngine;

namespace CrimeCorp.Gameplay
{
    public sealed class CameraFollow : MonoBehaviour
    {
        [SerializeField] private float distance = 6.2f;
        [SerializeField] private float targetHeight = 1.45f;
        [SerializeField] private float smoothSpeed = 12f;
        private Transform target;
        private ThirdPersonMobileController controller;

        public void SetTarget(Transform value)
        {
            target = value;
            controller = value.GetComponent<ThirdPersonMobileController>();
        }

        private void LateUpdate()
        {
            if (target == null) return;

            float yaw = controller != null ? controller.CameraYaw : target.eulerAngles.y;
            float pitch = controller != null ? controller.CameraPitch : 17f;
            Quaternion rotation = Quaternion.Euler(pitch, yaw, 0f);
            Vector3 focus = target.position + Vector3.up * targetHeight;
            Vector3 desired = focus - rotation * Vector3.forward * distance;

            transform.position = Vector3.Lerp(transform.position, desired,
                smoothSpeed * Time.deltaTime);
            transform.rotation = Quaternion.Slerp(transform.rotation,
                Quaternion.LookRotation(focus - transform.position),
                smoothSpeed * Time.deltaTime);
        }
    }
}
