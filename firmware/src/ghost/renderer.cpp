#include "ghost/renderer.hpp"

#include <algorithm>

namespace ghost {
namespace {

constexpr uint8_t kBayer4x4[4][4] = {
    {0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
constexpr int kScale = 2;
constexpr int kMouthX = 5;
constexpr int kMouthY = 8;
constexpr int kEyeY = 2;

int expressionIndex(Expression expression) {
  const int index = static_cast<int>(expression);
  const int count = static_cast<int>(Expression::Count);
  return index >= 0 && index < count ? index : 0;
}

bool supportsGaze(Expression expression) {
  return expression == Expression::Smile || expression == Expression::Neutral;
}

bool supportsBlink(Expression expression) {
  return expression != Expression::Sleeping && expression != Expression::Crying;
}

void putPhysicalPixel(Framebuffer& target, int x, int y, bool on) {
  if (x < 0 || x >= kDisplayWidth || y < 0 || y >= kDisplayHeight) return;
  const int index = y * (kDisplayWidth / 8) + x / 8;
  const uint8_t mask = static_cast<uint8_t>(1U << (x & 7));
  if (on) {
    target[index] |= mask;
  } else {
    target[index] &= static_cast<uint8_t>(~mask);
  }
}

void drawPatchValue(Framebuffer& target, int x, int y, int bob, char value) {
  if (value == '.') return;

  const int originX = kSpriteX + x * kScale;
  const int originY = kSpriteY + (y + bob) * kScale;
  for (int dy = 0; dy < kScale; ++dy) {
    for (int dx = 0; dx < kScale; ++dx) {
      bool on = value == '#' || value == 'b';
      if (value == 'b' && dx == 0 && dy == 0) on = false;
      putPhysicalPixel(target, originX + dx, originY + dy, on);
    }
  }
}

}  // namespace

void Renderer::render(const Pose& pose, Framebuffer& target) const {
  target.fill(0);

  for (int y = 0; y < kBodyHeight; ++y) {
    for (int x = 0; x < kBodyWidth; ++x) {
      drawLogicalPixel(target, x, y, pose.bob, kBodySprite[y][x]);
    }
  }

  const int fromIndex = expressionIndex(pose.from);
  const int toIndex = expressionIndex(pose.to);
  for (int y = 0; y < kFaceHeight; ++y) {
    for (int x = 0; x < kFaceWidth; ++x) {
      const uint8_t reveal = pose.transitionStep >= 4
                                 ? 16
                                 : static_cast<uint8_t>(pose.transitionStep * 4);
      const char value = kBayer4x4[y & 3][x & 3] < reveal
                             ? kFaceSprites[toIndex][y][x]
                             : kFaceSprites[fromIndex][y][x];
      drawFacePixel(target, kFaceX + x, kFaceY + y, pose.bob, value);
    }
  }

  const Expression expression =
      pose.transitionStep >= 2 ? pose.to : pose.from;
  if (pose.blinking && supportsBlink(expression)) {
    for (int y = 1; y <= 4; ++y) {
      for (int x = 1; x <= 4; ++x) {
        drawPatchValue(target, kFaceX + x, kFaceY + y, pose.bob, '#');
      }
      for (int x = 7; x <= 10; ++x) {
        drawPatchValue(target, kFaceX + x, kFaceY + y, pose.bob, '#');
      }
    }
    for (int x = 2; x <= 4; ++x) {
      drawPatchValue(target, kFaceX + x, kFaceY + kEyeY, pose.bob, 'X');
    }
    for (int x = 8; x <= 10; ++x) {
      drawPatchValue(target, kFaceX + x, kFaceY + kEyeY, pose.bob, 'X');
    }
  } else if (supportsGaze(expression) && pose.gaze != Gaze::Center) {
    const int shift = static_cast<int>(pose.gaze);
    for (int y = 1; y <= 4; ++y) {
      for (int x = 1; x <= 4; ++x) {
        if (kFaceSprites[toIndex][y][x] == 'X') {
          drawPatchValue(target, kFaceX + x, kFaceY + y, pose.bob, '#');
          drawPatchValue(target, kFaceX + x + shift, kFaceY + y, pose.bob,
                         'X');
        }
      }
      for (int x = 7; x <= 10; ++x) {
        if (kFaceSprites[toIndex][y][x] == 'X') {
          drawPatchValue(target, kFaceX + x, kFaceY + y, pose.bob, '#');
          drawPatchValue(target, kFaceX + x + shift, kFaceY + y, pose.bob,
                         'X');
        }
      }
    }
  }

  if (pose.speaking) {
    for (int y = 0; y < 6; ++y) {
      for (int x = 0; x < 8; ++x) {
        drawPatchValue(target, kMouthX + x, kMouthY + y, pose.bob, '#');
      }
    }
    const int mouthIndex = std::min(4, static_cast<int>(pose.mouth));
    for (int y = 0; y < 6; ++y) {
      for (int x = 0; x < 8; ++x) {
        const char value = kMouthSprites[mouthIndex][y][x];
        if (value != '.') {
          drawPatchValue(target, kMouthX + x, kMouthY + y, pose.bob, value);
        }
      }
    }
  }
}

bool Renderer::findDirtyTiles(const Framebuffer& previous,
                              const Framebuffer& current,
                              DirtyTiles& dirty) {
  int minX = kDisplayWidth;
  int minY = kDisplayHeight;
  int maxX = -1;
  int maxY = -1;

  for (int y = 0; y < kDisplayHeight; ++y) {
    for (int x = 0; x < kDisplayWidth; ++x) {
      const int index = y * (kDisplayWidth / 8) + x / 8;
      const uint8_t mask = static_cast<uint8_t>(1U << (x & 7));
      if ((previous[index] & mask) != (current[index] & mask)) {
        minX = std::min(minX, x);
        minY = std::min(minY, y);
        maxX = std::max(maxX, x);
        maxY = std::max(maxY, y);
      }
    }
  }

  if (maxX < minX || maxY < minY) return false;

  const int left = minX / 8;
  const int top = minY / 8;
  const int right = maxX / 8;
  const int bottom = maxY / 8;
  dirty = {static_cast<uint8_t>(left), static_cast<uint8_t>(top),
           static_cast<uint8_t>(right - left + 1),
           static_cast<uint8_t>(bottom - top + 1)};
  return true;
}

void Renderer::setPhysicalPixel(Framebuffer& target, int x, int y, bool on) {
  putPhysicalPixel(target, x, y, on);
}

void Renderer::drawLogicalPixel(Framebuffer& target, int x, int y, int bob,
                                char value) {
  if (value == '.') return;
  const int originX = kSpriteX + x * kScale;
  const int originY = kSpriteY + (y + bob) * kScale;
  for (int dy = 0; dy < kScale; ++dy) {
    for (int dx = 0; dx < kScale; ++dx) {
      bool on = value == '#' || value == 'b';
      if (value == 'b' && dx == 0 && dy == 0) on = false;
      setPhysicalPixel(target, originX + dx, originY + dy, on);
    }
  }
}

void Renderer::drawFacePixel(Framebuffer& target, int x, int y, int bob,
                             char value) {
  if (value == '.') return;

  const int originX = kSpriteX + x * kScale;
  const int originY = kSpriteY + (y + bob) * kScale;
  for (int dy = 0; dy < kScale; ++dy) {
    for (int dx = 0; dx < kScale; ++dx) {
      bool on = value == '#' || value == 'b';
      if (value == 'b' && dx == 0 && dy == 0) on = false;
      setPhysicalPixel(target, originX + dx, originY + dy, on);
    }
  }
}

}  // namespace ghost
