# Crime Corp Gameplay Reference (Public-Source Baseline)

## Purpose

This document records what public descriptions say about Crime Corp so development can stop inventing unrelated gameplay. It is a research baseline, not a claim that every listed feature is present or functional in the archived v0.9.1 build.

## Evidence quality

The available public descriptions are store/catalog copy and third-party summaries. They describe the game's intended feature set, but they are not a substitute for direct observation of v0.9.1. Each feature must be verified against the installed build before implementation.

## Publicly described game identity

The sources consistently describe Crime Corp by Shori Games as a 3D mobile action game with a city setting, a player-controlled character, gang/crew management, mission activities, progression, and management of an expanding criminal-themed organization.

## Feature groups to verify in v0.9.1

| Feature group | What public descriptions support | Verification needed |
| --- | --- | --- |
| City exploration | A city environment with missions and activities | Confirm camera, movement, map boundaries, districts, and whether the city is freely explorable |
| Mission framework | Structured jobs/orders and larger multi-stage activities | Record mission selection, objectives, completion, rewards, and replay behavior without inferring undocumented rules |
| Crew management | Recruiting and upgrading specialist crew members | Confirm roster structure, member attributes, upgrade flow, and persistence |
| Organization/business management | Operating and upgrading businesses, producing in-game goods, and defending owned properties | Confirm business types, timers, inputs/outputs, upgrade paths, and offline behavior |
| Player identity and customization | Character appearance and clothing customization | Confirm available slots, unlock rules, and saved appearance |
| Property/progression | A home/base or mansion progression fantasy and broader wealth progression | Confirm whether property is a playable hub, upgrade screen, or progression reward |
| Multiplayer/social layer | Public descriptions mention interactions involving other players | Determine which features are genuinely network-dependent and whether any solo/local mode exists |
| Driving and traversal | Public descriptions mention vehicles and city travel | Confirm vehicle availability, handling, mission relevance, and whether driving is essential to progression |

## Development rules derived from this research

1. Do not add a generic third-person prototype or invented mission loop.
2. Do not create game-specific item IDs, currencies, mission names, character roles, prices, timers, or progression curves until they are observed in v0.9.1 or otherwise reliably documented.
3. Keep the current backend as infrastructure only. Its generic profile, progression, inventory, and economy services are not proof that the original game uses those exact data models.
4. Build a version 0.9.1 observation sheet before implementing gameplay: screen/flow, player action, visible state change, persistence, and network requirement.
5. Separate confirmed observations, public-source claims, and unknowns in all future research.
6. Prioritize restoring the original game's overall structure and feel. Any replacement implementation must be based on verified observations, not on generic genre conventions.

## Sources

- Skich, Crime Corp by Shori Games: https://skich.app/games/crime-corporation
- TapTap, Crime Corp listing: https://www.taptap.io/app/33641434
- AFK Mobi, Crime Corp overview: https://afkmobi.com/game/crime-corp
- Softonic, Crime Corp v0.9.1 listing: https://crime-corp.en.softonic.com/android
- APKPure version history, including v0.9.1: https://apkpure.net/crime-corp/com.shorigames.crimecorp/versions

## Current conclusion

The public-source baseline gives us a grounded set of feature groups to investigate, but it does not yet justify implementing any one of them. The next meaningful step is a structured observation of the actual v0.9.1 app and its startup/gameplay flow. Until that evidence exists, do not advance to another gameplay milestone.
