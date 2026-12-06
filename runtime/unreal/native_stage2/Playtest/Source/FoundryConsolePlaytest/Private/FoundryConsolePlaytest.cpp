#include "FoundryConsolePlaytest.h"

#include "Components/InputComponent.h"
#include "Components/SceneComponent.h"
#include "InputCoreTypes.h"
#include "Kismet/GameplayStatics.h"
#include "Modules/ModuleManager.h"

IMPLEMENT_MODULE(FDefaultModuleImpl, FoundryConsolePlaytest)

AFoundryConsoleGameMode::AFoundryConsoleGameMode()
{
    PlayerControllerClass = AFoundryConsolePlayerController::StaticClass();
    DefaultPawnClass = nullptr;
}

void AFoundryConsolePlayerController::BeginPlay()
{
    Super::BeginPlay();
    TArray<AActor*> Cameras;
    TArray<AActor*> Levers;
    UGameplayStatics::GetAllActorsWithTag(this, FName(TEXT("FoundryFixtureCamera")), Cameras);
    UGameplayStatics::GetAllActorsWithTag(this, FName(TEXT("FoundryFixtureLever")), Levers);
    if (Cameras.Num() == 1)
    {
        bAutoManageActiveCameraTarget = false;
        SetViewTarget(Cameras[0]);
    }
    if (Levers.Num() != 1 || !Levers[0]->GetRootComponent())
    {
        UE_LOG(LogTemp, Error, TEXT("Foundry console playtest expects one tagged lever with a root component."));
        return;
    }
    Lever = Levers[0];
    Rest = Lever->GetRootComponent()->GetRelativeLocation();
    const FString Prefix(TEXT("FoundryTravel:"));
    for (const FName Tag : Lever->Tags)
    {
        const FString Value = Tag.ToString();
        if (Value.StartsWith(Prefix) && Travel.InitFromString(Value.Mid(Prefix.Len())) && !Travel.IsNearlyZero())
        {
            UE_LOG(LogTemp, Display, TEXT("Foundry console ready. Press E to move the lever."));
            return;
        }
    }
    Lever.Reset();
    UE_LOG(LogTemp, Error, TEXT("Foundry console playtest is missing a valid local travel vector."));
}

void AFoundryConsolePlayerController::SetupInputComponent()
{
    Super::SetupInputComponent();
    InputComponent->BindKey(EKeys::E, IE_Pressed, this, &AFoundryConsolePlayerController::ToggleLever);
}

void AFoundryConsolePlayerController::ToggleLever()
{
    if (!Lever.IsValid()) return;
    USceneComponent* Mesh = Lever->GetRootComponent();
    const FVector Destination = Rest + (!bExtended ? Travel : FVector::ZeroVector);
    Mesh->SetRelativeLocation(Destination);
    if (Mesh->GetRelativeLocation().Equals(Destination, 0.1))
    {
        bExtended = !bExtended;
        UE_LOG(LogTemp, Display, TEXT("Foundry lever %s."), bExtended ? TEXT("extended") : TEXT("restored"));
    }
    else
    {
        UE_LOG(LogTemp, Error, TEXT("Foundry lever did not reach the requested stop."));
    }
}
