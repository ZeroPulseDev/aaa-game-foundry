using UnrealBuildTool;

public class FoundryConsolePlaytest : ModuleRules
{
    public FoundryConsolePlaytest(ReadOnlyTargetRules target) : base(target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine", "InputCore" });
    }
}
