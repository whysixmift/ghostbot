#include <assert.h>
#include <stdint.h>

#include <cstring>
#include <iostream>

#include "ghost/animation.hpp"
#include "ghost/motion.hpp"
#include "ghost/renderer.hpp"
#include "ghost/state_machine.hpp"

namespace {

bool pixel(const ghost::Framebuffer& frame, int x, int y) {
  const int index = y * (ghost::kDisplayWidth / 8) + x / 8;
  return (frame[index] & static_cast<uint8_t>(1U << (x & 7))) != 0;
}

ghost::Pose stillPose(ghost::Expression expression) {
  return {expression, expression, ghost::MouthShape::Closed, ghost::Gaze::Center,
          4, 0, false, false};
}

void test_sprite_dimensions_and_frame_bounds() {
  for (int y = 0; y < ghost::kBodyHeight; ++y) {
    assert(std::strlen(ghost::kBodySprite[y]) == ghost::kBodyWidth);
  }
  for (int expression = 0;
       expression < static_cast<int>(ghost::Expression::Count); ++expression) {
    for (int y = 0; y < ghost::kFaceHeight; ++y) {
      assert(std::strlen(ghost::kFaceSprites[expression][y]) ==
             ghost::kFaceWidth);
    }
  }

  ghost::Renderer renderer;
  ghost::Framebuffer frame;
  renderer.render(stillPose(ghost::Expression::Smile), frame);

  for (int y = 0; y < ghost::kDisplayHeight; ++y) {
    for (int x = 0; x < ghost::kDisplayWidth; ++x) {
      if (pixel(frame, x, y)) {
        assert(x >= ghost::kSpriteX);
        assert(x < ghost::kSpriteX + ghost::kBodyWidth * 2);
        assert(y >= ghost::kSpriteY);
        assert(y < ghost::kSpriteY + ghost::kBodyHeight * 2);
      }
    }
  }
}

void test_expression_changes_only_face() {
  ghost::Renderer renderer;
  ghost::Framebuffer smile;
  renderer.render(stillPose(ghost::Expression::Smile), smile);
  const int faceLeft = ghost::kSpriteX + ghost::kFaceX * 2;
  const int faceTop = ghost::kSpriteY + ghost::kFaceY * 2;
  const int faceRight = faceLeft + ghost::kFaceWidth * 2;
  const int faceBottom = faceTop + ghost::kFaceHeight * 2;
  for (int expression = 1;
       expression < static_cast<int>(ghost::Expression::Count); ++expression) {
    ghost::Framebuffer current;
    renderer.render(stillPose(static_cast<ghost::Expression>(expression)),
                    current);
    bool faceDiffers = false;
    for (int y = 0; y < ghost::kDisplayHeight; ++y) {
      for (int x = 0; x < ghost::kDisplayWidth; ++x) {
        const bool differs = pixel(smile, x, y) != pixel(current, x, y);
        if (x >= faceLeft && x < faceRight && y >= faceTop && y < faceBottom) {
          faceDiffers = faceDiffers || differs;
        } else {
          assert(!differs);
        }
      }
    }
    assert(faceDiffers);
  }
}

void test_gaze_and_blink_are_face_only() {
  ghost::Renderer renderer;
  ghost::Framebuffer center;
  ghost::Framebuffer gaze;
  ghost::Framebuffer smile;
  ghost::Framebuffer blink;
  ghost::Pose neutral = stillPose(ghost::Expression::Neutral);
  renderer.render(neutral, center);

  neutral.gaze = ghost::Gaze::Left;
  renderer.render(neutral, gaze);
  assert(gaze != center);

  renderer.render(stillPose(ghost::Expression::Smile), smile);
  neutral = stillPose(ghost::Expression::Smile);
  neutral.blinking = true;
  renderer.render(neutral, blink);
  assert(blink != smile);
}

void test_speech_mouth_frames_and_dirty_tiles() {
  ghost::Renderer renderer;
  ghost::Framebuffer previous;
  ghost::Framebuffer current;
  ghost::DirtyTiles dirty{};
  renderer.render(stillPose(ghost::Expression::Neutral), previous);

  for (int mouth = 0; mouth < 5; ++mouth) {
    ghost::Pose pose = stillPose(ghost::Expression::Neutral);
    pose.speaking = true;
    pose.mouth = static_cast<ghost::MouthShape>(mouth);
    renderer.render(pose, current);
    assert(current != previous);
    assert(ghost::Renderer::findDirtyTiles(previous, current, dirty));
    assert(dirty.width <= 5);
    assert(dirty.height <= 5);
    previous = current;
  }
  assert(!ghost::Renderer::findDirtyTiles(previous, previous, dirty));
}

void test_animation_transitions_and_audio_levels() {
  ghost::AnimationEngine animation(7);
  animation.setExpression(ghost::Expression::Surprised, 0);
  animation.update(90);
  assert(animation.pose().transitionStep == 2);
  animation.update(180);
  assert(animation.pose().transitionStep == 4);
  assert(animation.pose().from == ghost::Expression::Surprised);

  animation.setSpeaking(true);
  animation.setSpeechAmplitude(0.10f);
  for (uint32_t now = 200; now < 800; now += 20) animation.update(now);
  assert(animation.pose().mouth == ghost::MouthShape::SmallOpen);

  animation.setSpeechAmplitude(0.95f);
  for (uint32_t now = 800; now < 1400; now += 20) animation.update(now);
  assert(animation.pose().mouth == ghost::MouthShape::OShape);

  animation.setSpeaking(false);
  assert(animation.pose().mouth == ghost::MouthShape::Closed);
  assert(!animation.pose().speaking);
}

void test_sleep_suppresses_random_blinks() {
  ghost::AnimationEngine animation(3);
  animation.setExpression(ghost::Expression::Sleeping, 0);
  animation.update(5000);
  assert(!animation.pose().blinking);
}

void test_wake_and_reaction_are_non_blocking() {
  ghost::AnimationEngine animation(5);
  animation.setExpression(ghost::Expression::Sleeping, 0);
  animation.update(180);
  animation.setExpression(ghost::Expression::Smile, 200);
  animation.update(200);
  assert(animation.pose().bob != 0);
  animation.update(800);
  assert(animation.pose().transitionStep == 4);

  animation.triggerReaction(ghost::Reaction::Bounce, 900);
  animation.update(1030);
  assert(animation.pose().bob < 0);
  animation.update(1680);
  assert(animation.pose().bob == 0);
}

void test_motion_thresholds_and_reactions() {
  const ghost::ImuSample still{0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f};
  ghost::MotionDetector suddenDetector;
  ghost::MotionEvent event{};
  assert(!suddenDetector.update(still, 0, event));
  const ghost::ImuSample impact{0.0f, 0.0f, 2.0f, 0.0f, 0.0f, 0.0f};
  assert(suddenDetector.update(impact, 20, event));
  assert(event.type == ghost::MotionEventType::SuddenMovement);

  ghost::MotionDetector shakeDetector;
  assert(!shakeDetector.update(still, 0, event));
  bool shakeDetected = false;
  for (uint32_t now = 20; now <= 500; now += 20) {
    const float ax = ((now / 20) % 2 == 0) ? 1.0f : -1.0f;
    const ghost::ImuSample shake{ax, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f};
    if (shakeDetector.update(shake, now, event) &&
        event.type == ghost::MotionEventType::Shake) {
      shakeDetected = true;
      break;
    }
  }
  assert(shakeDetected);

  ghost::MotionDetector tiltDetector;
  assert(!tiltDetector.update(still, 0, event));
  bool tiltDetected = false;
  for (uint32_t index = 1; index <= 160; ++index) {
    const float ay = static_cast<float>(index) * 0.004f;
    const float az = 1.0f - ay * ay * 0.5f;
    const ghost::ImuSample tilt{0.0f, ay, az, 0.0f, 0.0f, 0.0f};
    if (tiltDetector.update(tilt, index * 20U, event) &&
        event.type == ghost::MotionEventType::Tilt) {
      tiltDetected = true;
      assert(event.direction == ghost::MotionDirection::Right);
      break;
    }
  }
  assert(tiltDetected);
}

void test_motion_suppression_idle_sleep_and_state_reactions() {
  const ghost::ImuSample still{0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f};
  ghost::MotionDetector detector;
  ghost::MotionEvent event{};
  detector.setInteractionLocked(true);
  assert(!detector.update(still, 0, event));
  const ghost::ImuSample impact{0.0f, 0.0f, 2.0f, 0.0f, 0.0f, 0.0f};
  assert(!detector.update(impact, 20, event));

  ghost::MotionDetector idleDetector;
  assert(!idleDetector.update(still, 0, event));
  assert(idleDetector.update(still, 300000, event));
  assert(event.type == ghost::MotionEventType::Stationary);

  ghost::AnimationEngine animation(11);
  ghost::StateMachine stateMachine(animation);
  stateMachine.setState(ghost::GhostState::Speaking, ghost::Mood::Happy, 0);
  assert(stateMachine.motionLocked());
  stateMachine.handleMotion(
      {ghost::MotionEventType::Shake, ghost::MotionDirection::None,
       ghost::DeviceOrientation::Unknown, 0.0f, 0.0f},
      20);
  assert(stateMachine.state() == ghost::GhostState::Speaking);

  stateMachine.setState(ghost::GhostState::Idle, ghost::Mood::Neutral, 30);
  stateMachine.handleMotion(
      {ghost::MotionEventType::Shake, ghost::MotionDirection::None,
       ghost::DeviceOrientation::Unknown, 0.0f, 0.0f},
      40);
  assert(stateMachine.state() == ghost::GhostState::Dizzy);
  stateMachine.update(2240);
  assert(stateMachine.state() == ghost::GhostState::Idle);
}

}  // namespace

int main() {
  test_sprite_dimensions_and_frame_bounds();
  test_expression_changes_only_face();
  test_gaze_and_blink_are_face_only();
  test_speech_mouth_frames_and_dirty_tiles();
  test_animation_transitions_and_audio_levels();
  test_sleep_suppresses_random_blinks();
  test_wake_and_reaction_are_non_blocking();
  test_motion_thresholds_and_reactions();
  test_motion_suppression_idle_sleep_and_state_reactions();
  std::cout << "All GHOST.exe animation tests passed.\n";
}
