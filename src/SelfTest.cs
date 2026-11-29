using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using Newtonsoft.Json.Linq;
using Vintagestory.API.Common;
using Vintagestory.API.Config;
using Vintagestory.API.Server;

namespace RealisticHumans
{
    /// <summary>
    /// Checks the mod against the live game and Player Model Lib on a real server. Enabled by "SelfTestOnStart" in
    /// ModConfig/realistichumans.json (CI writes it). Writes ModData/realistichumans/selftest.txt with one PASS/FAIL
    /// line per check, ending with a DONE line. CI fails the build on any FAIL or a missing DONE.
    /// Client-only things (textures, sounds, rendering) can't be checked here; tools/validate_assets.py checks the
    /// texture and sound paths against the game files instead.
    /// </summary>
    public class SelfTest
    {
        private const string ConfigPath = "realistichumans:config/customplayermodels/realistichumans.json";
        private static readonly string[] Models = { "male", "female" };
        private static readonly string[] KeyElements =
        {
            "LowerTorso", "UpperTorso", "UpperArmR", "LowerArmR", "UpperArmL", "LowerArmL", "Neck", "Head",
            "UpperFootL", "LowerFootL", "UpperFootR", "LowerFootR"
        };

        private readonly ICoreServerAPI sapi;
        private readonly ILogger log;
        private readonly List<string> lines = new List<string>();
        private int passed, failed;
        private bool finished;

        public SelfTest(ICoreServerAPI sapi, ILogger log)
        {
            this.sapi = sapi;
            this.log = log;
        }

        public void Schedule()
        {
            sapi.Event.ServerRunPhase(EnumServerRunPhase.RunGame, () =>
            {
                Guard("self-test", Run);
                Finish();
            });
        }

        private void Run()
        {
            IAsset cfgAsset = sapi.Assets.TryGet(new AssetLocation(ConfigPath));
            Check("model config exists", cfgAsset != null, ConfigPath + " not found");
            if (cfgAsset == null) return;

            JObject config = JObject.Parse(cfgAsset.ToText());
            foreach (string model in Models)
            {
                Check($"config has '{model}'", config[model] is JObject, "missing");
            }

            Shape vanilla = LoadShape("game:shapes/entity/humanoid/seraph-faceless.json");
            Check("vanilla seraph shape loads", vanilla != null, "game:shapes/entity/humanoid/seraph-faceless.json");

            object pml = FindPmlSystem();
            Check("Player Model Lib is loaded", pml != null, "PlayerModelLib.CustomModelsSystem not found");
            IDictionary pmlModels = pml?.GetType().GetProperty("CustomModels")?.GetValue(pml) as IDictionary;
            if (pml != null) Check("Player Model Lib model list readable", pmlModels != null, "no CustomModels property");

            foreach (string model in Models)
            {
                if (config[model] is not JObject m) continue;
                Guard($"{model}: shape", () => CheckShape(model, m, vanilla));
                Guard($"{model}: skin parts", () => CheckSkinParts(model, m));
                Guard($"{model}: sizes", () => CheckSizes(model, m));
                if (pmlModels != null) Guard($"{model}: Player Model Lib", () => CheckPml(model, m, pmlModels));
            }
        }

