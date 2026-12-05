// UNVERIFIED in Unreal Engine: written against the UE5 component API, not compiled in this batch.
#include "FoundryVehicleSimComponent.h"

#include "GameFramework/Actor.h"
#include "foundry/vehicle_dynamics.hpp"

UFoundryVehicleSimComponent::UFoundryVehicleSimComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
}

void UFoundryVehicleSimComponent::ResetState(const FFoundryVehicleState& InState)
{
	State = InState.ToCore();
	Stepper.acc = 0.0;
}

FString UFoundryVehicleSimComponent::SerializeState() const
{
	return UTF8_TO_TCHAR(foundry::serialize_state(State).c_str());
}

bool UFoundryVehicleSimComponent::DeserializeState(const FString& Blob)
{
	const auto R = foundry::deserialize_state(TCHAR_TO_UTF8(*Blob));
	if (!R.ok())
	{
		UE_LOG(LogTemp, Warning, TEXT("Foundry: %s"), UTF8_TO_TCHAR(R.error->message.c_str()));
		return false;
	}
	State = *R.value;
	return true;
}

void UFoundryVehicleSimComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	if (bParamsDirty)
	{
		CoreParams = Params.ToCore();
		Stepper.cfg = {FixedDt, MaxSubsteps};
		bParamsDirty = false;
	}
	const foundry::VehicleInput In = Input.ToCore();
	Stepper.advance(DeltaTime, [&](double Dt) { foundry::vehicle_step(CoreParams, State, In, SurfaceMu, Dt); });
	if (bDriveOwnerTransform && GetOwner())
	{
		// SI metres / radians (x forward, y left, z up) -> Unreal centimetres / degrees (x forward, y right, z up)
		const FVector Location(State.x * 100.0, -State.y * 100.0, GetOwner()->GetActorLocation().Z);
		const FRotator Rotation(0.0, -FMath::RadiansToDegrees(State.yaw), 0.0);
		GetOwner()->SetActorLocationAndRotation(Location, Rotation);
	}
}
