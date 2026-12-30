#include "ghost/animation.hpp"

#include <algorithm>

namespace ghost {
namespace {

constexpr uint32_t kTransitionDurationMs = 180;
constexpr uint32_t kBlinkDurationMs = 100;
constexpr uint32_t kMinimumBlinkGapMs = 2400;
constexpr uint32_t kMaximumBlinkGapMs = 5200;

}  // namespace

AnimationEngine::AnimationEngine(uint32_t seed)
    : pose_{Expression::Smile, Expression::Smile, MouthShape::Closed,
            Gaze::Center, 4, 0, false, false},
      randomState_(seed == 0 ? 1 : seed),
      transitionStartedAt_(0),
      nextBlinkAt_(kMinimumBlinkGapMs),
      blinkEndsAt_(0),
      nextGazeAt_(1100),
      nextBobAt_(0),
      reactionStartedAt_(0),
      requestedAmplitude_(0.0f),
      smoothedAmplitude_(0.0f),
      transitionActive_(false),
      blinkActive_(false),
      reactionActive_(false),
      reaction_(Reaction::Bounce) {}

void AnimationEngine::setExpression(Expression expression, uint32_t nowMs) {
  if (expression == pose_.to) return;

  const bool waking =
      pose_.to == Expression::Sleeping && expression != Expression::Sleeping;
  pose_.from = pose_.to;
  pose_.to = expression;
  pose_.transitionStep = 0;
  transitionStartedAt_ = nowMs;
  transitionActive_ = true;

  if (waking) triggerReaction(Reaction::Wake, nowMs);
  if (expression == Expression::Surprised) {
    triggerReaction(Reaction::Flinch, nowMs);
  }
}

void AnimationEngine::setSpeaking(bool speaking) {
  pose_.speaking = speaking;
  if (!speaking) {
    requestedAmplitude_ = 0.0f;
    smoothedAmplitude_ = 0.0f;
    pose_.mouth = MouthShape::Closed;
  }
}

void AnimationEngine::setSpeechAmplitude(float amplitude) {
  requestedAmplitude_ = std::max(0.0f, std::min(1.0f, amplitude));
}

void AnimationEngine::setGaze(Gaze gaze) {
  pose_.gaze = gaze;
}

void AnimationEngine::triggerReaction(Reaction reaction, uint32_t nowMs) {
  reaction_ = reaction;
  reactionStartedAt_ = nowMs;
  reactionActive_ = true;
}

void AnimationEngine::update(uint32_t nowMs) {
  if (transitionActive_) {
    const uint32_t elapsed = nowMs - transitionStartedAt_;
    if (elapsed >= kTransitionDurationMs) {
      pose_.from = pose_.to;
      pose_.transitionStep = 4;
      transitionActive_ = false;
    } else {
      pose_.transitionStep =
          static_cast<uint8_t>((elapsed * 4U) / kTransitionDurationMs);
    }
  }

  if (!blinkActive_ && pose_.to != Expression::Sleeping &&
      timeReached(nowMs, nextBlinkAt_)) {
    blinkActive_ = true;
    blinkEndsAt_ = nowMs + kBlinkDurationMs;
  }
  if (blinkActive_ && timeReached(nowMs, blinkEndsAt_)) {
    blinkActive_ = false;
    nextBlinkAt_ =
        nowMs + randomBetween(kMinimumBlinkGapMs, kMaximumBlinkGapMs);
  }
  pose_.blinking = blinkActive_;

  if (timeReached(nowMs, nextGazeAt_)) {
    const uint32_t next = randomBetween(0, 2);
    pose_.gaze = static_cast<Gaze>(static_cast<int8_t>(next) - 1);
    nextGazeAt_ = nowMs + randomBetween(1300, 3200);
  }

  if (timeReached(nowMs, nextBobAt_)) {
    static const int8_t bobFrames[] = {0, 0, 1, 1, 0, -1, -1, 0};
    const uint32_t frame = (nowMs / 140U) % 8U;
    pose_.bob = bobFrames[frame];
    nextBobAt_ = nowMs + 70U;
  }

  if (reactionActive_) {
    static const int8_t wakeFrames[] = {1, 1, 0, -1, 0};
    static const int8_t bounceFrames[] = {0, -1, -2, -1, 0, 1, 0};
    static const int8_t flinchFrames[] = {0, 1, 0, -1, 0};
    const uint32_t elapsed = nowMs - reactionStartedAt_;
    const int8_t* frames = wakeFrames;
    uint32_t frameCount = sizeof(wakeFrames) / sizeof(wakeFrames[0]);
    uint32_t frameDuration = 70;

    if (reaction_ == Reaction::Bounce) {
      frames = bounceFrames;
      frameCount = sizeof(bounceFrames) / sizeof(bounceFrames[0]);
      frameDuration = 65;
    } else if (reaction_ == Reaction::Flinch) {
      frames = flinchFrames;
      frameCount = sizeof(flinchFrames) / sizeof(flinchFrames[0]);
      frameDuration = 55;
    }

    const uint32_t frame = elapsed / frameDuration;
    if (frame >= frameCount) {
      reactionActive_ = false;
    } else {
      pose_.bob = static_cast<int8_t>(pose_.bob + frames[frame]);
    }
  }

  if (pose_.speaking) {
    smoothedAmplitude_ += (requestedAmplitude_ - smoothedAmplitude_) * 0.35f;
    if (smoothedAmplitude_ < 0.035f) {
      pose_.mouth = MouthShape::Closed;
    } else if (smoothedAmplitude_ < 0.18f) {
      pose_.mouth = MouthShape::SmallOpen;
    } else if (smoothedAmplitude_ < 0.38f) {
      pose_.mouth = MouthShape::MediumOpen;
    } else if (smoothedAmplitude_ < 0.78f) {
      pose_.mouth = MouthShape::WideOpen;
    } else {
      pose_.mouth = MouthShape::OShape;
    }
  } else {
    pose_.mouth = MouthShape::Closed;
  }
}

const Pose& AnimationEngine::pose() const {
  return pose_;
}

uint32_t AnimationEngine::randomNext() {
  uint32_t value = randomState_;
  value ^= value << 13;
  value ^= value >> 17;
  value ^= value << 5;
  randomState_ = value;
  return value;
}

uint32_t AnimationEngine::randomBetween(uint32_t low, uint32_t high) {
  return low + randomNext() % (high - low + 1U);
}

bool AnimationEngine::timeReached(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

}  // namespace ghost