        private void CheckShape(string model, JObject m, Shape vanilla)
        {
            string path = (string)m["ShapePath"];
            Shape shape = LoadShape(ShapeAsset(path));
            Check($"{model}: shape loads", shape != null, path);
            if (shape == null) return;

            HashSet<string> names = new HashSet<string>(AllElements(shape.Elements).Select(e => e.Name));
            string[] missingKey = KeyElements.Where(k => !names.Contains(k)).ToArray();
            Check($"{model}: has the 12 key elements", missingKey.Length == 0, "missing " + string.Join(", ", missingKey));

            if (vanilla != null)
            {
                // Same element names as the seraph: animations, held items, attachment points and clothing all
                // look elements up by name.
                string[] missing = AllElements(vanilla.Elements).Select(e => e.Name).Where(n => !names.Contains(n)).ToArray();
                Check($"{model}: keeps every seraph element", missing.Length == 0, "missing " + string.Join(", ", missing));
                int vAttach = AllElements(vanilla.Elements).Sum(e => e.AttachmentPoints?.Length ?? 0);
                int attach = AllElements(shape.Elements).Sum(e => e.AttachmentPoints?.Length ?? 0);
                Check($"{model}: keeps every attachment point", attach == vAttach, $"{attach} of {vAttach}");
            }

            Check($"{model}: shape has a 'seraph' texture", shape.Textures != null && shape.Textures.ContainsKey("seraph"),
                "textures: " + string.Join(", ", shape.Textures?.Keys ?? (IEnumerable<string>)new string[0]));

            ShapeElement head = AllElements(shape.Elements).FirstOrDefault(e => e.Name == "Head");
            ShapeElement vhead = vanilla == null ? null : AllElements(vanilla.Elements).FirstOrDefault(e => e.Name == "Head");
            if (head != null && vhead != null)
            {
                double[] size = { head.To[0] - head.From[0], head.To[1] - head.From[1], head.To[2] - head.From[2] };
                double[] vsize = { vhead.To[0] - vhead.From[0], vhead.To[1] - vhead.From[1], vhead.To[2] - vhead.From[2] };
                bool same = size.Zip(vsize, (a, b) => Math.Abs(a - b) < 0.01).All(x => x);
                Check($"{model}: head keeps the vanilla size (hair and faces fit)", same,
                    $"{size[0]:0.##}x{size[1]:0.##}x{size[2]:0.##} vs {vsize[0]:0.##}x{vsize[1]:0.##}x{vsize[2]:0.##}");
            }

            double lowest = LowestPoint(shape);
            Check($"{model}: feet on the ground", Math.Abs(lowest) < 0.5, $"lowest point at y={lowest:0.###}");
        }

        private void CheckSkinParts(string model, JObject m)
        {
            JArray parts = m["SkinnableParts"] as JArray;
            Check($"{model}: has skin parts", parts != null && parts.Count > 0, "none");
            if (parts == null) return;

            string[] wanted = { "baseskin", "eyecolor", "underwear", "hairbase", "haircolor", "facialexpression" };
            HashSet<string> codes = new HashSet<string>(parts.Select(p => (string)p["code"]));
            string[] missing = wanted.Where(c => !codes.Contains(c)).ToArray();
            Check($"{model}: has the usual skin parts", missing.Length == 0, "missing " + string.Join(", ", missing));

            int shapesChecked = 0;
            List<string> missingShapes = new List<string>();
            foreach (JObject part in parts.OfType<JObject>())
            {
                if (!string.Equals((string)part["type"], "shape", StringComparison.OrdinalIgnoreCase)) continue;
                string template = (string)part["shapeTemplate"]?["base"];
                foreach (JObject variant in (part["variants"] as JArray ?? new JArray()).OfType<JObject>())
                {
                    string code = (string)variant["code"];
                    string path = (string)variant["shape"]?["base"] ?? template?.Replace("{code}", code);
                    if (path == null) continue;
                    shapesChecked++;
                    if (!sapi.Assets.Exists(ShapeAsset(path))) missingShapes.Add($"{part["code"]}/{code} -> {path}");
                }
            }
            Check($"{model}: every skin part shape exists ({shapesChecked})", missingShapes.Count == 0 && shapesChecked > 0,
                missingShapes.Count == 0 ? "no shape parts found" : string.Join("; ", missingShapes.Take(10)));

            // Player Model Lib lays the skin over each part's own texture pixel for pixel, so every part the skin
            // targets must use our full-size skin texture, not the vanilla 64x152 one.
            List<string> wrongTex = new List<string>();
            foreach (string target in new[] { "nose", "ears" })
            {
                JObject part = parts.OfType<JObject>().FirstOrDefault(p => (string)p["code"] == target);
                string template = (string)part?["shapeTemplate"]?["base"];
                foreach (JObject variant in (part?["variants"] as JArray ?? new JArray()).OfType<JObject>())
                {
                    Shape s = LoadShape(ShapeAsset(template.Replace("{code}", (string)variant["code"])));
                    if (s?.Textures == null || !s.Textures.TryGetValue("seraph", out AssetLocation tex)) continue;
                    if (tex.Domain != RealisticHumansModSystem.ModId) wrongTex.Add($"{target}/{variant["code"]} uses {tex}");
                }
            }
            Check($"{model}: nose and ears use our skin texture", wrongTex.Count == 0, string.Join("; ", wrongTex));

            JObject baseskin = parts.OfType<JObject>().FirstOrDefault(p => (string)p["code"] == "baseskin");
            JArray targets = baseskin?["targetSkinParts"] as JArray;
            bool targetsOk = targets != null && targets.Select(t => (string)t).Contains("base")
                && targets.Select(t => (string)t).All(t => t == "base" || codes.Contains(t));
            Check($"{model}: skin colour reaches the body, nose and ears", targetsOk,
                targets == null ? "no targetSkinParts" : string.Join(", ", targets));
        }

