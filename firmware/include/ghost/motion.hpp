#pragma once

#include <stdint.h>

namespace ghost {

struct ImuSample {
  float ax;
  float ay;
  float az;
  float gx;
  float gy;
  float gz;
};

enum class MotionDirection : uint8_t {
  None,
  Left,
  Right,
  Forward,
  Backward
};

enum class DeviceOrientation : uint8_t {
  Unknown,
  FaceUp,
  FaceDown,
  Sideways
};

enum class MotionEventType : uint8_t {
  None,
  Tilt,
  Shake,
  SuddenMovement,
  Stationary,
  Moved
};

struct MotionEvent {
  MotionEventType type;
  MotionDirection direction;
  DeviceOrientation orientation;
  float rollDegrees;
  float pitchDegrees;
};

class MotionDetector {
 public:
  MotionDetector();

  bool update(const ImuSample& sample, uint32_t nowMs, MotionEvent& event);
  void setInteractionLocked(bool locked);

 private:
  MotionDirection classifyTilt(float rollDegrees, float pitchDegrees) const;
  DeviceOrientation classifyOrientation(const ImuSample& sample,
                                        float rollDegrees,
                                        float pitchDegrees) const;
  static bool timeReached(uint32_t now, uint32_t deadline);

  float gravityX_;
  float gravityY_;
  float gravityZ_;
  MotionDirection currentTilt_;
  MotionDirection candidateTilt_;
  DeviceOrientation currentOrientation_;
  uint32_t candidateSince_;
  uint32_t lastMotionAt_;
  uint32_t nextMovedAt_;
  uint32_t shakeWindowStartedAt_;
  uint32_t lastShakeHitAt_;
  uint32_t nextShakeAt_;
  uint32_t nextSuddenAt_;
  uint8_t shakeHits_;
  bool hasSample_;
  bool stationaryReported_;
  bool interactionLocked_;
};

}  // namespace ghost
