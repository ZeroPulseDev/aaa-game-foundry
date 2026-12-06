#pragma once

// Data declarations for the versioned Foundry graphics JSON contracts. All
// world positions are right-handed, metric Z-up. Colors are linear RGB.
// Compiler and engine acceptance are independent of this mapping.
#include <array>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

namespace foundry::graphics {
using Vec3 = std::array<double, 3>;

struct TextureReference {
  std::string uri, encoding, sha256;
  std::uint32_t width = 0, height = 0, levels = 1;
  std::uint64_t estimated_decoded_bytes = 0;
  std::string source, license;
};

struct Surface {
  std::string id, normal_orientation = "opengl";
  Vec3 base_color{.5, .5, .5}, specular_color{1., 1., 1.}, emissive{},
       attenuation_color{1., 1., 1.}, sheen_color{1., 1., 1.}, subsurface_color{1., 1., 1.};
  double metallic = 0., roughness = .55, ior = 1.5, specular_intensity = 1., normal_strength = 1.;
  double occlusion_strength = 1., emissive_strength = 0., clearcoat = 0., clearcoat_roughness = .1;
  double anisotropy = 0., anisotropy_rotation_rad = 0., transmission = 0., thickness_m = 0.;
  double attenuation_distance_m = 0., sheen = 0., sheen_roughness = .5;
  double subsurface = 0., subsurface_radius_m = .02, wet_response = .6, wet_darkening = .24;
  std::map<std::string, std::string> textures;
};

struct Shadows {
  bool enabled = false;
  std::uint32_t resolution = 512, cascades = 1;
  double bias = -.0003, normal_bias_m = .025;
};

struct Light {
  std::string id, type;
  Vec3 color{1.,1.,1.}, position{0.,0.,8.}, direction{0.,0.,-1.};
  double intensity = 1., temperature_k = 6500., range_m = 20., angle_deg = 35., penumbra = .4;
  Shadows shadow;
};

struct Probe {
  std::string id, asset;
  Vec3 position{};
  double radius_m = 10.;
  std::int32_t priority = 0;
};

struct Lighting {
  std::vector<Light> lights;
  std::vector<Probe> probes;
  std::string environment_texture;
  double environment_intensity = 1., exposure_ev = 0., shadow_distance_m = 30.;
};

struct Weather {
  Vec3 wind_mps{}, sun_direction{}, sky_linear{}, fog_linear{};
  double hour = 12., rain = 0., cloud = .15, wetness = 0., daylight = 1.;
  double visibility_m = 150., environment_intensity = 1.;
};

struct QualityBudgets {
  std::string profile;
  std::uint64_t triangles = 0, draw_calls = 0, instances = 0, texture_bytes = 0;
  std::uint32_t texture_resolution = 0, lights = 0, shadow_lights = 0, shadow_resolution = 0;
  std::uint32_t render_targets = 0, post_effects = 0, chunks = 0;
};
}  // namespace foundry::graphics