        private void CheckSizes(string model, JObject m)
        {
            // Player Model Lib multiplies EyeHeight and CollisionBox by ModelSizeFactor (and the size slider),
            // so check what the player actually gets in the world at the default size.
            double msf = (double?)m["ModelSizeFactor"] ?? 1;
            double eye = ((double?)m["EyeHeight"] ?? 0) * msf;
            JArray box = m["CollisionBox"] as JArray;
            double boxW = box != null && box.Count == 2 ? (double)box[0] * msf : 0;
            double boxH = box != null && box.Count == 2 ? (double)box[1] * msf : 0;
            Check($"{model}: model size factor sensible", msf > 0.7 && msf < 0.95, msf.ToString("0.###"));
            Check($"{model}: eye height in the world sensible (1.5-1.8 m)", eye > 1.5 && eye < 1.8, eye.ToString("0.###"));
            Check($"{model}: collision box in the world sensible", boxH > 1.65 && boxH < 1.95 && boxW > 0.5 && boxW < 0.7,
                $"{boxW:0.###} x {boxH:0.###}");
            Check($"{model}: eyes below the top of the collision box", eye < boxH, $"eye {eye:0.##} vs box height {boxH:0.##}");
        }

        private void CheckPml(string model, JObject m, IDictionary pmlModels)
        {
            string code = RealisticHumansModSystem.ModId + ":" + model;
            object data = pmlModels.Contains(code) ? pmlModels[code] : null;
            Check($"{model}: registered with Player Model Lib as {code}", data != null,
                "registered: " + string.Join(", ", pmlModels.Keys.Cast<object>()));
            if (data == null) return;

            Type t = data.GetType();
            IDictionary parts = t.GetProperty("SkinParts")?.GetValue(data) as IDictionary;
            int expected = (m["SkinnableParts"] as JArray)?.Count ?? -1;
            Check($"{model}: Player Model Lib loaded all {expected} skin parts", parts != null && parts.Count == expected,
                parts == null ? "no SkinParts" : $"{parts.Count} loaded");

            object group = t.GetProperty("Group")?.GetValue(data);
            Check($"{model}: in the Realistic Humans group", (group as string) == RealisticHumansModSystem.ModId, $"group '{group}'");

            object enabled = t.GetProperty("Enabled")?.GetValue(data);
            Check($"{model}: enabled in character creation", enabled is bool b && b, $"Enabled = {enabled}");

            object baseShape = t.GetProperty("BaseShapeCode")?.GetValue(data);
            Check($"{model}: clothes adjust to the body (BaseShapeCode)", (baseShape as string) == "playermodellib:seraph", $"'{baseShape}'");

            if (t.GetProperty("ElementSizes")?.GetValue(data) is IDictionary sizes)
            {
                string[] missing = KeyElements.Where(k => !sizes.Contains(k)).ToArray();
                Check($"{model}: Player Model Lib measured the key elements", missing.Length == 0,
                    $"{sizes.Count} measured, missing {string.Join(", ", missing)}");
            }

            // PML copies every animation of its default (seraph) model that ours lacks. On a dedicated server the
            // default model may carry none (they are only needed for rendering), so compare with it.
            if (t.GetProperty("Shape")?.GetValue(data) is Shape s)
            {
                int anims = s.Animations?.Length ?? 0;
                int seraphAnims = -1;
                foreach (DictionaryEntry entry in pmlModels)
                {
                    if (!entry.Key.ToString().EndsWith("seraph")) continue;
                    if (entry.Value?.GetType().GetProperty("Shape")?.GetValue(entry.Value) is Shape ds)
                        seraphAnims = ds.AnimationsByCrc32?.Count ?? ds.Animations?.Length ?? 0;
                }
                Check($"{model}: has every seraph animation Player Model Lib has here ({anims} of {seraphAnims})",
                    seraphAnims >= 0 && anims >= seraphAnims, $"{anims} animations, seraph model has {seraphAnims}");
            }
        }

