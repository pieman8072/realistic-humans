using Vintagestory.API.Common;
using Vintagestory.API.Server;

namespace RealisticHumans
{
    /// <summary>
    /// Realistic Humans is a content mod for Player Model Lib: the models, textures and config live in assets/.
    /// The only code is the self-test, which CI turns on through ModConfig/realistichumans.json.
    /// </summary>
    public class RealisticHumansModSystem : ModSystem
    {
        public const string ModId = "realistichumans";

        public override bool ShouldLoad(EnumAppSide forSide) => true;

        public override void StartServerSide(ICoreServerAPI api)
        {
            RealisticHumansConfig config = null;
            try
            {
                config = api.LoadModConfig<RealisticHumansConfig>(ModId + ".json");
            }
            catch (System.Exception e)
            {
                Mod.Logger.Warning("Could not read ModConfig/{0}.json: {1}", ModId, e.Message);
            }

            if (config?.SelfTestOnStart == true)
            {
                new SelfTest(api, Mod.Logger).Schedule();
            }
        }
    }

    public class RealisticHumansConfig
    {
        /// <summary>Run the self-test after the world loads (used by CI). Off by default.</summary>
        public bool SelfTestOnStart { get; set; } = false;
    }
}
