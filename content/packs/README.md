# Offline content packs

Place each immutable content pack in its own directory under this folder:

```text
content/packs/
  crime-corp-core/
    manifest.json
    data/
      missions.json
      items.json
    images/
      district-map.png
```

The server exposes the pack catalog, a versioned manifest, and only the assets
listed in that manifest:

- `GET /api/v1/content/catalog`
- `GET /api/v1/content/packs/{pack_id}/manifest`
- `GET /api/v1/content/packs/{pack_id}/versions/{version}/assets/{asset_path}`

Each manifest asset entry contains a normalized relative path, SHA-256 digest,
byte size, and MIME type. The server verifies size and digest before returning
an asset. Unlisted files are never served. Asset responses include an ETag,
`X-Content-SHA256`, and immutable cache headers.

## Build a manifest

1. Copy the content files into a new pack directory.
2. Generate its manifest:

```bash
python tools/build_content_manifest.py \
  --pack-dir content/packs/crime-corp-core \
  --pack-id crime-corp-core \
  --version 1.0.0 \
  --title "Crime Corp Core"
```

3. Commit the pack directory and restart the local backend.

The generator excludes `manifest.json`, rejects symlinks and oversized assets,
and writes a sorted SHA-256 inventory. Each individual asset is limited to
32 MiB and each pack to 2,048 assets.

## Unity client

Attach `CrimeCorpApiClient` and `OfflineContentLoader` to a GameObject, then
assign the API client reference in the Inspector.

Call `SyncPack(packId, callback)` while the local backend is running. The
loader downloads missing or changed assets, verifies their SHA-256 and size,
and atomically stores them under Unity's `Application.persistentDataPath`.

On later launches, call `LoadCachedPack(packId, version, callback)` to validate
the local copy without contacting the backend. Use
`OfflineContentLoader.GetCachedAssetPath(result, assetPath)` to obtain a
verified file path for a game system to load.

This system supplies verified content delivery and local caching. It does not
contain the original Crime Corp art, maps, missions, audio, or other proprietary
game assets. Those content files must be available in the pack directory before
they can be delivered to a client.
