// Unreal build rules for the Foundry runtime adapter (UNVERIFIED: not built against Unreal Engine in this batch).
using System.IO;
using UnrealBuildTool;

public class FoundryRuntime : ModuleRules
{
	public FoundryRuntime(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		CppStandard = CppStandardVersion.Cpp17;
		PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine" });
		// Shared header-only simulation core (runtime/cpp/include). When the plugin is copied into a project, copy
		// runtime/cpp/include next to it or point FOUNDRY_CPP_INCLUDE at it.
		string Shared = System.Environment.GetEnvironmentVariable("FOUNDRY_CPP_INCLUDE");
		if (string.IsNullOrEmpty(Shared))
		{
			Shared = Path.GetFullPath(Path.Combine(ModuleDirectory, "..", "..", "..", "..", "cpp", "include"));
		}
		PublicIncludePaths.Add(Shared);
	}
}
