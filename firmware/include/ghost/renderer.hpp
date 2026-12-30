#pragma once

#include <array>
#include <stdint.h>

#include "ghost/animation.hpp"
#include "ghost/sprite_atlas.hpp"

namespace ghost {

using Framebuffer = std::array<uint8_t, kFramebufferSize>;

struct DirtyTiles {
  uint8_t x;
  uint8_t y;
  uint8_t width;
  uint8_t height;
};

class Renderer {
 public:
  void render(const Pose& pose, Framebuffer& target) const;
  static bool findDirtyTiles(const Framebuffer& previous,
                             const Framebuffer& current,
                             DirtyTiles& dirty);

 private:
  static void setPhysicalPixel(Framebuffer& target, int x, int y, bool on);
  static void drawLogicalPixel(Framebuffer& target, int x, int y, int bob,
                               char value);
  static void drawFacePixel(Framebuffer& target, int x, int y, int bob,
                            char value);
};

}  // namespace ghost
