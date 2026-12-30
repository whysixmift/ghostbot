#include "ghost/serial_link.hpp"

#include <math.h>
#include <string.h>

#include <Arduino.h>
#include <ArduinoJson.h>

#include "ghost/network_config.hpp"

namespace ghost {
namespace {

constexpr uint32_t kInvalidMessageLogIntervalMs = 2000;

bool stateFromString(const char* value, GhostState& state) {
  if (strcmp(value, "boot") == 0) state = GhostState::Boot;
  else if (strcmp(value, "idle") == 0) state = GhostState::Idle;
  else if (strcmp(value, "listening") == 0) state = GhostState::Listening;
  else if (strcmp(value, "thinking") == 0) state = GhostState::Thinking;
  else if (strcmp(value, "speaking") == 0) state = GhostState::Speaking;
  else if (strcmp(value, "happy") == 0) state = GhostState::Happy;
  else if (strcmp(value, "sad") == 0) state = GhostState::Sad;
  else if (strcmp(value, "confused") == 0) state = GhostState::Confused;
  else if (strcmp(value, "surprised") == 0) state = GhostState::Surprised;
  else if (strcmp(value, "sleeping") == 0) state = GhostState::Sleeping;
  else if (strcmp(value, "dizzy") == 0) state = GhostState::Dizzy;
  else if (strcmp(value, "interrupted") == 0)
    state = GhostState::Interrupted;
  else if (strcmp(value, "disconnected") == 0)
    state = GhostState::Disconnected;
  else
    return false;
  return true;
}

bool moodFromString(const char* value, Mood& mood) {
  if (strcmp(value, "neutral") == 0) mood = Mood::Neutral;
  else if (strcmp(value, "happy") == 0) mood = Mood::Happy;
  else if (strcmp(value, "curious") == 0) mood = Mood::Curious;
  else if (strcmp(value, "sad") == 0) mood = Mood::Sad;
  else if (strcmp(value, "frustrated") == 0) mood = Mood::Frustrated;
  else if (strcmp(value, "excited") == 0) mood = Mood::Excited;
  else if (strcmp(value, "tired") == 0) mood = Mood::Tired;
  else
    return false;
  return true;
}

bool expressionFromString(const char* value, Expression& expression) {
  if (strcmp(value, "smile") == 0) expression = Expression::Smile;
  else if (strcmp(value, "neutral") == 0) expression = Expression::Neutral;
  else if (strcmp(value, "sad") == 0) expression = Expression::Sad;
  else if (strcmp(value, "dizzy") == 0) expression = Expression::Dizzy;
  else if (strcmp(value, "surprised") == 0)
    expression = Expression::Surprised;
  else if (strcmp(value, "laughing") == 0)
    expression = Expression::Laughing;
  else if (strcmp(value, "crying") == 0) expression = Expression::Crying;
  else if (strcmp(value, "angry") == 0) expression = Expression::Angry;
  else if (strcmp(value, "sleeping") == 0)
    expression = Expression::Sleeping;
  else if (strcmp(value, "confused") == 0)
    expression = Expression::Confused;
  else
    return false;
  return true;
}

const char* directionName(MotionDirection direction) {
  switch (direction) {
    case MotionDirection::Left: return "left";
    case MotionDirection::Right: return "right";
    case MotionDirection::Forward: return "forward";
    case MotionDirection::Backward: return "backward";
    case MotionDirection::None: return "none";
  }
  return "none";
}

const char* orientationName(DeviceOrientation orientation) {
  switch (orientation) {
    case DeviceOrientation::FaceUp: return "face_up";
    case DeviceOrientation::FaceDown: return "face_down";
    case DeviceOrientation::Sideways: return "sideways";
    case DeviceOrientation::Unknown: return "unknown";
  }
  return "unknown";
}

const char* motionName(MotionEventType type) {
  switch (type) {
    case MotionEventType::Tilt: return "tilt";
    case MotionEventType::Shake: return "shake";
    case MotionEventType::SuddenMovement: return "sudden_movement";
    case MotionEventType::Stationary: return "stationary";
    case MotionEventType::Moved: return "moved";
    case MotionEventType::None: return "none";
  }
  return "none";
}

bool timeReached(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

}  // namespace

SerialLink::SerialLink(StateMachine& stateMachine)
    : stateMachine_(stateMachine),
      receiveBuffer_{},
      receiveLength_(0),
      lastInvalidMessageAt_(0),
      connected_(false),
      droppingLine_(false),
      reportedInvalidMessage_(false) {}

void SerialLink::begin() {
  Serial.println("INFO: USB serial JSON link ready.");
}

void SerialLink::loop(uint32_t nowMs) {
  while (Serial.available() > 0) {
    const int incoming = Serial.read();
    if (incoming < 0) return;
    const char value = static_cast<char>(incoming);
    if (value == '\r') continue;
    if (value == '\n') {
      if (!droppingLine_ && receiveLength_ > 0) {
        receiveBuffer_[receiveLength_] = '\0';
        if (receiveLength_ == 1 && receiveBuffer_[0] >= '0' &&
            receiveBuffer_[0] <= '9') {
          stateMachine_.previewExpression(
              static_cast<Expression>(receiveBuffer_[0] - '0'), nowMs);
        } else if (receiveBuffer_[0] == '{') {
          handleLine(nowMs);
        }
      } else if (droppingLine_) {
        reportInvalidMessage();
      }
      receiveLength_ = 0;
      droppingLine_ = false;
      continue;
    }
    if (droppingLine_) continue;
    if (receiveLength_ >= kMaxProtocolMessageBytes) {
      droppingLine_ = true;
      receiveLength_ = 0;
      continue;
    }
    receiveBuffer_[receiveLength_++] = value;
  }
}

bool SerialLink::sendMotion(const MotionEvent& event) {
  if (!connected_ || event.type == MotionEventType::None) return false;

  StaticJsonDocument<192> document;
  document["type"] = "motion";
  document["event"] = motionName(event.type);
  document["direction"] = directionName(event.direction);
  document["orientation"] = orientationName(event.orientation);
  document["roll"] = event.rollDegrees;
  document["pitch"] = event.pitchDegrees;
  return sendJson(document);
}

bool SerialLink::connected() const {
  return connected_;
}

void SerialLink::handleLine(uint32_t nowMs) {
  StaticJsonDocument<256> document;
  const DeserializationError error =
      deserializeJson(document, receiveBuffer_, receiveLength_);
  if (error || !document["type"].is<const char*>()) {
    reportInvalidMessage();
    return;
  }
  const char* type = document["type"];

  if (strcmp(type, "hello") == 0) {
    if (!document["version"].is<uint8_t>() ||
        document["version"].as<uint8_t>() != kProtocolVersion ||
        !document["device_id"].is<const char*>() ||
        strcmp(document["device_id"], "ghost-c3") != 0) {
      reportInvalidMessage();
      return;
    }
    connected_ = true;
    StaticJsonDocument<64> response;
    response["type"] = "hello_ack";
    response["version"] = kProtocolVersion;
    if (!sendJson(response)) reportInvalidMessage();
    return;
  }
  if (strcmp(type, "ping") == 0) {
    if (!document["seq"].is<uint32_t>()) {
      reportInvalidMessage();
      return;
    }
    StaticJsonDocument<64> response;
    response["type"] = "pong";
    response["seq"] = document["seq"].as<uint32_t>();
    if (!sendJson(response)) reportInvalidMessage();
    return;
  }
  if (strcmp(type, "state") == 0) {
    if (!document["state"].is<const char*>() ||
        !document["mood"].is<const char*>()) {
      reportInvalidMessage();
      return;
    }
    GhostState state;
    Mood mood;
    if (!stateFromString(document["state"], state) ||
        !moodFromString(document["mood"], mood)) {
      reportInvalidMessage();
      return;
    }
    stateMachine_.setState(state, mood, nowMs);
    return;
  }
  if (strcmp(type, "expression") == 0) {
    if (!document["expression"].is<const char*>()) {
      reportInvalidMessage();
      return;
    }
    Expression expression;
    if (!expressionFromString(document["expression"], expression)) {
      reportInvalidMessage();
      return;
    }
    stateMachine_.previewExpression(expression, nowMs);
    return;
  }
  if (strcmp(type, "speech_start") == 0) {
    if (!document["mood"].is<const char*>()) {
      reportInvalidMessage();
      return;
    }
    Mood mood;
    if (!moodFromString(document["mood"], mood)) {
      reportInvalidMessage();
      return;
    }
    stateMachine_.setState(GhostState::Speaking, mood, nowMs);
    stateMachine_.setSpeechAmplitude(0.0f);
    return;
  }
  if (strcmp(type, "speech_frame") == 0) {
    const float amplitude = document["amplitude"] | -1.0f;
    if (!isfinite(amplitude) || amplitude < 0.0f || amplitude > 1.0f) {
      reportInvalidMessage();
      return;
    }
    if (document.containsKey("mood")) {
      if (!document["mood"].is<const char*>()) {
        reportInvalidMessage();
        return;
      }
      Mood mood;
      if (!moodFromString(document["mood"], mood)) {
        reportInvalidMessage();
        return;
      }
      if (mood != stateMachine_.mood()) {
        stateMachine_.setState(stateMachine_.state(), mood, nowMs);
      }
    }
    stateMachine_.setSpeechAmplitude(amplitude);
    return;
  }
  if (strcmp(type, "speech_stop") == 0) {
    if (!document["reason"].is<const char*>()) {
      reportInvalidMessage();
      return;
    }
    const char* reason = document["reason"];
    if (strcmp(reason, "complete") == 0) {
      stateMachine_.setState(GhostState::Idle, stateMachine_.mood(), nowMs);
    } else if (strcmp(reason, "interrupted") == 0) {
      stateMachine_.setState(GhostState::Interrupted, stateMachine_.mood(),
                             nowMs);
    } else {
      reportInvalidMessage();
    }
    return;
  }

  reportInvalidMessage();
}

bool SerialLink::sendJson(JsonDocument& document) {
  char payload[kMaxProtocolMessageBytes + 1];
  const size_t length = serializeJson(document, payload, sizeof(payload));
  if (length == 0 || length >= kMaxProtocolMessageBytes) return false;
  Serial.write(reinterpret_cast<const uint8_t*>(payload), length);
  Serial.write('\n');
  return true;
}

void SerialLink::reportInvalidMessage() {
  const uint32_t nowMs = millis();
  if (!reportedInvalidMessage_ ||
      timeReached(nowMs, lastInvalidMessageAt_ + kInvalidMessageLogIntervalMs)) {
    Serial.println("WARN: Rejected invalid USB serial protocol message.");
    lastInvalidMessageAt_ = nowMs;
    reportedInvalidMessage_ = true;
  }
}

}  // namespace ghost
