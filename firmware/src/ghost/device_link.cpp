#include "ghost/device_link.hpp"

#include <math.h>
#include <string.h>

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>

#include "ghost/network_config.hpp"

namespace ghost {
namespace {

constexpr uint32_t kWifiRetryMs = 5000;
constexpr uint32_t kHeartbeatMs = 10000;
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

DeviceLink* DeviceLink::active_ = nullptr;

DeviceLink::DeviceLink(StateMachine& stateMachine)
    : stateMachine_(stateMachine),
      nextWifiAttemptAt_(0),
      nextPingAt_(0),
      pingSequence_(0),
      lastInvalidMessageAt_(0),
      configured_(false),
      websocketStarted_(false),
      connected_(false),
      reportedInvalidMessage_(false) {}

void DeviceLink::begin(uint32_t nowMs) {
  active_ = this;
  configured_ = strlen(kWifiSsid) > 0 && strlen(kBackendHost) > 0;
  if (!configured_) {
    Serial.println(
        "INFO: Wi-Fi disabled; add ghost/private_config.hpp to enable link.");
    return;
  }

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(kWifiSsid, kWifiPassword);
  nextWifiAttemptAt_ = nowMs + kWifiRetryMs;
  webSocket_.onEvent(DeviceLink::onWebSocketEvent);
  webSocket_.setReconnectInterval(kWifiRetryMs);
  webSocket_.enableHeartbeat(15000, 5000, 2);
}

void DeviceLink::loop(uint32_t nowMs) {
  if (!configured_) return;

  if (WiFi.status() != WL_CONNECTED &&
      timeReached(nowMs, nextWifiAttemptAt_)) {
    WiFi.disconnect();
    WiFi.begin(kWifiSsid, kWifiPassword);
    nextWifiAttemptAt_ = nowMs + kWifiRetryMs;
  }

  if (!websocketStarted_ && WiFi.status() == WL_CONNECTED) {
    webSocket_.begin(kBackendHost, kBackendPort, kBackendPath);
    websocketStarted_ = true;
  }
  if (websocketStarted_) webSocket_.loop();

  if (connected_ && timeReached(nowMs, nextPingAt_)) {
    ++pingSequence_;
    if (!sendPing(pingSequence_)) reportInvalidMessage();
    nextPingAt_ = nowMs + kHeartbeatMs;
  }
}

bool DeviceLink::sendMotion(const MotionEvent& event) {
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

bool DeviceLink::connected() const {
  return connected_;
}

void DeviceLink::onWebSocketEvent(WStype_t type, uint8_t* payload,
                                  size_t length) {
  if (active_ != nullptr) {
    active_->handleWebSocketEvent(type, payload, length);
  }
}

void DeviceLink::handleWebSocketEvent(WStype_t type, uint8_t* payload,
                                      size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      connected_ = true;
      nextPingAt_ = millis() + kHeartbeatMs;
      stateMachine_.setState(GhostState::Idle, Mood::Neutral, millis());
      if (!sendHello()) reportInvalidMessage();
      break;
    case WStype_DISCONNECTED:
      connected_ = false;
      stateMachine_.setState(GhostState::Disconnected, Mood::Neutral,
                             millis());
      break;
    case WStype_TEXT:
      handleText(payload, length);
      break;
    case WStype_ERROR:
      Serial.println("WARN: WebSocket transport error.");
      break;
    default:
      break;
  }
}

void DeviceLink::handleText(const uint8_t* payload, size_t length) {
  if (length == 0 || length > kMaxProtocolMessageBytes) {
    reportInvalidMessage();
    return;
  }

  StaticJsonDocument<256> document;
  const DeserializationError error = deserializeJson(document, payload, length);
  if (error || !document["type"].is<const char*>()) {
    reportInvalidMessage();
    return;
  }
  const char* type = document["type"];

  if (strcmp(type, "ping") == 0) {
    if (!document["seq"].is<uint32_t>()) {
      reportInvalidMessage();
      return;
    }
    uint32_t sequence = document["seq"] | 0U;
    if (!sendPong(sequence)) reportInvalidMessage();
    return;
  }
  if (strcmp(type, "pong") == 0 || strcmp(type, "hello_ack") == 0) return;

  const uint32_t nowMs = millis();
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

bool DeviceLink::sendHello() {
  StaticJsonDocument<128> document;
  document["type"] = "hello";
  document["version"] = kProtocolVersion;
  document["device_id"] = "ghost-c3";
  document["state"] = "idle";
  return sendJson(document);
}

bool DeviceLink::sendPong(uint32_t sequence) {
  StaticJsonDocument<64> document;
  document["type"] = "pong";
  document["seq"] = sequence;
  return sendJson(document);
}

bool DeviceLink::sendPing(uint32_t sequence) {
  StaticJsonDocument<64> document;
  document["type"] = "ping";
  document["seq"] = sequence;
  return sendJson(document);
}

bool DeviceLink::sendJson(JsonDocument& document) {
  char payload[kMaxProtocolMessageBytes];
  const size_t length = serializeJson(document, payload, sizeof(payload));
  if (length == 0 || length >= sizeof(payload)) return false;
  return webSocket_.sendTXT(reinterpret_cast<uint8_t*>(payload), length);
}

void DeviceLink::reportInvalidMessage() {
  const uint32_t nowMs = millis();
  if (!reportedInvalidMessage_ ||
      nowMs - lastInvalidMessageAt_ >= kInvalidMessageLogIntervalMs) {
    Serial.println("WARN: Rejected invalid WebSocket protocol message.");
    lastInvalidMessageAt_ = nowMs;
    reportedInvalidMessage_ = true;
  }
}

}  // namespace ghost
