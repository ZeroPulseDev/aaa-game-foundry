#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/PlayerController.h"
#include "FoundryConsolePlaytest.generated.h"

UCLASS()
class FOUNDRYCONSOLEPLAYTEST_API AFoundryConsolePlayerController : public APlayerController
{
    GENERATED_BODY()
protected:
    void BeginPlay() override;
    void SetupInputComponent() override;
private:
    void ToggleLever();
    TWeakObjectPtr<AActor> Lever;
    FVector Rest = FVector::ZeroVector;
    FVector Travel = FVector::ZeroVector;
    bool bExtended = false;
};

UCLASS()
class FOUNDRYCONSOLEPLAYTEST_API AFoundryConsoleGameMode : public AGameModeBase
{
    GENERATED_BODY()
public:
    AFoundryConsoleGameMode();
};
