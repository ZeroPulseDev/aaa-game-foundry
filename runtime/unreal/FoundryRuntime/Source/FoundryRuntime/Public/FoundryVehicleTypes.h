// Blueprint-facing mirrors of the Foundry vehicle contracts (aaa-foundry/vehicle/1). UNVERIFIED in Unreal Engine.
// Units: SI (metres, seconds, radians, kilograms). Unreal uses centimetres and degrees: convert at the actor boundary
// (see UFoundryVehicleSimComponent), never inside the simulation core.
#pragma once

#include "CoreMinimal.h"
#include "foundry/contracts.hpp"
#include "FoundryVehicleTypes.generated.h"

USTRUCT(BlueprintType)
struct FOUNDRYRUNTIME_API FFoundryVehicleInput
{
	GENERATED_BODY()
	UPROPERTY(EditAnywhere, BlueprintReadWrite, meta = (ClampMin = "0", ClampMax = "1")) float Throttle = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, meta = (ClampMin = "0", ClampMax = "1")) float Brake = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, meta = (ClampMin = "-1", ClampMax = "1")) float Steer = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) bool bHandbrake = false;

	foundry::VehicleInput ToCore() const { return {Throttle, Brake, Steer, bHandbrake}; }
};

USTRUCT(BlueprintType)
struct FOUNDRYRUNTIME_API FFoundryVehicleState
{
	GENERATED_BODY()
	// double precision is kept so the Unreal state serialises identically to the Python / JS / C++ references.
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double X = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Y = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Yaw = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Vx = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Vy = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double YawRate = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Steer = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) int32 Gear = 1;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double T = 0;
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly) double Odometer = 0;

	static FFoundryVehicleState FromCore(const foundry::VehicleState& S)
	{
		FFoundryVehicleState O;
		O.X = S.x; O.Y = S.y; O.Yaw = S.yaw; O.Vx = S.vx; O.Vy = S.vy; O.YawRate = S.yaw_rate; O.Steer = S.steer; O.Gear = S.gear; O.T = S.t; O.Odometer = S.odometer;
		return O;
	}
	foundry::VehicleState ToCore() const
	{
		foundry::VehicleState S;
		S.x = X; S.y = Y; S.yaw = Yaw; S.vx = Vx; S.vy = Vy; S.yaw_rate = YawRate; S.steer = Steer; S.gear = Gear; S.t = T; S.odometer = Odometer;
		return S;
	}
};

USTRUCT(BlueprintType)
struct FOUNDRYRUNTIME_API FFoundryVehicleParams
{
	GENERATED_BODY()
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double MassKg = 1400.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double WheelbaseM = 2.6;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double CgToFrontM = 1.15;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double YawInertiaKgm2 = 2200.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double MaxSteerDeg = 32.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double CorneringStiffnessFront = 80000.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double CorneringStiffnessRear = 90000.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double Mu = 1.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double MaxTorqueNm = 400.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) double MaxPowerKw = 220.0;
	UPROPERTY(EditAnywhere, BlueprintReadWrite) TArray<double> GearRatios = {3.5, 2.3, 1.6, 1.25, 1.0, 0.82};
	UPROPERTY(EditAnywhere, BlueprintReadWrite) FString Drive = TEXT("rwd");

	foundry::VehicleParams ToCore() const
	{
		foundry::VehicleParams P;  // remaining fields keep the shared defaults
		P.mass_kg = MassKg; P.wheelbase_m = WheelbaseM; P.cg_to_front_m = CgToFrontM; P.yaw_inertia_kgm2 = YawInertiaKgm2;
		P.max_steer_deg = MaxSteerDeg; P.cornering_stiffness_front = CorneringStiffnessFront; P.cornering_stiffness_rear = CorneringStiffnessRear;
		P.mu = Mu; P.max_torque_nm = MaxTorqueNm; P.max_power_kw = MaxPowerKw;
		P.gear_ratios.assign(GearRatios.GetData(), GearRatios.GetData() + GearRatios.Num());
		P.drive = TCHAR_TO_UTF8(*Drive);
		return P;
	}
};
