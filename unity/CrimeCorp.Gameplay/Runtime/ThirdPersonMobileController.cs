using UnityEngine;

namespace CrimeCorp.Gameplay
{
    [RequireComponent(typeof(CharacterController))]
    public sealed class ThirdPersonMobileController : MonoBehaviour
    {
        [SerializeField] private float moveSpeed = 5.2f;
        [SerializeField] private float rotationSpeed = 12f;
        [SerializeField] private float gravity = -22f;
        [SerializeField] private float lookSensitivity = 0.16f;

        private CharacterController character;
        private Vector2 moveInput;
        private float verticalVelocity;
        private float cameraYaw;
        private float cameraPitch = 17f;
        private int moveFinger = -1;
        private int lookFinger = -1;
        private Vector2 moveOrigin;
        private Vector2 previousLook;

        public float CameraYaw { get { return cameraYaw; } }
        public float CameraPitch { get { return cameraPitch; } }

        private void Awake()
        {
            character = GetComponent<CharacterController>();
            cameraYaw = transform.eulerAngles.y;
        }

        private void Update()
        {
            ReadTouchInput();

#if UNITY_EDITOR || UNITY_STANDALONE
            if (Input.GetMouseButton(0))
            {
                if (Input.mousePosition.x < Screen.width * 0.48f)
                    moveInput = new Vector2(Input.GetAxis("Horizontal"), Input.GetAxis("Vertical"));
            }
            else if (moveFinger == -1)
            {
                moveInput = new Vector2(Input.GetAxis("Horizontal"), Input.GetAxis("Vertical"));
            }

            if (Input.GetMouseButton(1))
            {
                cameraYaw += Input.GetAxis("Mouse X") * 3f;
                cameraPitch -= Input.GetAxis("Mouse Y") * 2f;
            }
#endif

            cameraPitch = Mathf.Clamp(cameraPitch, 8f, 48f);
            MoveCharacter();
        }

        private void ReadTouchInput()
        {
            if (Input.touchCount == 0)
            {
                if (moveFinger != -1) moveInput = Vector2.zero;
                moveFinger = -1;
                lookFinger = -1;
                return;
            }

            for (int i = 0; i < Input.touchCount; i++)
            {
                Touch touch = Input.GetTouch(i);
                if (touch.phase == TouchPhase.Began)
                {
                    if (touch.position.x < Screen.width * 0.48f && moveFinger == -1)
                    {
                        moveFinger = touch.fingerId;
                        moveOrigin = touch.position;
                    }
                    else if (touch.position.x >= Screen.width * 0.48f && lookFinger == -1)
                    {
                        lookFinger = touch.fingerId;
                        previousLook = touch.position;
                    }
                }

                if (touch.fingerId == moveFinger)
                {
                    if (touch.phase == TouchPhase.Ended || touch.phase == TouchPhase.Canceled)
                    {
                        moveFinger = -1;
                        moveInput = Vector2.zero;
                    }
                    else
                    {
                        Vector2 offset = (touch.position - moveOrigin) / 85f;
                        moveInput = Vector2.ClampMagnitude(offset, 1f);
                    }
                }

                if (touch.fingerId == lookFinger)
                {
                    if (touch.phase == TouchPhase.Ended || touch.phase == TouchPhase.Canceled)
                    {
                        lookFinger = -1;
                    }
                    else
                    {
                        Vector2 delta = touch.position - previousLook;
                        cameraYaw += delta.x * lookSensitivity;
                        cameraPitch -= delta.y * lookSensitivity * 0.65f;
                        previousLook = touch.position;
                    }
                }
            }
        }

        private void MoveCharacter()
        {
            Vector3 forward = Quaternion.Euler(0f, cameraYaw, 0f) * Vector3.forward;
            Vector3 right = Quaternion.Euler(0f, cameraYaw, 0f) * Vector3.right;
            Vector3 direction = Vector3.ClampMagnitude(
                forward * moveInput.y + right * moveInput.x, 1f);

            if (direction.sqrMagnitude > 0.001f)
            {
                Quaternion target = Quaternion.LookRotation(direction, Vector3.up);
                transform.rotation = Quaternion.Slerp(transform.rotation, target,
                    rotationSpeed * Time.deltaTime);
            }

            if (character.isGrounded && verticalVelocity < 0f)
                verticalVelocity = -2f;

            verticalVelocity += gravity * Time.deltaTime;
            Vector3 velocity = direction * moveSpeed;
            velocity.y = verticalVelocity;
            character.Move(velocity * Time.deltaTime);
        }
    }
}
