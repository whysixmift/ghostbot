#pragma once

#include "ghost/animation.hpp"

namespace ghost {

constexpr int kDisplayWidth = 128;
constexpr int kDisplayHeight = 64;
constexpr int kFramebufferSize = kDisplayWidth * kDisplayHeight / 8;
constexpr int kBodyWidth = 18;
constexpr int kBodyHeight = 23;
constexpr int kFaceWidth = 12;
constexpr int kFaceHeight = 12;
constexpr int kFaceX = 3;
constexpr int kFaceY = 5;
constexpr int kSpriteX = (kDisplayWidth - kBodyWidth * 2) / 2;
constexpr int kSpriteY = (kDisplayHeight - kBodyHeight * 2) / 2;

extern const char kBodySprite[kBodyHeight][kBodyWidth + 1];
extern const char kFaceSprites[static_cast<int>(Expression::Count)]
                              [kFaceHeight][kFaceWidth + 1];
extern const char kMouthSprites[5][6][9];

}  // namespace ghost
