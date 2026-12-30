#pragma once

#include <stddef.h>
#include <stdint.h>

#include <ArduinoJson.h>

#include "ghost/motion.hpp"
#include "ghost/network_config.hpp"
#include "ghost/state_machine.hpp"

namespace ghost {

class SerialLink {
 public:
  explicit SerialLink(StateMachine& stateMachine);

  void begin();
  void loop(uint32_t nowMs);
  bool sendMotion(const MotionEvent& event);
  bool connected() const;

 private:
  void handleLine(uint32_t nowMs);
  bool sendJson(JsonDocument& document);
  void reportInvalidMessage();

  StateMachine& stateMachine_;
  char receiveBuffer_[kMaxProtocolMessageBytes + 1];
  size_t receiveLength_;
  uint32_t lastInvalidMessageAt_;
  bool connected_;
  bool droppingLine_;
  bool reportedInvalidMessage_;
};

}  // namespace ghost
