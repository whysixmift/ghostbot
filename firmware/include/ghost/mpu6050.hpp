#pragma once

#include <stdint.h>

#include <Wire.h>

#include "ghost/motion.hpp"

namespace ghost {

class Mpu6050 {
 public:
  bool begin(TwoWire& wire, uint8_t address = 0x68,
             uint8_t* identity = nullptr);
  bool read(ImuSample& sample);

 private:
  bool writeRegister(uint8_t reg, uint8_t value);
  bool readRegisters(uint8_t reg, uint8_t* buffer, uint8_t count);
  TwoWire* wire_ = nullptr;
  uint8_t address_ = 0x68;
};

}  // namespace ghost
