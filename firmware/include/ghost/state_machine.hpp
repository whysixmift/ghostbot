#pragma once

#include <stdint.h>

#include "ghost/animation.hpp"
#include "ghost/motion.hpp"

namespace ghost {

enum class GhostState : uint8_t {
  Boot,
  Idle,
  Listening,
  Thinking,
  Speaking,
  Happy,
  Sad,
  Confused,
  Surprised,
  Sleeping,
  Dizzy,
  Interrupted,
  Disconnected
};

enum class Mood : uint8_t {
  Neutral,
  Happy,
  Curious,
  Sad,
  Frustrated,
  Excited,
  Tired
};

class StateMachine {
 public:
  explicit StateMachine(AnimationEngine& animation);

  void setState(GhostState state, Mood mood, uint32_t nowMs);
  void previewExpression(Expression expression, uint32_t nowMs);
  void setSpeechAmplitude(float amplitude);
  void handleMotion(const MotionEvent& event, uint32_t nowMs);
  void update(uint32_t nowMs);
  bool motionLocked() const;
  GhostState state() const;
  Mood mood() const;

 private:
  static Expression expressionFor(GhostState state, Mood mood);
  void setTransientState(GhostState state, Mood mood, uint32_t nowMs,
                         uint32_t durationMs);

  AnimationEngine& animation_;
  GhostState state_;
  Mood mood_;
  uint32_t transientUntil_;
  bool transient_;
};

}  // namespace ghost
