# Realistic Humans: notes for Claude sessions

Follows the project's `claude/mod-workflow.md`. Mod id `realistichumans`, repo `pieman8072/realistic-humans` (private).
A content mod for **Player Model Lib** (PML, `Drathonix/vsmod_PlayerModelLib`, modid `playermodellib`, needs
`jsonpatcheslib` + `overhaullib`). The only C# is the self-test.

## Layout
- `assets/realistichumans/` is **generated** by `tools/gen_assets.py` (shapes, skin + underwear textures, PML config,
  lang, icons). Edit the generator and re-run it; CI fails if the committed assets differ from a fresh run.
  - Run: `python3 tools/gen_assets.py . <vanilla_dir>`. `<vanilla_dir>` needs `shapes/entity/humanoid/seraph-faceless.json`
    (or `shapes/seraph-faceless.json`), `entities/humanoid/player.json` (or `entities/player.json`) and the vanilla
    `seraphskinparts/nose` and `/ears` shapes (all in the server archive; the **client** archive has textures and
    sounds, which only the validator uses). The branch `ci-inspect-results` holds a copy extracted from 1.22.7 for sessions that
    can't reach the game CDN: `git clone -q --depth 1 -b ci-inspect-results https://github.com/pieman8072/realistic-humans /tmp/vanilla`.
- `config/customplayermodels/realistichumans.json`: models `male`, `female` → PML codes `realistichumans:male/female`,
  group `realistichumans`, `BaseShapeCode: playermodellib:seraph` (PML reshapes clothes/armour to our key elements).
- `tools/render_preview.py`, `tools/preview_sheet.py`: software renderer (front/¾/side/back). CI pushes previews to
  `ci-results-<branch>/previews/`. `modicon.png` and `docs/*.png` come from `preview_sheet.py` (not checked by CI).
- `src/SelfTest.cs`: on a CI server with `ModConfig/realistichumans.json` `{"SelfTestOnStart": true}`: config parses,
  shapes keep every seraph element/attachment point and the vanilla head size, every skin-part shape exists, PML
  registered both models with all skin parts, group, BaseShapeCode, measured key elements, animations added.

## Body design (why it is built this way)
- `reshape()` scales each element about its joint; children follow (`child local coords × parent scale`). Names,
  hierarchy and attachment points are unchanged, so animations/held items/clothes keep working.
- **Head stays vanilla size** (5.5×5×5) so vanilla hair/beards/noses/ears and PML faces fit without copies. Body is
  enlarged around it and `ModelSizeFactor` (~0.82 m / ~0.79 f) brings the height to 1.84 m / 1.72 m → ~7.4 heads.
  Narrowing the head would mean shipping rescaled copies of ~200 vanilla skin-part shapes plus PML's GPL faces.
- Texture keeps the **vanilla UV layout** (32×76 units) at 8 px/unit (256×608): vanilla nose/ear shapes sample the
  skin texture at fixed UVs, so they get the right skin. The vanilla top-corner swatches are copied over.
- Thigh tops are hidden ~3.9 units inside the hips: underwear leg openings are measured from the visible part.
- Female: proportions + shading only, no extra chest element (clothes would clip through it).
- **PML blends texture parts pixel for pixel, never resized** (`TextureOverlayBlendingUtils.Blend`), in `priority`
  order (baseskin 0, underwear 1). So every shape a texture part targets must carry a 256x608 texture for that code:
  the nose/ear variants are our own copies of the vanilla shapes (`shapes/.../realistichumans/nose|ears/`) with our
  skin as their texture; the vanilla ones (64x152) came out black. The validator checks target sizes.
- **PML multiplies `EyeHeight` and `CollisionBox` by `ModelSizeFactor`** (and the size slider) before using them, so
  the config holds world values divided by the factor (eye 2.06 × 0.82 = 1.69 m). The self-test checks world values.
- `baseskin` targets `base`, `nose`, `ears`; all non-ours paths carry `game:` / `playermodellib:` (PML resolves
  undomained paths to `game`). Lang: PML reads `game:skinpart-<part>-<variant>`, `<domain>:playermodel-<code>`,
  `<domain>:modeldesc-<code>`, `game:playermodelgroup-<group>`.

## Build & test
- `dotnet build RealisticHumans.csproj -c Release` with `VINTAGE_STORY` set → `bin/Release/realistichumans_<ver>.zip`.
- CI downloads the server (cached) and the client textures/sounds/lang (cached, for the validator), loads
  `playermodellib,jsonpatcheslib,overhaullib` from the Mod DB plus Vintage Doctor, and pushes results to
  `ci-results-<branch>`: `git clone -q --depth 1 -b ci-results-main https://github.com/pieman8072/realistic-humans /tmp/cires`.
- Release: `gh workflow run build.yml -R pieman8072/realistic-humans --ref main -f release=true`, then
  `gh run watch <id> --interval 60 --exit-status`, then `gh api repos/pieman8072/realistic-humans/releases/tags/v<ver>`.

## Rules
- Bump `version` in **modinfo.json and the csproj**, and add the CHANGELOG section (player-facing), in the same commit.
- Wait on CI only with `gh run watch <id> --interval 60 --exit-status`; never poll in a loop.
- No extra keys in modinfo.json.

## Not checked in CI (needs the game client)
Rendering, character-creation GUI, how PML adjusts clothes/armour to these bodies, first-person arms, eye height feel.
