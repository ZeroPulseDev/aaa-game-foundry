using UnityEngine;

namespace FoundryNative
{
    public sealed class ConsoleLever : MonoBehaviour
    {
        public Transform lever;
        public Vector3 localTravel;
        public Vector3 rest;
        public bool extended;

        public void Toggle()
        {
            extended = !extended;
            lever.localPosition = rest + (extended ? localTravel : Vector3.zero);
        }

        // The panel also exposes Toggle to qualified input/UI integrations.
        public void OnMouseDown()
        {
            Toggle();
        }
    }
}
