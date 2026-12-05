// Fixed-step vehicle simulation component wrapping foundry::vehicle_step. UNVERIFIED in Unreal Engine.
#pragma once

#include "Components/ActorComponent.h"
#include "CoreMinimal.h"
#include "FoundryVehicleTypes.h"
#include "foundry/contracts.hpp"
#include "FoundryVehicleSimComponent.generated.h"

UCLASS(ClassGroup = (Foundry), meta = (BlueprintSpawnableComponent))
class FOUNDRYRUNTIME_API UFoundryVehicleSimComponent : public UActorComponent
{
	GENERATED_BODY()
public:
	UFoundryVehicleSimComponent();

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Foundry") FFoundryVehicleParams Params;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Foundry") double FixedDt = 1.0 / 120.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Foundry") int32 MaxSubsteps = 8;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Foundry") double SurfaceMu = 1.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Foundry") bool bDriveOwnerTransform = true;

	UFUNCTION(BlueprintCallable, Category = "Foundry") void SetInput(const FFoundryVehicleInput& InInput) { Input = InInput; }
	UFUNCTION(BlueprintCallable, Category = "Foundry") FFoundryVehicleState GetState() const { return FFoundryVehicleState::FromCore(State); }
	UFUNCTION(BlueprintCallable, Category = "Foundry") void ResetState(const FFoundryVehicleState& InState);
	UFUNCTION(BlueprintCallable, Category = "Foundry") FString SerializeState() const;
	UFUNCTION(BlueprintCallable, Category = "Foundry") bool DeserializeState(const FString& Blob);

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:
	foundry::VehicleState State;
	foundry::VehicleParams CoreParams;
	foundry::FixedStepper Stepper;
	FFoundryVehicleInput Input;
	bool bParamsDirty = true;
};
