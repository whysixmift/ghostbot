#pragma once

#include <stdint.h>

#include <WebSocketsClient.h>
#include <ArduinoJson.h>

#include "ghost/motion.hpp"
#include "ghost/state_machine.hpp"

namespace ghost {

class DeviceLink {
 public:
  explicit DeviceLink(StateMachine& stateMachine);

  void begin(uint32_t nowMs);
  void loop(uint32_t nowMs);
  bool sendMotion(const MotionEvent& event);
  bool connected() const;

 private:
  static void onWebSocketEvent(WStype_t type, uint8_t* payload, size_t length);
  void handleWebSocketEvent(WStype_t type, uint8_t* payload, size_t length);
  void handleText(const uint8_t* payload, size_t length);
  bool sendHello();
  bool sendPong(uint32_t sequence);
  bool sendPing(uint32_t sequence);
  bool sendJson(JsonDocument& document);
  void reportInvalidMessage();

  static DeviceLink* active_;
  StateMachine& stateMachine_;
  WebSocketsClient webSocket_;
  uint32_t nextWifiAttemptAt_;
  uint32_t nextPingAt_;
  uint32_t pingSequence_;
  uint32_t lastInvalidMessageAt_;
  bool configured_;
  bool websocketStarted_;
  bool connected_;
  bool reportedInvalidMessage_;
};

}  // namespace ghost
