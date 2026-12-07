using System;

namespace FoundryNative.Gameplay
{
    // Individual mechanism state from aaa-foundry/gameplay-checkpoint/1.
    // Commit the proposal after a project-scoped Physics query qualifies the move.
    [Serializable]
    public sealed class MechanismState
    {
        public float progress;
        public int target;
        public bool active;
        public bool spent;
        public int hp;

        public float Propose(float travelLengthMetres, float speedMetresPerSecond, float seconds)
        {
            if (travelLengthMetres <= 0 || speedMetresPerSecond <= 0 || seconds <= 0 || (target != 0 && target != 1))
                return progress;
            float remaining = target - progress;
            float step = Math.Min(Math.Abs(remaining), speedMetresPerSecond * seconds / travelLengthMetres);
            float next = progress + (remaining < 0 ? -step : step);
            return Math.Max(0f, Math.Min(1f, next));
        }
    }
}
