#include "ghost/state_machine.hpp"

namespace ghost {
namespace {

constexpr uint32_t kTiltReactionMs = 1100;
constexpr uint32_t kSurpriseReactionMs = 1400;
constexpr uint32_t kDizzyReactionMs = 2200;

}  // namespace

StateMachine::StateMachine(AnimationEngine& animation)
    : animation_(animation),
      state_(GhostState::Boot),
      mood_(Mood::Neutral),
      transientUntil_(0),
      transient_(false) {}

void StateMachine::setState(GhostState state, Mood mood, uint32_t nowMs) {
  state_ = state;
  mood_ = mood;
  transient_ = false;
  animation_.setSpeaking(state == GhostState::Speaking);
  animation_.setExpression(expressionFor(state, mood), nowMs);
}

void StateMachine::previewExpression(Expression expression, uint32_t nowMs) {
  animation_.setExpression(expression, nowMs);
}

void StateMachine::setSpeechAmplitude(float amplitude) {
  animation_.setSpeechAmplitude(amplitude);
}

void StateMachine::handleMotion(const MotionEvent& event, uint32_t nowMs) {
  if (motionLocked()) return;

  switch (event.type) {
    case MotionEventType::Tilt:
      if (state_ == GhostState::Sleeping) {
        setState(GhostState::Idle, Mood::Curious, nowMs);
      }
      if (event.direction == MotionDirection::Left) {
        animation_.setGaze(Gaze::Left);
      } else if (event.direction == MotionDirection::Right) {
        animation_.setGaze(Gaze::Right);
      } else {
        setTransientState(GhostState::Confused, Mood::Curious, nowMs,
                          kTiltReactionMs);
      }
      break;
    case MotionEventType::Shake:
      setTransientState(GhostState::Dizzy, Mood::Curious, nowMs,
                        kDizzyReactionMs);
      animation_.triggerReaction(Reaction::Bounce, nowMs);
      break;
    case MotionEventType::SuddenMovement:
      setTransientState(GhostState::Surprised, Mood::Excited, nowMs,
                        kSurpriseReactionMs);
      break;
    case MotionEventType::Stationary:
      setState(GhostState::Sleeping, Mood::Tired, nowMs);
      break;
    case MotionEventType::Moved:
      if (state_ == GhostState::Sleeping) {
        setState(GhostState::Idle, Mood::Curious, nowMs);
      }
      break;
    case MotionEventType::None:
      break;
  }
}

void StateMachine::update(uint32_t nowMs) {
  if (transient_ &&
      static_cast<int32_t>(nowMs - transientUntil_) >= 0) {
    setState(GhostState::Idle, Mood::Neutral, nowMs);
  }
  animation_.update(nowMs);
}

bool StateMachine::motionLocked() const {
  return state_ == GhostState::Listening || state_ == GhostState::Thinking ||
         state_ == GhostState::Speaking ||
         state_ == GhostState::Interrupted;
}

GhostState StateMachine::state() const {
  return state_;
}

Mood StateMachine::mood() const {
  return mood_;
}

Expression StateMachine::expressionFor(GhostState state, Mood mood) {
  switch (state) {
    case GhostState::Boot:
    case GhostState::Disconnected:
      return Expression::Neutral;
    case GhostState::Idle:
      switch (mood) {
        case Mood::Happy:
        case Mood::Excited:
          return Expression::Smile;
        case Mood::Curious:
          return Expression::Confused;
        case Mood::Sad:
          return Expression::Sad;
        case Mood::Frustrated:
          return Expression::Angry;
        case Mood::Tired:
          return Expression::Neutral;
        case Mood::Neutral:
          return Expression::Smile;
      }
      return Expression::Smile;
    case GhostState::Listening:
      return Expression::Neutral;
    case GhostState::Thinking:
      return Expression::Confused;
    case GhostState::Speaking:
      if (mood == Mood::Sad) return Expression::Sad;
      if (mood == Mood::Frustrated) return Expression::Angry;
      if (mood == Mood::Curious) return Expression::Confused;
      if (mood == Mood::Happy || mood == Mood::Excited)
        return Expression::Laughing;
      return Expression::Smile;
    case GhostState::Happy:
      return Expression::Laughing;
    case GhostState::Sad:
      return Expression::Sad;
    case GhostState::Confused:
      return Expression::Confused;
    case GhostState::Surprised:
    case GhostState::Interrupted:
      return Expression::Surprised;
    case GhostState::Sleeping:
      return Expression::Sleeping;
    case GhostState::Dizzy:
      return Expression::Dizzy;
  }
  return Expression::Neutral;
}

void StateMachine::setTransientState(GhostState state, Mood mood,
                                     uint32_t nowMs, uint32_t durationMs) {
  setState(state, mood, nowMs);
  transient_ = true;
  transientUntil_ = nowMs + durationMs;
}

}  // namespace ghost