        // ---------------- helpers ----------------

        private object FindPmlSystem()
        {
            foreach (ModSystem sys in sapi.ModLoader.Systems)
            {
                if (sys.GetType().FullName == "PlayerModelLib.CustomModelsSystem") return sys;
            }
            return null;
        }

        private static AssetLocation ShapeAsset(string path)
        {
            AssetLocation loc = new AssetLocation(path);
            return loc.WithPathPrefixOnce("shapes/").WithPathAppendixOnce(".json");
        }

        private Shape LoadShape(string path) => LoadShape(new AssetLocation(path));

        private Shape LoadShape(AssetLocation loc)
        {
            IAsset asset = sapi.Assets.TryGet(loc);
            return asset?.ToObject<Shape>();
        }

        private static IEnumerable<ShapeElement> AllElements(IEnumerable<ShapeElement> elements)
        {
            if (elements == null) yield break;
            foreach (ShapeElement e in elements)
            {
                yield return e;
                foreach (ShapeElement c in AllElements(e.Children)) yield return c;
            }
        }

        /// <summary>Lowest point of the skin boxes in the rest pose (rotations ignored, they are a few degrees).</summary>
        private static double LowestPoint(Shape shape)
        {
            double lowest = double.MaxValue;
            void Walk(IEnumerable<ShapeElement> els, double baseY)
            {
                if (els == null) return;
                foreach (ShapeElement e in els)
                {
                    bool skin = SkinFaces(e).Any(f => f != null && f.Enabled && f.Texture?.TrimStart('#') == "seraph")
                        && e.Name != null && !e.Name.StartsWith("saw") && !e.Name.StartsWith("Shovel") && e.Name != "Knife";
                    if (skin) lowest = Math.Min(lowest, baseY + Math.Min(e.From[1], e.To[1]));
                    Walk(e.Children, baseY + e.From[1]);
                }
            }
            Walk(shape.Elements, 0);
            return lowest;
        }

        /// <summary>Faces of an element: FacesResolved once the shape is resolved, the JSON dictionary before that.</summary>
        private static IEnumerable<ShapeElementFace> SkinFaces(ShapeElement e)
        {
            if (e.FacesResolved != null && e.FacesResolved.Any(f => f != null)) return e.FacesResolved;
#pragma warning disable CS0618 // Faces is what a freshly deserialized shape has
            return e.Faces?.Values ?? Enumerable.Empty<ShapeElementFace>();
#pragma warning restore CS0618
        }

        private void Guard(string what, Action action)
        {
            try { action(); }
            catch (Exception e) { Fail(what, "exception: " + e); }
        }

        private void Check(string name, bool ok, string detail)
        {
            if (ok) Pass(name); else Fail(name, detail);
        }

        private void Pass(string name)
        {
            passed++;
            Add("PASS " + name);
        }

        private void Fail(string name, string detail)
        {
            failed++;
            Add($"FAIL {name}: {detail}");
        }

        private void Add(string line)
        {
            lines.Add(line);
            log.Notification("[selftest] " + line);
        }

        private void Finish()
        {
            if (finished) return;
            finished = true;
            Add($"DONE {passed} passed, {failed} failed (game {GameVersion.OverallVersion})");
            try
            {
                string dir = Path.Combine(GamePaths.DataPath, "ModData", RealisticHumansModSystem.ModId);
                Directory.CreateDirectory(dir);
                File.WriteAllLines(Path.Combine(dir, "selftest.txt"), lines);
            }
            catch (Exception e)
            {
                log.Error("[selftest] could not write selftest.txt: {0}", e);
            }
        }
    }
}
