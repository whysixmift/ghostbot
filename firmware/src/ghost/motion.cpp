#include "ghost/motion.hpp"

#include <math.h>

namespace ghost {
namespace {

constexpr float kRadiansToDegrees = 57.2957795f;
constexpr float kTiltOnDegrees = 25.0f;
constexpr float kTiltOffDegrees = 17.0f;
constexpr float kMotionThresholdG = 0.12f;
constexpr float kShakeThresholdG = 0.62f;
constexpr float kSuddenThresholdG = 1.75f;
constexpr float kSuddenGyroDps = 230.0f;
constexpr uint32_t kTiltStableMs = 280;
constexpr uint32_t kShakeWindowMs = 650;
constexpr uint32_t kShakeCooldownMs = 1800;
constexpr uint32_t kSuddenCooldownMs = 900;
constexpr uint32_t kStillTimeoutMs = 300000;

float magnitude(float x, float y, float z) {
  return sqrtf(x * x + y * y + z * z);
}

float degrees(float radians) {
  return radians * kRadiansToDegrees;
}

}  // namespace

MotionDetector::MotionDetector()
    : gravityX_(0.0f),
      gravityY_(0.0f),
      gravityZ_(1.0f),
      currentTilt_(MotionDirection::None),
      candidateTilt_(MotionDirection::None),
      currentOrientation_(DeviceOrientation::Unknown),
      candidateSince_(0),
      lastMotionAt_(0),
      nextMovedAt_(0),
      shakeWindowStartedAt_(0),
      lastShakeHitAt_(0),
      nextShakeAt_(0),
      nextSuddenAt_(0),
      shakeHits_(0),
      hasSample_(false),
      stationaryReported_(false),
      interactionLocked_(false) {}

bool MotionDetector::update(const ImuSample& sample, uint32_t nowMs,
                           MotionEvent& event) {
  event = {MotionEventType::None, MotionDirection::None,
           DeviceOrientation::Unknown, 0.0f, 0.0f};

  if (!hasSample_) {
    gravityX_ = sample.ax;
    gravityY_ = sample.ay;
    gravityZ_ = sample.az;
    lastMotionAt_ = nowMs;
    hasSample_ = true;
  } else {
    constexpr float kGravityFilter = 0.08f;
    gravityX_ += kGravityFilter * (sample.ax - gravityX_);
    gravityY_ += kGravityFilter * (sample.ay - gravityY_);
    gravityZ_ += kGravityFilter * (sample.az - gravityZ_);
  }

  const float accelMagnitude = magnitude(sample.ax, sample.ay, sample.az);
  const float gyroMagnitude = magnitude(sample.gx, sample.gy, sample.gz);
  const float dynamicMagnitude =
      magnitude(sample.ax - gravityX_, sample.ay - gravityY_,
                sample.az - gravityZ_);
  const float roll =
      degrees(atan2f(sample.ay, sample.az));
  const float pitch =
      degrees(atan2f(-sample.ax, sqrtf(sample.ay * sample.ay +
                                       sample.az * sample.az)));
  const DeviceOrientation orientation =
      classifyOrientation(sample, roll, pitch);

  const bool moving = dynamicMagnitude > kMotionThresholdG ||
                      gyroMagnitude > 7.0f ||
                      fabsf(accelMagnitude - 1.0f) > kMotionThresholdG;
  if (moving) {
    const bool wasStationary = stationaryReported_;
    lastMotionAt_ = nowMs;
    stationaryReported_ = false;
    if (wasStationary && !interactionLocked_ &&
        timeReached(nowMs, nextMovedAt_)) {
      nextMovedAt_ = nowMs + 500U;
      event = {MotionEventType::Moved, MotionDirection::None, orientation,
               roll, pitch};
      return true;
    }
  }

  if ((accelMagnitude >= kSuddenThresholdG ||
       dynamicMagnitude >= kSuddenThresholdG ||
       gyroMagnitude >= kSuddenGyroDps) &&
      timeReached(nowMs, nextSuddenAt_)) {
    nextSuddenAt_ = nowMs + kSuddenCooldownMs;
    if (!interactionLocked_) {
      event = {MotionEventType::SuddenMovement, MotionDirection::None,
               orientation, roll, pitch};
      return true;
    }
  }

  if (dynamicMagnitude >= kShakeThresholdG &&
      nowMs - lastShakeHitAt_ >= 70U) {
    if (nowMs - shakeWindowStartedAt_ > kShakeWindowMs) {
      shakeWindowStartedAt_ = nowMs;
      shakeHits_ = 0;
    }
    lastShakeHitAt_ = nowMs;
    if (shakeHits_ < 255) ++shakeHits_;
    if (shakeHits_ >= 3 && timeReached(nowMs, nextShakeAt_)) {
      shakeHits_ = 0;
      nextShakeAt_ = nowMs + kShakeCooldownMs;
      if (!interactionLocked_) {
        event = {MotionEventType::Shake, MotionDirection::None, orientation,
                 roll, pitch};
        return true;
      }
    }
  } else if (nowMs - shakeWindowStartedAt_ > kShakeWindowMs) {
    shakeHits_ = 0;
  }

  const MotionDirection tilt = classifyTilt(roll, pitch);
  if (tilt != candidateTilt_) {
    candidateTilt_ = tilt;
    candidateSince_ = nowMs;
  } else if (tilt != currentTilt_ &&
             nowMs - candidateSince_ >= kTiltStableMs) {
    currentTilt_ = tilt;
    currentOrientation_ = orientation;
    if (!interactionLocked_ && tilt != MotionDirection::None) {
      event = {MotionEventType::Tilt, tilt, orientation, roll, pitch};
      return true;
    }
  }

  if (!stationaryReported_ &&
      nowMs - lastMotionAt_ >= kStillTimeoutMs) {
    stationaryReported_ = true;
    if (!interactionLocked_) {
      event = {MotionEventType::Stationary, currentTilt_,
               currentOrientation_, roll, pitch};
      return true;
    }
  }

  return false;
}

void MotionDetector::setInteractionLocked(bool locked) {
  interactionLocked_ = locked;
}

MotionDirection MotionDetector::classifyTilt(float rollDegrees,
                                              float pitchDegrees) const {
  const float rollThreshold =
      currentTilt_ == MotionDirection::Left ||
              currentTilt_ == MotionDirection::Right
          ? kTiltOffDegrees
          : kTiltOnDegrees;
  const float pitchThreshold =
      currentTilt_ == MotionDirection::Forward ||
              currentTilt_ == MotionDirection::Backward
          ? kTiltOffDegrees
          : kTiltOnDegrees;

  if (fabsf(rollDegrees) >= rollThreshold) {
    return rollDegrees > 0.0f ? MotionDirection::Right : MotionDirection::Left;
  }
  if (fabsf(pitchDegrees) >= pitchThreshold) {
    return pitchDegrees > 0.0f ? MotionDirection::Forward
                               : MotionDirection::Backward;
  }
  return MotionDirection::None;
}

DeviceOrientation MotionDetector::classifyOrientation(
    const ImuSample& sample, float rollDegrees, float pitchDegrees) const {
  if (fabsf(sample.az) > 0.75f && fabsf(rollDegrees) < 30.0f &&
      fabsf(pitchDegrees) < 30.0f) {
    return sample.az > 0.0f ? DeviceOrientation::FaceUp
                            : DeviceOrientation::FaceDown;
  }
  if (fabsf(sample.ax) > 0.75f || fabsf(sample.ay) > 0.75f) {
    return DeviceOrientation::Sideways;
  }
  return DeviceOrientation::Unknown;
}

bool MotionDetector::timeReached(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

}  // namespace ghost
