#pragma once

#include <stdint.h>

namespace ghost {

enum class Expression : uint8_t {
  Smile,
  Neutral,
  Sad,
  Dizzy,
  Surprised,
  Laughing,
  Crying,
  Angry,
  Sleeping,
  Confused,
  Count
};

enum class MouthShape : uint8_t {
  Closed,
  SmallOpen,
  MediumOpen,
  WideOpen,
  OShape
};

enum class Gaze : int8_t {
  Left = -1,
  Center = 0,
  Right = 1
};

enum class Reaction : uint8_t {
  Wake,
  Bounce,
  Flinch
};

struct Pose {
  Expression from;
  Expression to;
  MouthShape mouth;
  Gaze gaze;
  uint8_t transitionStep;
  int8_t bob;
  bool blinking;
  bool speaking;
};

class AnimationEngine {
 public:
  explicit AnimationEngine(uint32_t seed = 0x47535431UL);

  void setExpression(Expression expression, uint32_t nowMs);
  void setSpeaking(bool speaking);
  void setSpeechAmplitude(float amplitude);
  void setGaze(Gaze gaze);
  void triggerReaction(Reaction reaction, uint32_t nowMs);
  void update(uint32_t nowMs);

  const Pose& pose() const;

 private:
  uint32_t randomNext();
  uint32_t randomBetween(uint32_t low, uint32_t high);
  static bool timeReached(uint32_t now, uint32_t deadline);

  Pose pose_;
  uint32_t randomState_;
  uint32_t transitionStartedAt_;
  uint32_t nextBlinkAt_;
  uint32_t blinkEndsAt_;
  uint32_t nextGazeAt_;
  uint32_t nextBobAt_;
  uint32_t reactionStartedAt_;
  float requestedAmplitude_;
  float smoothedAmplitude_;
  bool transitionActive_;
  bool blinkActive_;
  bool reactionActive_;
  Reaction reaction_;
};

}  // namespace ghost
