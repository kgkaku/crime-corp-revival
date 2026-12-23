# First Playable Prototype (M3.0.0)

## Included

This is an original, asset-free Unity greybox prototype. It does not load, modify, or depend on the original game's APK or assets.

- Small urban district built from primitive meshes at runtime.
- Third-person capsule player with a follow camera.
- Android touch movement: drag on the left half of the screen to move.
- Android camera control: drag on the right half of the screen to look around.
- Keyboard and mouse fallback in the Unity Editor.
- Three rotating supply cases and a depot delivery objective.
- Simple on-screen mission HUD.

## Add it to a Unity project

Target editor: Unity 2020.3.20f1 or a compatible Unity 2020.3 LTS release.

1. Copy `unity/CrimeCorp.Gameplay/` and `unity/CrimeCorp.Client/` into the project's `Assets/` directory.
2. Create a new empty scene.
3. Create an empty GameObject named `PrototypeBootstrap`.
4. Add the `PrototypeBootstrap` component from `CrimeCorp.Gameplay`.
5. Save the scene and press Play.

The bootstrap creates the district, player, camera, mission objects, and HUD at runtime. No external models, textures, audio, or packages are required. The gameplay EditMode tests cover mission collection, delivery unlock, and completion state.

## Controls

- **Android movement:** touch and drag on the left half of the screen.
- **Android camera:** touch and drag on the right half of the screen.
- **Editor movement:** WASD or arrow keys.
- **Editor camera:** hold the right mouse button and move the mouse.

Collect all three green supply cases, then return to the gold depot to complete the mission.

## Tests

Open **Window → General → Test Runner**, choose **EditMode**, and run `CrimeCorp.Gameplay.Tests`. These tests require Unity Editor and the Unity Test Framework. They have not been executed by GitHub Actions.

## Current limitations

- This is a greybox gameplay prototype, not a recreation of the original game's final art, maps, characters, missions, or mechanics.
- It currently uses primitive geometry and a basic HUD.
- There is no vehicle system, save/load UI, audio, animation rig, or original multiplayer integration yet.
- The backend SDK is not connected to this prototype; local mission logic runs in memory.
- GitHub Actions does not compile Unity projects. The scripts still require an actual Unity Editor compile and Android device test before being considered device-verified.

## Performance direction

The scene uses a small number of primitive objects, one directional light, one camera, and no runtime asset downloads. It is intended as a low-cost starting point for testing movement and the mission loop on modest Android hardware.
